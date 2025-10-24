#!/usr/bin/env python3
"""RK3588 driver monitoring runner.

Consumes frames from `webcamd` (VISION_STREAM_DRIVER), resizes them to the
legacy driver monitoring input resolution (1440x960), and feeds an RKNN model
placeholder to emit `driverStateV2` messages. Downstream processes (dmonitoringd)
continue to operate on the familiar interface.

The RKNN model wrapper is currently a stub; when a real converted model becomes
available drop it under `selfdrive/driverd/models/driver_monitor.rknn` and the
runtime will pick it up automatically.
"""
from __future__ import annotations

import time
from typing import Optional

import cv2
import numpy as np

from cereal import log, messaging
from cereal.messaging import PubMaster, SubMaster
from msgq.visionipc import VisionIpcClient, VisionStreamType
from openpilot.common.params import Params
from openpilot.common.realtime import config_realtime_process, ALL_CORES
from openpilot.common.swaglog import cloudlog
from openpilot.common.transformations.model import DM_INPUT_SIZE
from openpilot.common.rga_pool import RGAPool, RgaSURF_FORMAT

from .rknn_runner import DriverMonitoringRKNN, DriverMonitoringResult, DriverStatePacked


FACE_ORIENTATION_STD_DEFAULT = [0.5, 0.5, 0.5]
FACE_POSITION_STD_DEFAULT = [0.5, 0.5, 0.5]
FACE_DET_THRESHOLD = 0.3


def _nv12_to_bgr(buf) -> np.ndarray:
  """Convert NV12 frame to BGR image."""
  width = buf.width
  height = buf.height
  expected_size = width * height * 3 // 2

  # Copy buffer data immediately to prevent race condition with VisionIPC ring buffer
  raw = np.array(buf.data[:expected_size], dtype=np.uint8, copy=True)

  if raw.size < expected_size:
    cloudlog.error("NV12 buffer too small: got %d, expected %d", raw.size, expected_size)
    return np.zeros((height, width, 3), dtype=np.uint8)

  frame = raw.reshape((height * 3 // 2, width))
  return cv2.cvtColor(frame, cv2.COLOR_YUV2BGR_NV12)


class DriverFramePreprocessor:
  """Resize and format frames for the RKNN runner using RGA when available."""

  def __init__(self) -> None:
    self.rga_pool: Optional[RGAPool] = None
    self.src_width: Optional[int] = None
    self.src_height: Optional[int] = None

  def __del__(self) -> None:
    """Clean up RGA pool resources."""
    if self.rga_pool is not None:
      try:
        del self.rga_pool
      except Exception:
        pass
      self.rga_pool = None

  def prepare(self, frame_bgr: np.ndarray) -> np.ndarray:
    target_w, target_h = DM_INPUT_SIZE

    if self.rga_pool is None:
      self.src_height, self.src_width = frame_bgr.shape[:2]
      try:
        self.rga_pool = RGAPool(self.src_width, self.src_height, VisionStreamType.VISION_STREAM_DRIVER)
        cloudlog.info(
          "driverd using RGA for resize: src=%sx%s -> %sx%s",
          self.src_width,
          self.src_height,
          target_w,
          target_h,
        )
      except Exception as e:
        self.rga_pool = None
        cloudlog.warning(f"driverd RGA pool init failed, falling back to cv2 resize: {e}")

    if self.rga_pool is not None:
      try:
        self.rga_pool.set_input_array(frame_bgr, RgaSURF_FORMAT.RK_FORMAT_BGR_888)
        out_rgb = self.rga_pool.get_output(target_w, target_h, RgaSURF_FORMAT.RK_FORMAT_RGB_888)
        if out_rgb.valid:
          rgb = out_rgb.to_numpy().reshape((target_h, target_w, 3))
          return cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
      except Exception as e:
        cloudlog.warning(f"driverd RGA conversion failed, falling back to cv2 resize: {e}")

    return cv2.resize(frame_bgr, (target_w, target_h), interpolation=cv2.INTER_LINEAR)


def _fill_driver_state(msg, ds: DriverStatePacked) -> None:
  msg.faceOrientation = list(ds.orientation.astype(np.float32))
  msg.faceOrientationStd = list(ds.orientation_std.astype(np.float32))
  msg.facePosition = list(ds.position[:2].astype(np.float32))
  msg.facePositionStd = list(ds.position_std[:2].astype(np.float32))
  msg.faceProb = float(ds.face_prob)
  msg.leftEyeProb = float(ds.left_eye_prob)
  msg.rightEyeProb = float(ds.right_eye_prob)
  msg.leftBlinkProb = float(ds.left_blink_prob)
  msg.rightBlinkProb = float(ds.right_blink_prob)
  msg.sunglassesProb = float(ds.sunglasses_prob)
  msg.notReadyProb = list(ds.not_ready_prob.astype(np.float32))


def _default_driver_state() -> DriverMonitoringResult:
  zero = np.zeros(3, dtype=np.float32)
  packed = DriverStatePacked(
    orientation=zero,
    position=np.zeros(3, dtype=np.float32),
    orientation_std=np.asarray(FACE_ORIENTATION_STD_DEFAULT, dtype=np.float32),
    position_std=np.asarray(FACE_POSITION_STD_DEFAULT, dtype=np.float32),
    face_prob=0.0,
    left_eye_prob=0.0,
    right_eye_prob=0.0,
    left_blink_prob=0.0,
    right_blink_prob=0.0,
    sunglasses_prob=0.0,
    not_ready_prob=np.zeros(2, dtype=np.float32),
  )
  return DriverMonitoringResult(
    left_driver=packed,
    right_driver=packed,
    wheel_on_right_prob=0.5,
    features=np.zeros(512, dtype=np.float32),
  )


class DriverAttentionTracker:
  PROMPT_TIMEOUT = 60.0
  CRITICAL_TIMEOUT = 120.0
  SPEED_CAP_PARAM = "WebcamDriverSpeedCap"

  def __init__(self, params: Params):
    self.params = params
    self.last_face_ts = time.monotonic()
    self.stage = 0  # 0 = ok, 1 = prompt, 2 = critical
    self.alert_requires_wheel = False

  def update(self, face_prob: float, steering_pressed: bool) -> tuple[bool, list[int]]:
    now = time.monotonic()
    face_detected = face_prob > FACE_DET_THRESHOLD

    if face_detected:
      if self.stage >= 1 and not steering_pressed:
        pass
      else:
        self.last_face_ts = now
        self.stage = 0
        self.alert_requires_wheel = False
    else:
      elapsed = now - self.last_face_ts
      previous_stage = self.stage
      if elapsed >= self.CRITICAL_TIMEOUT:
        self.stage = 2
      elif elapsed >= self.PROMPT_TIMEOUT:
        self.stage = max(self.stage, 1)

      if steering_pressed and self.stage >= 1:
        # Steering interaction cancels active alerts
        self.stage = 0
        self.alert_requires_wheel = False
        self.last_face_ts = now
      elif self.stage >= 1:
        self.alert_requires_wheel = True

    events: list[int] = []
    if self.stage == 1:
      events.append(log.OnroadEvent.EventName.promptDriverUnresponsive)
    elif self.stage >= 2:
      events.append(log.OnroadEvent.EventName.promptDriverUnresponsive)
      events.append(log.OnroadEvent.EventName.driverUnresponsive)

    if self.stage >= 2:
      self.params.put_float(self.SPEED_CAP_PARAM, 16.6667)  # 60 km/h
    else:
      try:
        self.params.remove(self.SPEED_CAP_PARAM)
      except Exception:
        pass

    return face_detected, events


def run_driverd() -> None:
  # Run on all cores - non-critical, allows automatic migration for flexibility
  config_realtime_process(ALL_CORES, 5)

  params = Params()
  params.put_bool_nonblocking("WebcamDriverHealthy", False)

  pm = PubMaster(["driverStateV2", "driverMonitoringState"])
  sm = SubMaster(["liveCalibration", "carState"])

  runner = DriverMonitoringRKNN()
  if not runner.available:
    cloudlog.warning("driverd starting without RKNN model; driver monitoring will be inactive")

  preprocessor = DriverFramePreprocessor()

  # Connect to webcamd VisionIPC stream with timeout
  vipc_client = VisionIpcClient("webcamd", VisionStreamType.VISION_STREAM_DRIVER, True)
  connect_start = time.monotonic()
  connect_timeout = 30.0  # 30 second timeout for cold boot
  while not vipc_client.connect(False):
    if time.monotonic() - connect_start > connect_timeout:
      cloudlog.error("driverd failed to connect to webcamd after %.1fs; exiting", connect_timeout)
      params.put_bool_nonblocking("WebcamDriverHealthy", False)
      return
    time.sleep(0.1)

  calib = np.zeros(3, dtype=np.float32)

  cloudlog.info("driverd connected to webcamd stream %sx%s", vipc_client.width, vipc_client.height)

  attention_tracker = DriverAttentionTracker(params)
  last_health_update = 0.0
  while True:
    buf = vipc_client.recv()
    if buf is None:
      continue

    frame_bgr = _nv12_to_bgr(buf)
    resized_bgr = preprocessor.prepare(frame_bgr)

    sm.update(0)
    if sm.updated["liveCalibration"]:
      calib = np.array(sm["liveCalibration"].rpyCalib, dtype=np.float32)

    t0 = time.perf_counter()
    result = runner.run(resized_bgr, calib)
    t1 = time.perf_counter()

    if result is None:
      result = _default_driver_state()

    face_prob = max(float(result.left_driver.face_prob), float(result.right_driver.face_prob))

    msg = messaging.new_message("driverStateV2", valid=True)
    ds = msg.driverStateV2
    ds.frameId = buf.idx
    ds.modelExecutionTime = float(t1 - t0)
    ds.gpuExecutionTime = 0.0
    ds.wheelOnRightProb = float(result.wheel_on_right_prob)
    ds.rawPredictions = b""  # RKNN runtime does not expose logits yet

    _fill_driver_state(ds.leftDriverData, result.left_driver)
    _fill_driver_state(ds.rightDriverData, result.right_driver)
    ds.features = result.features.astype(np.float32).tolist()

    pm.send("driverStateV2", msg)

    car_state = sm["carState"]
    steering_pressed = bool(car_state.steeringPressed) if car_state is not None else False
    face_detected, dm_events = attention_tracker.update(face_prob, steering_pressed)

    dmon_msg = messaging.new_message("driverMonitoringState", valid=True)
    dmon = dmon_msg.driverMonitoringState
    dmon.faceDetected = face_detected
    dmon.isDistracted = attention_tracker.stage >= 1
    dmon.distractedType = 0
    dmon.awarenessStatus = 0.0 if attention_tracker.stage >= 2 else (0.5 if attention_tracker.stage == 1 else 1.0)
    dmon.awarenessActive = dmon.awarenessStatus
    dmon.awarenessPassive = dmon.awarenessStatus
    dmon.isLowStd = True
    dmon.hiStdCount = 0
    dmon.isActiveMode = True
    dmon.isRHD = False
    dmon.posePitchOffset = 0.0
    dmon.posePitchValidCount = 0
    dmon.poseYawOffset = 0.0
    dmon.poseYawValidCount = 0
    dmon.stepChange = 0.0
    dmon.events = []
    for evt in dm_events:
      event = log.OnroadEvent.new_message()
      event.name = evt
      dmon.events.append(event)
    pm.send("driverMonitoringState", dmon_msg)

    now = time.monotonic()
    if now - last_health_update >= 1.0:
      driver_ok = runner.available and result is not None
      if driver_ok:
        left_prob = float(result.left_driver.face_prob)
        right_prob = float(result.right_driver.face_prob)
        driver_ok = (left_prob > 0.1) or (right_prob > 0.1)
      params.put_bool_nonblocking("WebcamDriverHealthy", driver_ok)
      last_health_update = now


def main() -> None:
  try:
    run_driverd()
  except KeyboardInterrupt:
    cloudlog.info("driverd interrupted")
  finally:
    p = Params()
    p.put_bool_nonblocking("WebcamDriverHealthy", False)
    # Clean up speed cap parameter if it was set
    try:
      p.remove("WebcamDriverSpeedCap")
    except Exception:
      pass


if __name__ == "__main__":
  main()
