#!/usr/bin/env python3
"""Right blind-spot camera daemon for RK3588.

Processes the USB-converted side camera, broadcasts the frame via VisionIPC,
and publishes `rearRightObjects` using YOLO detections fused with
DepthAnything monocular range estimates.
"""

from __future__ import annotations

import json
import math
import os
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import cv2
import numpy as np
import cereal.messaging as messaging
from cereal import log
from msgq.visionipc import VisionIpcServer, VisionStreamType
from openpilot.common.params import Params
from openpilot.common.realtime import Ratekeeper
from openpilot.common.rga_pool import RGAPool, RgaSURF_FORMAT
from selfdrive.modeld.vision.yolo_axcl import YoloAXCLDetector, Detection
from selfdrive.modeld.vision.depth_anything_axcl import DepthAnythingAXCL

RIGHT_CAMERA_PATH = os.getenv("REAR_RIGHT_CAMERA", "/dev/video3")
RIGHT_CAMERA_WIDTH = int(os.getenv("REAR_RIGHT_CAMERA_WIDTH", "1280"))
RIGHT_CAMERA_HEIGHT = int(os.getenv("REAR_RIGHT_CAMERA_HEIGHT", "720"))
RIGHT_CAMERA_FPS = int(os.getenv("REAR_RIGHT_CAMERA_FPS", "20"))

MODEL_ROOT = Path(__file__).resolve().parents[1] / "modeld" / "models" / "blindspot"

RESTART_COOLDOWN_SEC = float(os.getenv("RIGHT_RESTART_COOLDOWN_SEC", "1.0"))
DEPTH_STALE_SEC = float(os.getenv("RIGHT_DEPTH_STALE_SEC", "0.5"))


def _default_model(filename: str) -> str | None:
  candidate = MODEL_ROOT / filename
  return str(candidate) if candidate.exists() else None


class RightD:
  def __init__(self) -> None:
    self.params = Params()
    self.health_keys = {
      'camera': 'RearRightCameraReady',
      'depth': 'RearRightDepthReady',
      'detector': 'RearRightYoloReady',
    }
    self._health_states = {key: False for key in self.health_keys.values()}
    self._restart_cooldown = RESTART_COOLDOWN_SEC
    self._restart_time = 0.0
    self._depth_stale_sec = DEPTH_STALE_SEC
    self._last_depth_map: Optional[np.ndarray] = None
    self._last_depth_time = 0.0

    self.cap: Optional[cv2.VideoCapture] = None
    self.width = RIGHT_CAMERA_WIDTH
    self.height = RIGHT_CAMERA_HEIGHT
    self.fps = RIGHT_CAMERA_FPS

    if not self._open_camera(initial=True):
      raise RuntimeError(f"Unable to open rear-right USB camera at {RIGHT_CAMERA_PATH}")

    self.pm = messaging.PubMaster(['rearRightCameraState', 'rearRightObjects'])
    self.vipc = VisionIpcServer("rightd")
    self.vipc.create_buffers(VisionStreamType.VISION_STREAM_REAR_RIGHT, 20, self.width, self.height)
    self.vipc.start_listener()

    self.frame_id = 0
    self.period = 1.0 / self.fps if self.fps else 0.05

    self.rga_pool: Optional[RGAPool] = None
    self._rga_dirty = True
    self._reset_rga_pool()

    self.detector: YoloAXCLDetector | None = None
    self.depth_model: DepthAnythingAXCL | None = None
    self._depth_frame_count = 0

    yolo_model = os.getenv("RIGHT_YOLO_MODEL") or os.getenv("SIDE_YOLO_MODEL") or _default_model("yolov8n_seg_ax650.axmodel")
    if yolo_model:
      try:
        input_shape = os.getenv("RIGHT_YOLO_INPUT", os.getenv("SIDE_YOLO_INPUT", "640x640")).lower().replace(" ", "")
        width_str, height_str = input_shape.split("x")
        self.detector = YoloAXCLDetector(
          yolo_model,
          model_format=os.getenv("RIGHT_YOLO_FORMAT", os.getenv("SIDE_YOLO_FORMAT", "yolov8")),
          input_size=(int(width_str), int(height_str)),
          obj_threshold=float(os.getenv("RIGHT_YOLO_CONF", os.getenv("SIDE_YOLO_CONF", "0.25"))),
          nms_threshold=float(os.getenv("RIGHT_YOLO_NMS", os.getenv("SIDE_YOLO_NMS", "0.45"))),
        )
        print(f"✅ Right YOLO (AXCL) loaded: {yolo_model}")
      except Exception as e:
        print(f"⚠️ Right YOLO detector (AXCL) unavailable: {e}")
        self.detector = None

    depth_model_path = os.getenv("RIGHT_DEPTH_MODEL") or os.getenv("SIDE_DEPTH_MODEL") or _default_model("depth_anything_v2_vits_ax650.axmodel")
    if depth_model_path:
      try:
        depth_input = os.getenv("RIGHT_DEPTH_INPUT", os.getenv("SIDE_DEPTH_INPUT", "518x518")).lower().replace(" ", "")
        dw, dh = depth_input.split("x")
        scale_factor = float(os.getenv("RIGHT_DEPTH_SCALE", os.getenv("SIDE_DEPTH_SCALE", "1.0")))
        self.depth_model = DepthAnythingAXCL(
          depth_model_path,
          input_size=(int(dw), int(dh)),
          scale_factor=scale_factor,
          min_depth_m=float(os.getenv("RIGHT_DEPTH_MIN", os.getenv("SIDE_DEPTH_MIN", "0.5"))),
          max_depth_m=float(os.getenv("RIGHT_DEPTH_MAX", os.getenv("SIDE_DEPTH_MAX", "80.0"))),
        )
        print(f"✅ Right Depth-Anything (AXCL) loaded: {depth_model_path}")
      except Exception as e:
        print(f"⚠️ Right depth model (AXCL) unavailable: {e}")
        self.depth_model = None
    self.depth_interval = max(1, int(os.getenv("RIGHT_DEPTH_INTERVAL", os.getenv("SIDE_DEPTH_INTERVAL", "1"))))
    if self.detector is None:
      self._set_health('detector', False)
    if self.depth_model is None:
      self._set_health('depth', False)

    self.K, self.dist, self.R_cam_to_road, self.t_cam_to_road = self._load_calibration(self.width, self.height)
    self.undistort_map1 = None
    self.undistort_map2 = None
    if np.any(np.abs(self.dist) > 1e-6):
      self.undistort_map1, self.undistort_map2 = cv2.initUndistortRectifyMap(
        self.K, self.dist, None, self.K, (self.width, self.height), cv2.CV_32FC1)

    self.prev_tracks: Dict[Tuple[int, int], Tuple[float, float]] = {}

  def _set_health(self, key: str, healthy: bool) -> None:
    param = self.health_keys[key]
    if self._health_states.get(param) == healthy:
      return
    try:
      self.params.put_bool(param, healthy)
    except Exception:
      pass
    self._health_states[param] = healthy

  def _release_camera(self) -> None:
    if self.cap is not None:
      try:
        if self.cap.isOpened():
          self.cap.release()
      except Exception:
        pass
    self.cap = None
    self._rga_dirty = True

  def _open_camera(self, initial: bool = False) -> bool:
    self._release_camera()
    cap = cv2.VideoCapture(RIGHT_CAMERA_PATH, cv2.CAP_V4L2)
    if not cap.isOpened():
      print(f"❌ Unable to open rear-right USB camera at {RIGHT_CAMERA_PATH}")
      self._set_health('camera', False)
      self._restart_time = time.monotonic() + self._restart_cooldown
      return False

    try:
      cap.set(cv2.CAP_PROP_FRAME_WIDTH, RIGHT_CAMERA_WIDTH)
      cap.set(cv2.CAP_PROP_FRAME_HEIGHT, RIGHT_CAMERA_HEIGHT)
      cap.set(cv2.CAP_PROP_FPS, RIGHT_CAMERA_FPS)
      cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc('M', 'J', 'P', 'G'))
      cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

      self.width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
      self.height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
      self.fps = cap.get(cv2.CAP_PROP_FPS) or RIGHT_CAMERA_FPS
      self.period = 1.0 / self.fps if self.fps else 0.05

      self.cap = cap
      self._restart_time = time.monotonic()
      self._rga_dirty = True
      self._set_health('camera', True)
      return True
    except Exception as e:
      print(f"❌ Failed to configure rear-right camera: {e}")
      self._set_health('camera', False)
      if cap.isOpened():
        cap.release()
      self.cap = None
      self._restart_time = time.monotonic() + self._restart_cooldown
      return False

  def _reset_rga_pool(self) -> None:
    if not self._rga_dirty:
      return
    try:
      self.rga_pool = RGAPool(self.width, self.height, VisionStreamType.VISION_STREAM_REAR_RIGHT)
    except Exception as e:
      print(f"⚠️ Right RGA initialization failed: {e}")
      self.rga_pool = None
    finally:
      self._rga_dirty = False

  def _schedule_restart(self) -> None:
    self._set_health('camera', False)
    self._restart_time = time.monotonic() + self._restart_cooldown
    self._release_camera()

  def _ensure_camera(self) -> bool:
    if self.cap is not None and self.cap.isOpened():
      return True
    if time.monotonic() < self._restart_time:
      return False
    if self._open_camera():
      return True
    return False

  def _bgr_to_nv12_fallback(self, bgr_frame: np.ndarray) -> bytes:
    """Software fallback for BGR → NV12 conversion."""
    try:
      yuv_frame = cv2.cvtColor(bgr_frame, cv2.COLOR_BGR2YUV_I420)
      height, width = bgr_frame.shape[:2]

      # Extract Y, U, V planes from I420
      y_plane = yuv_frame[:height, :]
      u_plane = yuv_frame[height:height + height//4, :width//2]
      v_plane = yuv_frame[height + height//4:height + height//2, :width//2]

      # Reshape and interleave U and V for NV12
      u_reshaped = u_plane.reshape(-1)
      v_reshaped = v_plane.reshape(-1)
      uv_interleaved = np.empty((u_reshaped.size + v_reshaped.size,), dtype=np.uint8)
      uv_interleaved[0::2] = u_reshaped
      uv_interleaved[1::2] = v_reshaped

      # Combine Y + UV
      nv12_data = np.concatenate([y_plane.flatten(), uv_interleaved])
      return nv12_data.tobytes()
    except Exception as e:
      print(f"❌ NV12 conversion failed: {e}")
      # Fallback: grayscale
      gray = cv2.cvtColor(bgr_frame, cv2.COLOR_BGR2GRAY)
      height, width = gray.shape
      y_plane = gray.flatten()
      uv_plane = np.zeros(height * width // 2, dtype=np.uint8)
      return np.concatenate([y_plane, uv_plane]).tobytes()

  def _publish_frame(self, frame) -> None:
    frame_proc = frame
    if self.undistort_map1 is not None:
      frame_proc = cv2.remap(frame, self.undistort_map1, self.undistort_map2, cv2.INTER_LINEAR)

    yolo_detections: List[Detection] = []
    yolo_ok = False
    if self.detector is not None:
      try:
        # Use RGA hardware preprocessing for YOLO (resize to 640x640)
        yolo_input = None
        if self.rga_pool is not None:
          yolo_input = self.rga_pool.resize_for_yolo(frame_proc)
        else:
          resize_shape = os.getenv("RIGHT_YOLO_INPUT", os.getenv("SIDE_YOLO_INPUT", "640x640")).lower().replace(" ", "")
          width_str, height_str = resize_shape.split("x")
          yolo_input = cv2.resize(frame_proc, (int(width_str), int(height_str)))

        yolo_detections = self.detector.infer(yolo_input)
        yolo_ok = True
      except Exception as e:
        print(f"⚠️ Right YOLO inference failed: {e}")
        yolo_detections = []
    else:
      yolo_detections = []
    self._set_health('detector', yolo_ok)

    now_monotonic = time.monotonic()
    depth_map: Optional[np.ndarray] = None
    depth_ok = False
    if self.depth_model is not None:
      try:
        if self._depth_frame_count % self.depth_interval == 0:
          result = self.depth_model.infer(frame_proc)
          if result is not None:
            self._last_depth_map = result
            self._last_depth_time = now_monotonic
        if self._last_depth_map is not None and (now_monotonic - self._last_depth_time) <= self._depth_stale_sec:
          depth_map = self._last_depth_map
          depth_ok = True
      except Exception as e:
        print(f"⚠️ Right depth inference failed: {e}")
        if self._last_depth_map is not None and (now_monotonic - self._last_depth_time) <= self._depth_stale_sec:
          depth_map = self._last_depth_map
          depth_ok = False
      finally:
        self._depth_frame_count += 1
    else:
      self._depth_frame_count += 1

    if not depth_ok:
      depth_map = None
    self._set_health('depth', depth_ok)

    # Use RGA hardware for BGR → NV12 conversion
    # Note: set_input_array already called by resize_for_yolo above, no need to call again
    if self.rga_pool is not None:
      nv12_output = self.rga_pool.get_output(self.width, self.height, RgaSURF_FORMAT.RK_FORMAT_YCbCr_420_SP)
      nv12 = nv12_output.to_numpy().tobytes() if nv12_output.valid else self._bgr_to_nv12_fallback(frame_proc)
    else:
      nv12 = self._bgr_to_nv12_fallback(frame_proc)
    ts = int(time.time() * 1e9)

    self.vipc.send(VisionStreamType.VISION_STREAM_REAR_RIGHT, nv12, self.frame_id, ts, ts)

    state_msg = messaging.new_message('rearRightCameraState', valid=True)
    dat = state_msg.rearRightCameraState
    dat.frameId = self.frame_id
    dat.timestampSof = ts
    dat.timestampEof = ts
    dat.transform = [1., 0., 0., 0., 1., 0., 0., 0., 1.]
    self.pm.send('rearRightCameraState', state_msg)

    timestamp_monotonic = now_monotonic
    camera_objects = self._detections_to_objects(yolo_detections, depth_map, timestamp_monotonic) if depth_map is not None else []
    objects_msg = messaging.new_message('rearRightObjects')
    objects_msg.rearRightObjects.objects = camera_objects
    self.pm.send('rearRightObjects', objects_msg)

    self.frame_id += 1

  def run(self) -> None:
    rk = Ratekeeper(self.fps, warning=False)
    try:
      consecutive_failures = 0
      while True:
        if not self._ensure_camera():
          time.sleep(0.1)
          continue

        if self._rga_dirty:
          self._reset_rga_pool()

        ok, frame = self.cap.read() if self.cap is not None else (False, None)
        if not ok or frame is None:
          consecutive_failures += 1
          if consecutive_failures >= 5:
            print("⚠️ Rear-right camera read failures, scheduling restart")
            self._schedule_restart()
            consecutive_failures = 0
            time.sleep(0.1)
          else:
            time.sleep(0.01)
          continue

        consecutive_failures = 0
        self._set_health('camera', True)
        self._publish_frame(frame)
        rk.keep_time()
    finally:
      self._release_camera()

  def _load_calibration(self, width: int, height: int) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    params = Params()
    calib_bytes = params.get("RearRightCameraCalibrationParams", block=False) or params.get("RightCameraCalibrationParams", block=False)
    if calib_bytes:
      try:
        data = json.loads(calib_bytes.decode('utf-8'))
        K = np.array(data["K"], dtype=np.float32)
        R = np.array(data.get("R_cam_to_road", np.eye(3)), dtype=np.float32)
        t = np.array(data.get("t_cam_to_road", [0.0, 0.0, 0.0]), dtype=np.float32).reshape(3, 1)
        dist = np.array(data.get("dist", [0, 0, 0, 0, 0]), dtype=np.float32).reshape(-1)
        return K, dist, R, t
      except Exception as e:
        print(f"⚠️ Failed to parse rear-right camera calibration params: {e}")

    calib_path = os.getenv("REAR_RIGHT_CALIB_JSON", os.getenv("RIGHT_CALIB_JSON"))
    if calib_path and Path(calib_path).exists():
      try:
        with open(calib_path, "r", encoding="utf-8") as f:
          data = json.load(f)
        K = np.array(data["K"], dtype=np.float32)
        R = np.array(data.get("R_cam_to_road", np.eye(3)), dtype=np.float32)
        t = np.array(data.get("t_cam_to_road", [0.0, 0.0, 0.0]), dtype=np.float32).reshape(3, 1)
        dist = np.array(data.get("dist", [0, 0, 0, 0, 0]), dtype=np.float32).reshape(-1)
        return K, dist, R, t
      except Exception as e:
        print(f"⚠️ Failed to load rear-right camera calibration ({calib_path}): {e}")

    fx = float(os.getenv("REAR_RIGHT_FOCAL_PX", os.getenv("RIGHT_FOCAL_PX", str(0.75 * width))))
    fy = float(os.getenv("REAR_RIGHT_FOCAL_PY", os.getenv("RIGHT_FOCAL_PY", str(fx))))
    cx = float(os.getenv("REAR_RIGHT_CX", os.getenv("RIGHT_CX", str(width / 2))))
    cy = float(os.getenv("REAR_RIGHT_CY", os.getenv("RIGHT_CY", str(height / 2))))
    K = np.array([[fx, 0.0, cx],
                  [0.0, fy, cy],
                  [0.0, 0.0, 1.0]], dtype=np.float32)
    dist = np.zeros((5,), dtype=np.float32)

    yaw_deg = float(os.getenv("REAR_RIGHT_YAW_DEG", os.getenv("RIGHT_YAW_DEG", "90.0")))
    pitch_deg = float(os.getenv("REAR_RIGHT_PITCH_DEG", os.getenv("RIGHT_PITCH_DEG", "0.0")))
    roll_deg = float(os.getenv("REAR_RIGHT_ROLL_DEG", os.getenv("RIGHT_ROLL_DEG", "0.0")))

    def rot_x(theta: float) -> np.ndarray:
      c, s = math.cos(theta), math.sin(theta)
      return np.array([[1, 0, 0],
                       [0, c, -s],
                       [0, s, c]], dtype=np.float32)

    def rot_y(theta: float) -> np.ndarray:
      c, s = math.cos(theta), math.sin(theta)
      return np.array([[c, 0, s],
                       [0, 1, 0],
                       [-s, 0, c]], dtype=np.float32)

    def rot_z(theta: float) -> np.ndarray:
      c, s = math.cos(theta), math.sin(theta)
      return np.array([[c, -s, 0],
                       [s, c, 0],
                       [0, 0, 1]], dtype=np.float32)

    yaw = math.radians(yaw_deg)
    pitch = math.radians(pitch_deg)
    roll = math.radians(roll_deg)
    R = rot_z(roll) @ rot_y(pitch) @ rot_x(yaw)
    t = np.array([
      float(os.getenv("REAR_RIGHT_TX", os.getenv("RIGHT_TX", "0.0"))),
      float(os.getenv("REAR_RIGHT_TY", os.getenv("RIGHT_TY", "0.0"))),
      float(os.getenv("REAR_RIGHT_TZ", os.getenv("RIGHT_TZ", "0.0"))),
    ], dtype=np.float32).reshape(3, 1)
    return K, dist, R.astype(np.float32), t

  def _detections_to_objects(self, detections: List[Detection], depth_map: np.ndarray, timestamp: float) -> List[log.CameraObject]:
    """
    Convert YOLO detections to 3D camera objects.
    Uses mask-based depth when available (YOLOv8-seg), falls back to bbox-based depth otherwise.
    """
    fx = self.K[0, 0]
    fy = self.K[1, 1]
    cx = self.K[0, 2]
    cy = self.K[1, 2]

    objects: List[log.CameraObject] = []
    for det in detections:
      x1, y1, x2, y2 = det.bbox
      x1_i, y1_i = int(max(0, min(self.width - 1, math.floor(x1)))), int(max(0, min(self.height - 1, math.floor(y1))))
      x2_i, y2_i = int(max(0, min(self.width - 1, math.ceil(x2)))), int(max(0, min(self.height - 1, math.ceil(y2))))
      if x2_i <= x1_i or y2_i <= y1_i:
        continue

      depth_roi = depth_map[y1_i:y2_i, x1_i:x2_i].astype(np.float32)

      # NEW: Use mask-based depth if segmentation mask is available
      if det.has_mask:
        # Resize mask to match camera resolution if needed
        mask_resized = det.mask
        if det.mask.shape != (self.height, self.width):
          mask_resized = cv2.resize(det.mask.astype(np.uint8), (self.width, self.height), interpolation=cv2.INTER_NEAREST).astype(bool)

        # Extract mask region within bbox
        mask_roi = mask_resized[y1_i:y2_i, x1_i:x2_i]

        # Combine mask with depth validity
        valid_mask = np.isfinite(depth_roi) & (depth_roi > 0.1) & mask_roi

        if not np.any(valid_mask):
          continue

        # Compute median depth from mask pixels (robust to outliers)
        depth = float(np.median(depth_roi[valid_mask]))
        depth_source = log.CameraObject.DepthSource.maskMedian

      else:
        # FALLBACK: Use weighted average (bbox-based depth) for non-segmentation models
        valid_mask = np.isfinite(depth_roi) & (depth_roi > 0.1)
        if not np.any(valid_mask):
          continue

        h_roi, w_roi = depth_roi.shape
        yy, xx = np.meshgrid(np.linspace(0, 1, h_roi), np.linspace(0, 1, w_roi), indexing='ij')
        cx_norm = 0.5
        cy_norm = 0.5
        sigma = 0.25
        weights = np.exp(-(((xx - cx_norm) ** 2 + (yy - cy_norm) ** 2) / (2 * sigma ** 2)))
        weights[~valid_mask] = 0.0
        weight_sum = float(np.sum(weights))
        if weight_sum < 1e-3:
          continue

        depth = float(np.sum(weights * depth_roi) / weight_sum)
        depth_source = log.CameraObject.DepthSource.bboxCenter

      if depth <= 0.1 or not np.isfinite(depth):
        continue

      # Compute weighted centroid based on mask or bbox weights
      h_roi, w_roi = depth_roi.shape
      u_pixels = np.linspace(x1_i, x2_i - 1, w_roi)
      v_pixels = np.linspace(y1_i, y2_i - 1, h_roi)
      uu, vv = np.meshgrid(u_pixels, v_pixels, indexing='xy')

      if det.has_mask:
        # Use mask pixels for weighted centroid
        mask_weights = valid_mask.astype(np.float32)
        mask_weight_sum = float(np.sum(mask_weights))
        if mask_weight_sum < 1e-3:
          continue
        u_weighted = float(np.sum(mask_weights * uu) / mask_weight_sum)
        v_weighted = float(np.sum(mask_weights * vv) / mask_weight_sum)
        depth_std = float(np.std(depth_roi[valid_mask])) if np.sum(valid_mask) > 1 else 0.5
      else:
        # Use Gaussian weights for weighted centroid
        u_weighted = float(np.sum(weights * uu) / weight_sum)
        v_weighted = float(np.sum(weights * vv) / weight_sum)
        depth_std = float(np.sqrt(np.sum(weights * (depth_roi - depth) ** 2) / weight_sum)) if weight_sum > 0 else 0.5

      x_cam = (u_weighted - cx) * depth / fx
      y_cam = (v_weighted - cy) * depth / fy
      cam_point = np.array([x_cam, y_cam, depth], dtype=np.float32).reshape(3, 1)
      road_point = self.R_cam_to_road @ cam_point + self.t_cam_to_road

      centroid_u = 0.5 * (x1 + x2)
      centroid_v = 0.5 * (y1 + y2)
      key = (int(det.cls_id), int(centroid_u // 20))
      prev = self.prev_tracks.get(key)
      v_rel = 0.0
      if prev is not None:
        prev_time, prev_depth = prev
        dt = timestamp - prev_time
        if dt > 1e-3:
          v_rel = (depth - prev_depth) / dt
      self.prev_tracks[key] = (timestamp, depth)

      obj = log.CameraObject.new_message()
      obj.trackId = -1
      obj.dRel = float(road_point[0, 0])
      obj.yRel = float(road_point[1, 0])
      obj.vRel = float(v_rel)
      obj.prob = det.score
      obj.x = [float(x1), float(x2)]
      obj.y = [float(y1), float(y2)]
      obj.v = []
      obj.xStd = depth_std
      obj.yStd = 0.5
      obj.vStd = 1.0
      obj.depthSource = depth_source  # maskMedian (accurate) or bboxCenter (fallback)
      objects.append(obj)

    return objects


def main() -> None:
  RightD().run()


if __name__ == "__main__":
  main()
