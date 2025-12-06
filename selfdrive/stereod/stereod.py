#!/usr/bin/env python3
"""
Stereo camera daemon for the RK3588 platform.

Responsibilities:
  * Capture frames from the left/right stereo cameras
  * Rectify, compute disparity, and reproject to XYZ/depth
  * Run YOLO on the rectified left image (if a model is configured)
  * Cluster "unknown" obstacles directly from the depth map
  * Publish depth via VisionIPC and camera objects via cereal.messaging

Configuration is exposed via environment variables (see constants below).
"""

from __future__ import annotations

import json
import math
import os
import time
import logging
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import cv2
import numpy as np
import cereal.messaging as messaging
from cereal import log
from msgq.visionipc import VisionIpcServer, VisionStreamType
from openpilot.common.params import Params
from openpilot.common.realtime import Ratekeeper
from openpilot.common.hardware.base import SessionHandle, AccelerationTask
from openpilot.common.hardware.rk3588.accel import RGABackend
from openpilot.common.inference import get_inference_client, InferenceClient
from openpilot.common.inference.types import Detection as ManagerDetection
from openpilot.system.hardware import HARDWARE
from selfdrive.camerad.camera import RK3588Camera
from selfdrive.modeld.vision.yolo_rknn import YoloRKNNDetector, Detection
from openpilot.selfdrive.stereod.calibration import (
  StereoDepthCorrector,
  StereoVisionCalibrator,
  CalibratedDepthMap,
)

try:
  from selfdrive.modeld.vision.pp_liteseg_rknn import PPLiteSegRKNN
except ImportError:
  PPLiteSegRKNN = None  # Optional dependency; segmentation disabled if unavailable

EP_STEREO_ENABLED = "EPStereoEnabled"
EP_STEREO_AVAILABLE = "EPStereoAvailable"

STEREO_LEFT_ID = "stereo_left_camera"
STEREO_RIGHT_ID = "stereo_right_camera"
PIXEL_SIZE_MM = float(os.getenv("STEREO_PIXEL_SIZE_MM", "0.002"))
MAX_DEPTH_METERS = float(os.getenv("STEREO_MAX_DEPTH_M", "60.0"))
DEFAULT_NUM_DISPARITIES = int(os.getenv("STEREO_NUM_DISPARITIES", "160"))
DEFAULT_BLOCK_SIZE = int(os.getenv("STEREO_BLOCK_SIZE", "5"))
MATCHER_TYPE = os.getenv("STEREO_MATCHER", "SGBM").lower()
DOWNSCALE = max(1, int(os.getenv("STEREO_DOWNSCALE", "2")))
STEREO_YOLO_MODEL = os.getenv("STEREO_YOLO_MODEL")
STEREO_YOLO_FORMAT = os.getenv("STEREO_YOLO_FORMAT", "yolov8")
STEREO_YOLO_INPUT = tuple(int(v) for v in os.getenv("STEREO_YOLO_INPUT", "640x640").lower().replace(" ", "").split("x"))
STEREO_YOLO_CONF = float(os.getenv("STEREO_YOLO_CONF", "0.25"))
STEREO_YOLO_NMS = float(os.getenv("STEREO_YOLO_NMS", "0.45"))

# Default model path for road segmentation (PP-LiteSeg)
_DEFAULT_SEG_MODEL = Path("/data/models/pp_liteseg_rk3588.rknn")
STEREO_SEG_MODEL = os.getenv("STEREO_SEG_MODEL", str(_DEFAULT_SEG_MODEL) if _DEFAULT_SEG_MODEL.exists() else "")
STEREO_SEG_INPUT = tuple(int(v) for v in os.getenv("STEREO_SEG_INPUT", "512x512").lower().replace(" ", "").split("x"))
STEREO_SEG_INTERVAL = max(1, int(os.getenv("STEREO_SEG_INTERVAL", "2")))
STEREO_SEG_INCLUDE_SIDEWALK = os.getenv("STEREO_SEG_INCLUDE_SIDEWALK", "0").lower() in ("1", "true", "yes", "on")

STEREO_USE_INFERENCE_CLIENT = os.getenv("STEREO_USE_INFERENCE_CLIENT", "1").strip().lower() not in ("0", "false", "off", "no")
STEREO_INFERENCE_MODEL_ID = os.getenv("STEREO_INFERENCE_MODEL_ID", "stereo_yolo").strip()


CAMERA_RESTART_COOLDOWN_SEC = float(os.getenv("STEREO_RESTART_COOLDOWN_SEC", "1.0"))

logger = logging.getLogger(__name__)

# YOLO class label → ObstacleType mapping
YOLO_LABEL_TO_OBSTACLE_TYPE = {
  # Dynamic vehicles (gridd processes these)
  "car": log.CameraObject.ObstacleType.vehicle,
  "truck": log.CameraObject.ObstacleType.vehicle,
  "bus": log.CameraObject.ObstacleType.vehicle,
  "train": log.CameraObject.ObstacleType.vehicle,
  # Motorcycles/bicycles (gridd processes)
  "motorcycle": log.CameraObject.ObstacleType.motorcycle,
  "bicycle": log.CameraObject.ObstacleType.motorcycle,
  "motorbike": log.CameraObject.ObstacleType.motorcycle,
  # People (gridd processes)
  "person": log.CameraObject.ObstacleType.person,
  "pedestrian": log.CameraObject.ObstacleType.person,
  # Animals (gridd processes as dynamic)
  "dog": log.CameraObject.ObstacleType.animal,
  "cat": log.CameraObject.ObstacleType.animal,
  "cow": log.CameraObject.ObstacleType.animal,
  "horse": log.CameraObject.ObstacleType.animal,
  "sheep": log.CameraObject.ObstacleType.animal,
  "elephant": log.CameraObject.ObstacleType.animal,
  "bird": log.CameraObject.ObstacleType.animal,
  "bear": log.CameraObject.ObstacleType.animal,
  # Static infrastructure (groundd processes these)
  "traffic light": log.CameraObject.ObstacleType.trafficLight,
  "stop sign": log.CameraObject.ObstacleType.trafficLight,  # Treat as static signage
  # Static road markers (groundd processes)
  "traffic cone": log.CameraObject.ObstacleType.cone,
  "cone": log.CameraObject.ObstacleType.cone,
  "barrier": log.CameraObject.ObstacleType.cone,
  # Potholes (groundd processes) - custom model class
  "pothole": log.CameraObject.ObstacleType.bump,  # Will be refined by geometry
}


class StereoD:
  def _param_enabled(self) -> bool:
    try:
      return self.params.get_bool(EP_STEREO_ENABLED)
    except Exception:
      return True

  def _set_available(self, available: bool) -> None:
    try:
      self.params.put_bool(EP_STEREO_AVAILABLE, available)
    except Exception:
      pass

  def __init__(self) -> None:
    configs: Dict[str, dict] = {cfg['id']: cfg for cfg in HARDWARE.get_camera_configs()}
    if STEREO_LEFT_ID not in configs or STEREO_RIGHT_ID not in configs:
      raise RuntimeError("Stereo camera configuration missing from hardware profile")

    self.left_cfg = configs[STEREO_LEFT_ID]
    self.right_cfg = configs[STEREO_RIGHT_ID]

    self.params = Params()
    if not self._param_enabled():
      logger.info("StereoD: disabled via EPStereoEnabled parameter")
      self._set_available(False)
      raise SystemExit(0)
    self._set_available(False)
    self._health_keys = {'left': "StereoLeftCameraReady", 'right': "StereoRightCameraReady"}
    self._camera_health: Dict[str, bool] = {side: False for side in self._health_keys}
    self._camera_restart_time: Dict[str, float] = {side: 0.0 for side in self._health_keys}

    self.left_cam: Optional[RK3588Camera] = None
    self.right_cam: Optional[RK3588Camera] = None
    self.left_gen = None
    self.right_gen = None

    if not self._restart_camera('left', initial=True) or not self._restart_camera('right', initial=True):
      raise RuntimeError("Failed to initialize stereo cameras")
    self._set_available(True)

    self.baseline_m = self.left_cfg.get('baseline_mm', 80.0) / 1000.0
    lens_focal_mm = self.left_cfg.get('lens_focal_mm', 2.8)
    self.focal_px = lens_focal_mm / PIXEL_SIZE_MM

    self.pm = messaging.PubMaster(['stereoObjects', 'stereoGround'])
    self.sm = messaging.SubMaster(['liveCalibration'])  # Subscribe for pitch correction
    self.vipc = VisionIpcServer("stereod")
    self.vipc.create_buffers(VisionStreamType.VISION_STREAM_STEREO_LEFT, 20, self.left_cam.W, self.left_cam.H)
    self.vipc.create_buffers(VisionStreamType.VISION_STREAM_STEREO_RIGHT, 20, self.right_cam.W, self.right_cam.H)
    self.vipc.create_buffers(VisionStreamType.VISION_STREAM_STEREO_DEPTH, 20, self.left_cam.W, self.left_cam.H)
    # XYZ point cloud stream: 3 channels (X, Y, Z) of float32 = 12 bytes/pixel
    self.vipc.create_buffers(VisionStreamType.VISION_STREAM_STEREO_XYZ, 20, self.left_cam.W, self.left_cam.H)
    self.vipc.start_listener()

    self.left_frame = 0
    self.right_frame = 0
    self.depth_frame = 0
    self.xyz_frame = 0

    # Frame ID persistence across daemon restarts
    self._load_persistent_frame_ids()

    self.M1, self.dist1, self.M2, self.dist2, self.R, self.T = self._load_calibration(self.left_cam.W, self.left_cam.H)
    self.R1, self.R2, self.P1, self.P2, self.Q = self._setup_rectification(self.left_cam.W, self.left_cam.H)
    self.Q = self.Q.astype(np.float32)

    self.downscale = DOWNSCALE
    self._refresh_camera_geometry()
    self.log_counter = 0

    self.detector: YoloRKNNDetector | None = None
    if STEREO_YOLO_MODEL:
      try:
        self.detector = YoloRKNNDetector(
          STEREO_YOLO_MODEL,
          model_format=STEREO_YOLO_FORMAT,
          input_size=(STEREO_YOLO_INPUT[0], STEREO_YOLO_INPUT[1]),
          obj_threshold=STEREO_YOLO_CONF,
          nms_threshold=STEREO_YOLO_NMS,
        )
      except Exception as e:
        logger.warning("Failed to initialize stereo YOLO detector: %s", e)
        self.detector = None

    logger.info("Stereo matcher: %s numDisp=%d block=%d downscale=%dx", MATCHER_TYPE.upper(), self.num_disparities, self.matcher_block_size, self.downscale)
    logger.info(
      "Stereo geometry (%s): baseline=%.3f m fx=%.1f cx=%.1f cy=%.1f", self.calibration_source, self.baseline_m, self.M1[0, 0], self.M1[0, 2], self.M1[1, 2]
    )
    if self.detector is not None:
      model_name = Path(STEREO_YOLO_MODEL).name if STEREO_YOLO_MODEL else "unknown"
      logger.info(
        "Stereo YOLO: %s format=%s input=%dx%d conf=%.2f nms=%.2f",
        model_name,
        STEREO_YOLO_FORMAT,
        STEREO_YOLO_INPUT[0],
        STEREO_YOLO_INPUT[1],
        STEREO_YOLO_CONF,
        STEREO_YOLO_NMS,
      )

    self.seg_model: PPLiteSegRKNN | None = None
    self.seg_interval = STEREO_SEG_INTERVAL
    self._seg_frame_counter = 0
    self._last_seg_mask: np.ndarray | None = None
    self.seg_road_labels: set[int] = set()
    if STEREO_SEG_MODEL and PPLiteSegRKNN is not None:
      seg_path = Path(STEREO_SEG_MODEL)
      if seg_path.exists():
        try:
          self.seg_model = PPLiteSegRKNN(str(seg_path), input_size=(STEREO_SEG_INPUT[0], STEREO_SEG_INPUT[1]))
          self.seg_road_labels = {self.seg_model.ROAD_ID}
          if STEREO_SEG_INCLUDE_SIDEWALK:
            self.seg_road_labels.add(self.seg_model.SIDEWALK_ID)
          logger.info("PP-LiteSeg enabled (%s), interval=%d, sidewalk=%s", seg_path.name, self.seg_interval, "on" if STEREO_SEG_INCLUDE_SIDEWALK else "off")
        except Exception as e:
          logger.warning("Failed to initialize PP-LiteSeg model at %s: %s", seg_path, e)
          self.seg_model = None
      else:
        logger.warning("PP-LiteSeg model path missing: %s, segmentation disabled", seg_path)
    elif STEREO_SEG_MODEL and PPLiteSegRKNN is None:
      logger.warning("PP-LiteSeg requested but rknnlite is unavailable; install rknn-toolkit-lite2 to enable segmentation")

    self.ratekeeper = Ratekeeper(self.left_cam.sensor_specs['fps'], warning=False)

    self._rga_backend: RGABackend | None = None
    self._rga_handle: SessionHandle | None = None  # need import SessionHandle? not yet.
    self._rga_resize_task = AccelerationTask(name="stereo_rga_resize", priority=5)

    self._inference_client: InferenceClient | None = None
    self._inference_model_id = STEREO_INFERENCE_MODEL_ID if STEREO_INFERENCE_MODEL_ID else None
    if STEREO_USE_INFERENCE_CLIENT and self._inference_model_id:
      try:
        self._inference_client = get_inference_client()
        logger.info("Stereo inference client enabled (model=%s)", self._inference_model_id)
      except Exception as e:
        logger.warning("Failed to initialize inference client, falling back to local RKNN: %s", e)
        self._inference_client = None

    # Memory pressure detection
    self._memory_pressure_threshold = 0.85  # 85% memory usage threshold
    self._last_memory_check = 0.0
    self._memory_check_interval = 5.0  # Check memory every 5 seconds

    # Stereo calibration (Layer 1: Geometric Calibration)
    self.depth_corrector = StereoDepthCorrector()
    self.vision_calibrator = StereoVisionCalibrator()
    self.calibrated_depth = CalibratedDepthMap(self.depth_corrector, self.vision_calibrator)

    # Load saved calibration from Params (like calibrationd does)
    if self.vision_calibrator.load_from_params(self.params):
      logger.info("Stereo calibration loaded from Params: %s", self.vision_calibrator.get_calibration_status())
    else:
      logger.info("Stereo calibration: starting from scratch (no saved calibration)")

    self._last_calib_save_time = 0.0
    self._calib_save_interval = 10.0  # Save every 10 seconds when calibrated

  def _set_camera_health(self, side: str, healthy: bool) -> None:
    if self._camera_health.get(side) == healthy:
      return
    self._camera_health[side] = healthy
    key = self._health_keys[side]
    try:
      self.params.put_bool(key, healthy)
    except Exception:
      pass

  def _load_persistent_frame_ids(self):
    """Load persistent frame IDs from params to maintain continuity across restarts."""
    try:
      left_frame_str = self.params.get("StereoLeftFrameId", "0")
      right_frame_str = self.params.get("StereoRightFrameId", "0")
      depth_frame_str = self.params.get("StereoDepthFrameId", "0")

      self.left_frame = max(0, int(left_frame_str))
      self.right_frame = max(0, int(right_frame_str))
      self.depth_frame = max(0, int(depth_frame_str))
      logger.info("Loaded persistent frame IDs: left=%d right=%d depth=%d", self.left_frame, self.right_frame, self.depth_frame)
    except Exception as e:
      logger.warning("Failed to load persistent frame IDs: %s", e)
      self.left_frame = self.right_frame = self.depth_frame = 0

  def _save_persistent_frame_ids(self):
    """Save current frame IDs to params for persistence across restarts."""
    try:
      self.params.put("StereoLeftFrameId", str(self.left_frame))
      self.params.put("StereoRightFrameId", str(self.right_frame))
      self.params.put("StereoDepthFrameId", str(self.depth_frame))
    except Exception as e:
      logger.warning("Failed to save persistent frame IDs: %s", e)

  def _check_memory_pressure(self) -> bool:
    """Check if system is under memory pressure."""
    current_time = time.time()
    if current_time - self._last_memory_check < self._memory_check_interval:
      return False  # Don't check too frequently

    self._last_memory_check = current_time

    try:
      # Read memory usage from /proc/meminfo
      with open('/proc/meminfo', 'r') as f:
        meminfo = f.read()

      # Parse memory values
      mem_total = 0
      mem_available = 0

      for line in meminfo.split('\n'):
        if line.startswith('MemTotal:'):
          mem_total = int(line.split()[1]) * 1024  # Convert to bytes
        elif line.startswith('MemAvailable:'):
          mem_available = int(line.split()[1]) * 1024  # Convert to bytes

      if mem_total > 0:
        memory_usage = 1.0 - (mem_available / mem_total)
        if memory_usage > self._memory_pressure_threshold:
          logger.warning("Memory pressure detected: %.1f%% usage", memory_usage * 100.0)
          return True
    except Exception as e:
      logger.warning("Memory pressure check failed: %s", e)

    return False

  def _ensure_rga_handle(self) -> None:
    if self.left_cam is None:
      return
    if self._rga_backend is None:
      self._rga_backend = RGABackend()
    if self._rga_handle is None:
      self._rga_handle = self._rga_backend.open(self.left_cam.W, self.left_cam.H, VisionStreamType.VISION_STREAM_STEREO_LEFT)

  def _release_rga_handle(self) -> None:
    if self._rga_backend is not None and self._rga_handle is not None:
      try:
        self._rga_backend.close(self._rga_handle)
      except Exception as e:
        logger.debug("RGA handle close failed: %s", e)
      self._rga_handle = None

  def _cleanup_rga_resources(self):
    """Clean up RGA pool resources in error conditions."""
    try:
      self._release_rga_handle()
    except Exception as e:
      logger.warning("RGA cleanup failed: %s", e)

  def _handle_memory_pressure(self):
    """Handle memory pressure by cleaning up resources."""
    logger.info("Handling memory pressure...")

    # Clean up RGA resources
    self._cleanup_rga_resources()

    # Force garbage collection
    import gc

    gc.collect()

    # Clear any cached segmentation masks
    self._last_seg_mask = None

    logger.info("Memory pressure handled")

  def cleanup(self):
    """Cleanup resources and save persistent state."""
    logger.info("StereoD cleanup...")

    # Save persistent frame IDs
    self._save_persistent_frame_ids()

    # Clean up RGA resources
    self._cleanup_rga_resources()

    # Release cameras
    self._release_camera('left')
    self._release_camera('right')

    # Update health states
    for side in self._health_keys:
      self._set_camera_health(side, False)
    self._set_available(False)

    logger.info("StereoD cleanup complete")

  def _release_camera(self, side: str) -> None:
    cam = self.left_cam if side == 'left' else self.right_cam
    if cam is not None and hasattr(cam, 'cap'):
      try:
        if cam.cap is not None and cam.cap.isOpened():
          cam.cap.release()
      except Exception:
        pass
    if side == 'left':
      self.left_cam = None
      self.left_gen = None
    else:
      self.right_cam = None
      self.right_gen = None

  def _restart_camera(self, side: str, initial: bool = False) -> bool:
    cfg = self.left_cfg if side == 'left' else self.right_cfg
    now = time.time()
    if not initial and now - self._camera_restart_time[side] < CAMERA_RESTART_COOLDOWN_SEC:
      return False

    if not initial:
      logger.info("Restarting %s stereo camera", side)
      self._release_camera(side)

    cam: Optional[RK3588Camera] = None
    try:
      cam = RK3588Camera(
        cam_type_state="leftStereoCameraState" if side == 'left' else "rightStereoCameraState",
        stream_type=VisionStreamType.VISION_STREAM_STEREO_LEFT if side == 'left' else VisionStreamType.VISION_STREAM_STEREO_RIGHT,
        device_path=cfg.get('device', '/dev/video2' if side == 'left' else '/dev/video3'),
        cam_id=STEREO_LEFT_ID if side == 'left' else STEREO_RIGHT_ID,
      )
      gen = cam.read_frames()
    except Exception as e:
      logger.error("Failed to initialize %s stereo camera: %s", side, e)
      self._set_camera_health(side, False)
      self._camera_restart_time[side] = now
      self._set_available(False)
      return False

    if side == 'left':
      self.left_cam = cam
      self.left_gen = gen
    else:
      self.right_cam = cam
      self.right_gen = gen

    self._camera_restart_time[side] = now
    self._set_camera_health(side, True)
    if self.left_cam is not None and self.right_cam is not None:
      self._set_available(True)

    if hasattr(self, "M1") and self.left_cam is not None and self.right_cam is not None:
      self._refresh_camera_geometry()
    return True

  def _refresh_camera_geometry(self) -> None:
    if self.left_cam is None or self.right_cam is None:
      return

    self.R1, self.R2, self.P1, self.P2, self.Q = self._setup_rectification(self.left_cam.W, self.left_cam.H)
    self.left_map1, self.left_map2 = cv2.initUndistortRectifyMap(self.M1, self.dist1, self.R1, self.P1, (self.left_cam.W, self.left_cam.H), cv2.CV_32FC1)
    self.right_map1, self.right_map2 = cv2.initUndistortRectifyMap(self.M2, self.dist2, self.R2, self.P2, (self.right_cam.W, self.right_cam.H), cv2.CV_32FC1)
    self.Q = self.Q.astype(np.float32)

    self.ds_width = max(16, self.left_cam.W // self.downscale)
    self.ds_height = max(16, self.left_cam.H // self.downscale)

    base_num_disp = max(16, DEFAULT_NUM_DISPARITIES // self.downscale)
    self.num_disparities = self._compute_num_disparities(base_num_disp)
    base_block = max(3, DEFAULT_BLOCK_SIZE // self.downscale)
    self.matcher_block_size = self._sanitize_block_size(base_block)
    self.stereo_matcher = self._build_matcher()

    try:
      self._ensure_rga_handle()
    except Exception as e:
      logger.warning("Failed to initialize stereo RGA backend: %s", e)

  def _get_frame(self, side: str) -> Optional[bytes]:
    attempts = 0
    while attempts < 2:
      gen = self.left_gen if side == 'left' else self.right_gen
      if gen is None:
        if not self._restart_camera(side):
          break
        attempts += 1
        continue
      try:
        frame = next(gen)
        self._set_camera_health(side, True)
        self._set_available(True)
        return frame
      except StopIteration:
        logger.warning("%s stereo generator exhausted; attempting restart", side)
        self._set_camera_health(side, False)
        self._release_camera(side)
      except Exception as e:
        logger.warning("%s stereo frame error: %s", side, e)
        self._set_camera_health(side, False)
        self._release_camera(side)
      if not self._restart_camera(side):
        break
      attempts += 1
    self._set_available(False)
    return None

  @staticmethod
  def _compute_num_disparities(num_disparities: int) -> int:
    value = max(16, num_disparities)
    return value + (16 - value % 16) if value % 16 != 0 else value

  @staticmethod
  def _sanitize_block_size(block_size: int) -> int:
    value = max(3, block_size)
    return value if value % 2 == 1 else value + 1

  def _load_calibration(self, width: int, height: int) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Load stereo calibration in priority order: factory -> runtime -> assumed."""

    # Priority 1: Factory calibration (offline calibration from tools/factory_calibration)
    factory_result = self._load_factory_calibration(width, height)
    if factory_result is not None:
      logger.info("✅ Using FACTORY calibration from /data/calibration/")
      self.calibration_source = "factory:/data/calibration/"
      return factory_result

    # Priority 2: Runtime calibration (from StereoCalibrationParams)
    params = Params()
    calib_bytes = params.get("StereoCalibrationParams", block=False)

    if calib_bytes is not None:
      try:
        import json

        calib_dict = json.loads(calib_bytes)

        M1 = np.array(calib_dict['M1'])
        dist1 = np.array(calib_dict['dist1'])
        M2 = np.array(calib_dict['M2'])
        dist2 = np.array(calib_dict['dist2'])
        R = np.array(calib_dict['R'])
        T = np.array(calib_dict['T'])

        self.baseline_m = np.linalg.norm(T)
        logger.info(f"✅ Using RUNTIME calibration from StereoCalibrationParams")
        self.calibration_source = "runtime:StereoCalibrationParams"
        return M1, dist1, M2, dist2, R, T

      except Exception as e:
        logger.warning(f"Failed to parse StereoCalibrationParams: {e}")

    # Priority 3: Load from file (legacy support)
    calib_path = Path("/data/stereo_calibration.npz")
    if calib_path.exists():
      try:
        data = np.load(calib_path)
        M1, dist1 = data['M1'], data['dist1']
        M2, dist2 = data['M2'], data['dist2']
        R, T = data['R'], data['T']
        self.baseline_m = np.linalg.norm(T)
        logger.info(f"✅ Using calibration from file: {calib_path}")
        self.calibration_source = f"file:{calib_path}"
        return M1, dist1, M2, dist2, R, T

      except Exception as e:
        logger.warning(f"Failed to load stereo calibration ({calib_path}): {e}")

    # Priority 4: ASSUMED calibration (hardware specs)
    logger.warning("⚠️  Using ASSUMED calibration (no factory or runtime calibration found)")
    self.calibration_source = "assumed"
    return self._get_assumed_calibration(width, height)

  def _load_factory_calibration(self, width: int, height: int) -> Optional[Tuple]:
    """Load factory calibration from /data/calibration/ directory."""
    try:
      from pathlib import Path
      import json

      # Check for factory calibration files
      calib_dir = Path("/data/calibration")
      if not calib_dir.exists():
        return None

      left_intrinsic_path = calib_dir / "camera_intrinsics_video2.json"
      right_intrinsic_path = calib_dir / "camera_intrinsics_video3.json"
      stereo_path = calib_dir / "stereo_calibration.json"

      # All three files must exist
      if not (left_intrinsic_path.exists() and right_intrinsic_path.exists() and stereo_path.exists()):
        return None

      # Load left camera intrinsics
      with open(left_intrinsic_path) as f:
        left_calib = json.load(f)

      M1 = np.array(
        [
          [left_calib['camera_matrix']['fx'], 0, left_calib['camera_matrix']['cx']],
          [0, left_calib['camera_matrix']['fy'], left_calib['camera_matrix']['cy']],
          [0, 0, 1],
        ]
      )

      dist1 = np.array(
        [
          left_calib['distortion']['k1'],
          left_calib['distortion']['k2'],
          left_calib['distortion']['p1'],
          left_calib['distortion']['p2'],
          left_calib['distortion'].get('k3', 0.0),
        ]
      )

      # Load right camera intrinsics
      with open(right_intrinsic_path) as f:
        right_calib = json.load(f)

      M2 = np.array(
        [
          [right_calib['camera_matrix']['fx'], 0, right_calib['camera_matrix']['cx']],
          [0, right_calib['camera_matrix']['fy'], right_calib['camera_matrix']['cy']],
          [0, 0, 1],
        ]
      )

      dist2 = np.array(
        [
          right_calib['distortion']['k1'],
          right_calib['distortion']['k2'],
          right_calib['distortion']['p1'],
          right_calib['distortion']['p2'],
          right_calib['distortion'].get('k3', 0.0),
        ]
      )

      # Load stereo extrinsics
      with open(stereo_path) as f:
        stereo_calib = json.load(f)

      R = np.array(stereo_calib['rotation_matrix'])
      T = np.array(stereo_calib['translation_vector'])
      self.baseline_m = stereo_calib['baseline_m']

      # Quality validation
      if (
        left_calib['quality'].get('calibration_valid', False)
        and right_calib['quality'].get('calibration_valid', False)
        and stereo_calib['quality'].get('calibration_valid', False)
      ):
        logger.info(f"Factory calibration quality checks passed:")
        logger.info(f"  Left reprojection error: {left_calib['quality']['reprojection_error_px']:.3f}px")
        logger.info(f"  Right reprojection error: {right_calib['quality']['reprojection_error_px']:.3f}px")
        logger.info(f"  Stereo baseline: {self.baseline_m * 1000:.2f}mm")
        logger.info(f"  Stereo rotation: {stereo_calib['rotation_angle_deg']:.2f}°")
      else:
        logger.warning("Factory calibration exists but quality checks failed - using anyway")

      return M1, dist1, M2, dist2, R, T

    except Exception as e:
      logger.warning(f"Failed to load factory calibration: {e}")
      return None

  def _check_calibration_divergence(self) -> None:
    """Validate factory vs runtime calibration divergence."""
    if self.calibration_source != "factory:/data/calibration/":
      return  # No factory calibration to validate against

    if not hasattr(self, 'vision_calibrator') or not self.vision_calibrator:
      return

    # Wait for runtime calibration to converge
    if not self.vision_calibrator.is_calibrated():
      return

    try:
      # Get factory baseline
      factory_baseline_m = self.baseline_m

      # Get runtime scale adjustment
      runtime_params = self.vision_calibrator.get_calibration_params()
      if not runtime_params:
        return

      lateral_scale = runtime_params.get('lateral_scale', 1.0)

      # Compute effective baseline after runtime adjustment
      effective_baseline_m = factory_baseline_m * lateral_scale

      # Compute divergence percentage
      divergence_pct = abs(effective_baseline_m - factory_baseline_m) / factory_baseline_m * 100.0

      # Store divergence in params for UI
      self.params.put("StereoDivergencePct", f"{divergence_pct:.1f}")

      # Validation thresholds
      if divergence_pct < 5.0:
        # Normal - expected variation
        status = "normal"
        logger.debug(f"Calibration divergence: {divergence_pct:.1f}% (normal)")

      elif divergence_pct < 10.0:
        # Warning - moderate divergence
        status = "warning"
        logger.warning(f"⚠️  Moderate calibration divergence detected: {divergence_pct:.1f}%")
        logger.warning(f"   Factory baseline: {factory_baseline_m * 1000:.2f}mm")
        logger.warning(f"   Runtime suggests: {effective_baseline_m * 1000:.2f}mm")
        logger.warning(f"   This may indicate camera mounting variation")

      elif divergence_pct < 20.0:
        # Error - significant divergence
        status = "error"
        logger.error(f"❌ Significant calibration divergence: {divergence_pct:.1f}%!")
        logger.error(f"   Factory baseline: {factory_baseline_m * 1000:.2f}mm")
        logger.error(f"   Runtime suggests: {effective_baseline_m * 1000:.2f}mm")
        logger.error(f"   Possible causes:")
        logger.error(f"   - Factory calibration incorrect")
        logger.error(f"   - Camera hardware moved after calibration")
        logger.error(f"   - Lens damage or thermal stress")
        logger.error(f"   Recommendation: Recalibrate factory calibration")

      else:
        # Critical - massive divergence
        status = "critical"
        logger.critical(f"🚨 CRITICAL calibration divergence: {divergence_pct:.1f}%!")
        logger.critical(f"   Factory baseline: {factory_baseline_m * 1000:.2f}mm")
        logger.critical(f"   Runtime suggests: {effective_baseline_m * 1000:.2f}mm")
        logger.critical(f"   IMMEDIATE ACTION REQUIRED:")
        logger.critical(f"   1. Check if cameras physically moved")
        logger.critical(f"   2. Recalibrate factory calibration")
        logger.critical(f"   3. Verify hardware integrity")

      # Store status for UI
      self.params.put("StereoDivergenceStatus", status)
      self.params.put("StereoFactoryBaseline", f"{factory_baseline_m * 1000:.2f}")
      self.params.put("StereoRuntimeBaseline", f"{effective_baseline_m * 1000:.2f}")
      self.params.put("StereoCalibrationSource", self.calibration_source)

    except Exception as e:
      logger.warning(f"Calibration divergence check failed: {e}")

  def _get_assumed_calibration(self, width: int, height: int) -> Tuple:
    params = Params()
    calib_bytes = params.get("StereoCalibrationParams", block=False)
    if calib_bytes:
      try:
        data = json.loads(calib_bytes.decode('utf-8'))
        m1 = np.array(data["M1"], dtype=np.float32)
        dist1 = np.array(data.get("dist1", [0, 0, 0, 0, 0]), dtype=np.float32).reshape(-1)
        m2 = np.array(data["M2"], dtype=np.float32)
        dist2 = np.array(data.get("dist2", [0, 0, 0, 0, 0]), dtype=np.float32).reshape(-1)
        R = np.array(data.get("R", np.eye(3)), dtype=np.float32)
        T = np.array(data.get("T", [-self.baseline_m, 0.0, 0.0]), dtype=np.float32).reshape(3, 1)
        self.calibration_source = "params:StereoCalibrationParams"
        self.baseline_m = float(np.linalg.norm(T))
        return m1, dist1, m2, dist2, R, T
      except Exception as e:
        logger.warning("Failed to parse StereoCalibrationParams: %s", e)

    calib_path = os.getenv("STEREO_CALIB_JSON")
    if calib_path and Path(calib_path).exists():
      try:
        with open(calib_path, "r", encoding="utf-8") as f:
          data = json.load(f)
        m1 = np.array(data["M1"], dtype=np.float32)
        dist1 = np.array(data.get("dist1", [0, 0, 0, 0, 0]), dtype=np.float32).reshape(-1)
        m2 = np.array(data["M2"], dtype=np.float32)
        dist2 = np.array(data.get("dist2", [0, 0, 0, 0, 0]), dtype=np.float32).reshape(-1)
        R = np.array(data.get("R", np.eye(3)), dtype=np.float32)
        T = np.array(data.get("T", [-self.baseline_m, 0.0, 0.0]), dtype=np.float32).reshape(3, 1)
        self.calibration_source = f"file:{calib_path}"
        self.baseline_m = float(np.linalg.norm(T))
        return m1, dist1, m2, dist2, R, T
      except Exception as e:
        logger.warning("Failed to load stereo calibration (%s): %s", calib_path, e)

    self.calibration_source = "assumed"
    fx = float(os.getenv("STEREO_FOCAL_PX", str(self.focal_px)))
    fy = float(os.getenv("STEREO_FOCAL_PY", str(self.focal_px)))
    cx = float(os.getenv("STEREO_CX", str(width / 2.0)))
    cy = float(os.getenv("STEREO_CY", str(height / 2.0)))
    baseline = float(os.getenv("STEREO_BASELINE_M", str(self.baseline_m)))
    self.baseline_m = baseline

    M1 = np.array([[fx, 0.0, cx], [0.0, fy, cy], [0.0, 0.0, 1.0]], dtype=np.float32)
    M2 = M1.copy()
    dist = np.zeros((5,), dtype=np.float32)
    R = np.eye(3, dtype=np.float32)
    T = np.array([-baseline, 0.0, 0.0], dtype=np.float32).reshape(3, 1)
    return M1, dist, M2, dist.copy(), R, T

  def _setup_rectification(self, width: int, height: int) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    flags = cv2.CALIB_ZERO_DISPARITY
    R1, R2, P1, P2, Q, _, _ = cv2.stereoRectify(self.M1, self.dist1, self.M2, self.dist2, (width, height), self.R, self.T, flags=flags, alpha=0)
    return R1.astype(np.float32), R2.astype(np.float32), P1.astype(np.float32), P2.astype(np.float32), Q.astype(np.float32)

  def _build_matcher(self):
    if MATCHER_TYPE == "bm":
      matcher = cv2.StereoBM_create(numDisparities=self.num_disparities, blockSize=self.matcher_block_size)
      matcher.setPreFilterCap(31)
      matcher.setTextureThreshold(10)
      matcher.setUniquenessRatio(5)
      matcher.setSpeckleWindowSize(50)
      matcher.setSpeckleRange(32)
      matcher.setDisp12MaxDiff(1)
      return matcher

    P1 = 8 * 1 * self.matcher_block_size**2
    P2 = 32 * 1 * self.matcher_block_size**2
    matcher = cv2.StereoSGBM_create(
      minDisparity=0,
      numDisparities=self.num_disparities,
      blockSize=self.matcher_block_size,
      P1=P1,
      P2=P2,
      preFilterCap=31,
      uniquenessRatio=10,
      speckleWindowSize=100,
      speckleRange=32,
      disp12MaxDiff=1,
      mode=cv2.STEREO_SGBM_MODE_SGBM_3WAY,
    )
    return matcher

  def _nv12_to_gray(self, nv12: bytes) -> np.ndarray:
    y_plane = np.frombuffer(nv12, dtype=np.uint8, count=self.left_cam.W * self.left_cam.H)
    return y_plane.reshape((self.left_cam.H, self.left_cam.W))

  def _nv12_to_bgr(self, nv12: bytes) -> np.ndarray:
    yuv = np.frombuffer(nv12, dtype=np.uint8).reshape((self.left_cam.H * 3 // 2, self.left_cam.W))
    return cv2.cvtColor(yuv, cv2.COLOR_YUV2BGR_NV12)

  def _compute_disparity(self, left_gray: np.ndarray, right_gray: np.ndarray) -> np.ndarray:
    if self.downscale > 1:
      new_size = (self.ds_width, self.ds_height)
      left_proc = cv2.resize(left_gray, new_size, interpolation=cv2.INTER_AREA)
      right_proc = cv2.resize(right_gray, new_size, interpolation=cv2.INTER_AREA)
    else:
      left_proc = left_gray
      right_proc = right_gray

    disparity = self.stereo_matcher.compute(left_proc, right_proc).astype(np.float32) / 16.0
    disparity[disparity <= 0.1] = np.nan

    if self.downscale > 1:
      valid_mask = ~np.isnan(disparity)
      disparity_resized = cv2.resize(disparity, (self.left_cam.W, self.left_cam.H), interpolation=cv2.INTER_LINEAR)
      mask_resized = cv2.resize(valid_mask.astype(np.uint8), (self.left_cam.W, self.left_cam.H), interpolation=cv2.INTER_NEAREST) > 0
      disparity = disparity_resized * self.downscale
      disparity[~mask_resized] = np.nan

    return disparity

  def _disparity_to_depth(self, disparity: np.ndarray) -> Tuple[np.ndarray, dict]:
    disparity_valid = np.isfinite(disparity) & (disparity > 0.0)
    disparity_for_reproj = disparity.copy()
    disparity_for_reproj[~disparity_valid] = 0.0

    xyz = cv2.reprojectImageTo3D(disparity_for_reproj, self.Q)
    xyz[~disparity_valid] = np.nan

    depth = xyz[:, :, 2]
    if np.isfinite(depth).any():
      depth_min = float(np.nanmin(depth))
      depth_max = float(np.nanmax(depth))
      depth_mean = float(np.nanmean(depth))
    else:
      depth_min = depth_max = depth_mean = float('nan')

    depth = np.clip(depth, 0.0, MAX_DEPTH_METERS)
    xyz[:, :, 2] = depth
    stats = {"min_depth": depth_min, "max_depth": depth_max, "mean_depth": depth_mean}
    return xyz, stats

  def _depth_to_nv12(self, depth_m: np.ndarray) -> bytes:
    depth_norm = np.clip(depth_m / MAX_DEPTH_METERS, 0.0, 1.0)
    depth_luma = np.uint8((1.0 - depth_norm) * 255.0)
    uv_plane = np.full((self.left_cam.H // 2, self.left_cam.W), 128, dtype=np.uint8)
    return np.concatenate([depth_luma.flatten(), uv_plane.flatten()]).tobytes()

  def publish_depth(self, depth_nv12: bytes, timestamp_ns: int) -> None:
    self.vipc.send(VisionStreamType.VISION_STREAM_STEREO_DEPTH, depth_nv12, self.depth_frame, timestamp_ns, timestamp_ns)
    self.depth_frame += 1

    # Save persistent frame IDs periodically
    if self.depth_frame % 100 == 0:  # Every 100 depth frames
      self._save_persistent_frame_ids()

  def publish_xyz(self, xyz_map: np.ndarray, timestamp_ns: int) -> None:
    """Publish XYZ point cloud for voxeld consumption.

    Args:
      xyz_map: (H, W, 3) float32 array with X, Y, Z coordinates in meters
      timestamp_ns: Timestamp in nanoseconds
    """
    # Convert to bytes (already float32, just flatten)
    xyz_bytes = xyz_map.astype(np.float32).tobytes()
    self.vipc.send(VisionStreamType.VISION_STREAM_STEREO_XYZ, xyz_bytes, self.xyz_frame, timestamp_ns, timestamp_ns)
    self.xyz_frame += 1

  def _detections_to_camera_objects(
    self, detections: List[Detection], xyz_map: np.ndarray
  ) -> Tuple[List[log.CameraObject], List[Tuple[Detection, log.CameraObject]]]:
    """
    Convert YOLO detections to 3D camera objects.
    Uses mask-based depth when available (YOLOv8-seg), falls back to bbox-based depth otherwise.
    """
    objects: List[log.CameraObject] = []
    detection_pairs: List[Tuple[Detection, log.CameraObject]] = []

    for det in detections:
      x1, y1, x2, y2 = det.bbox
      x1_i, y1_i = int(max(0, min(self.left_cam.W - 1, math.floor(x1)))), int(max(0, min(self.left_cam.H - 1, math.floor(y1))))
      x2_i, y2_i = int(max(0, min(self.left_cam.W - 1, math.ceil(x2)))), int(max(0, min(self.left_cam.H - 1, math.ceil(y2))))
      if x2_i <= x1_i or y2_i <= y1_i:
        continue

      roi_xyz = xyz_map[y1_i:y2_i, x1_i:x2_i]
      z_vals = roi_xyz[:, :, 2]
      x_vals = roi_xyz[:, :, 0]

      # NEW: Use mask-based depth if segmentation mask is available
      if det.has_mask:
        # Resize mask to match camera resolution if needed
        mask_resized = det.mask
        if det.mask.shape != (self.left_cam.H, self.left_cam.W):
          mask_resized = cv2.resize(det.mask.astype(np.uint8), (self.left_cam.W, self.left_cam.H), interpolation=cv2.INTER_NEAREST).astype(bool)

        # Extract mask region within bbox
        mask_roi = mask_resized[y1_i:y2_i, x1_i:x2_i]

        # Combine mask with depth validity
        valid_mask = np.isfinite(z_vals) & (z_vals > 0.1) & mask_roi

        if not np.any(valid_mask):
          continue

        # Compute median depth from mask pixels (robust to outliers)
        depth = float(np.median(z_vals[valid_mask]))
        lateral = float(-np.median(x_vals[valid_mask]))

        # Uncertainty: std dev of masked depth values
        depth_std = float(np.std(z_vals[valid_mask])) if np.sum(valid_mask) > 1 else 0.5
        lateral_std = float(np.std(x_vals[valid_mask])) if np.sum(valid_mask) > 1 else 0.5

        # Mark as mask-based depth (accurate for overlapping objects)
        depth_source = log.CameraObject.DepthSource.maskMedian

      else:
        # FALLBACK: Use weighted average (bbox-based depth) for non-segmentation models
        valid_mask = np.isfinite(z_vals) & (z_vals > 0.1)
        if not np.any(valid_mask):
          continue

        h_roi, w_roi = z_vals.shape
        yy, xx = np.meshgrid(np.linspace(0, 1, h_roi), np.linspace(0, 1, w_roi), indexing='ij')
        cx = 0.5
        cy = 0.5
        sigma = 0.25
        weights = np.exp(-(((xx - cx) ** 2 + (yy - cy) ** 2) / (2 * sigma**2)))
        weights[~valid_mask] = 0.0
        weight_sum = float(np.sum(weights))
        if weight_sum < 1e-3:
          continue

        depth = float(np.sum(weights * z_vals) / weight_sum)
        lateral = float(-np.sum(weights * x_vals) / weight_sum)
        depth_std = float(np.sqrt(np.sum(weights * (z_vals - depth) ** 2) / weight_sum)) if weight_sum > 0 else 0.5
        lateral_std = float(np.sqrt(np.sum(weights * (x_vals + lateral) ** 2) / weight_sum)) if weight_sum > 0 else 0.5

        # Mark as bbox-based depth (legacy, less accurate for overlapping objects)
        depth_source = log.CameraObject.DepthSource.bboxCenter

      if depth <= 0.1 or depth > MAX_DEPTH_METERS:
        continue

      obj = log.CameraObject.new_message()
      obj.trackId = -1  # Will be assigned by tracker
      obj.dRel = depth
      obj.yRel = lateral
      obj.vRel = 0.0
      obj.prob = det.score
      obj.x = [float(x1), float(x2)]
      obj.y = [float(y1), float(y2)]
      obj.v = []
      obj.xStd = depth_std
      obj.yStd = lateral_std
      obj.vStd = 1.0
      obj.depthSource = depth_source  # maskMedian (accurate) or bboxCenter (fallback)

      # Classify obstacle type from YOLO label
      label_lower = det.label.lower()
      obj.obstacleType = YOLO_LABEL_TO_OBSTACLE_TYPE.get(label_lower, log.CameraObject.ObstacleType.unknown)

      objects.append(obj)
      detection_pairs.append((det, obj))

    return objects, detection_pairs

  def _run_yolo_inference(self, yolo_input: np.ndarray) -> List[Detection]:
    """
    Run YOLO inference using both AX650N (YOLOv11m) and RKNN (YOLOv8n) in parallel.

    Strategy:
    - Launch both inferences concurrently using threads
    - Combine results with confidence-based fusion
    - If one fails, continue with the other
    """
    from concurrent.futures import ThreadPoolExecutor, as_completed

    detections_axmodel: List[Detection] = []
    detections_rknn: List[Detection] = []

    def run_inference_client():
      if self._inference_client is not None and self._inference_model_id:
        try:
          result = self._inference_client.infer(self._inference_model_id, yolo_input)
          return self._convert_manager_detections(result.detections)
        except Exception as e:
          logger.warning("Inference client (AX650N YOLOv11m) failed: %s", e)
      return []

    def run_local_detector():
      if self.detector is not None:
        try:
          return self.detector.infer(yolo_input)
        except Exception as e:
          logger.warning("Local RKNN (YOLOv8n) inference failed: %s", e)
      return []

    # Run both inferences in parallel
    with ThreadPoolExecutor(max_workers=2) as executor:
      future_axmodel = executor.submit(run_inference_client)
      future_rknn = executor.submit(run_local_detector)

      for future in as_completed([future_axmodel, future_rknn]):
        try:
          if future == future_axmodel:
            detections_axmodel = future.result()
          elif future == future_rknn:
            detections_rknn = future.result()
        except Exception as e:
          logger.warning("Parallel inference exception: %s", e)

    # Combine detections from both models
    return self._fuse_detections(detections_axmodel, detections_rknn)

  def _fuse_detections(self, detections_axmodel: List[Detection], detections_rknn: List[Detection]) -> List[Detection]:
    """
    Fuse detections from YOLOv11m (AX650N) and YOLOv8n (RKNN).

    Strategy:
    - Use IoU matching to find overlapping detections
    - Prefer AX650N detection (higher accuracy) when overlap > 0.5
    - Add non-overlapping detections from both sources
    - Filter duplicates with NMS
    """
    if not detections_axmodel:
      return detections_rknn
    if not detections_rknn:
      return detections_axmodel

    fused: List[Detection] = []
    used_rknn = set()

    # For each AX650N detection, find best matching RKNN detection
    for det_ax in detections_axmodel:
      best_iou = 0.0
      best_idx = -1

      for idx, det_rk in enumerate(detections_rknn):
        if idx in used_rknn:
          continue
        iou = self._compute_iou(det_ax.bbox, det_rk.bbox)
        if iou > best_iou:
          best_iou = iou
          best_idx = idx

      # If strong overlap, prefer AX650N (higher confidence usually)
      if best_iou > 0.5:
        used_rknn.add(best_idx)
        # Keep AX650N detection (better accuracy)
        fused.append(det_ax)
      else:
        # No overlap, add AX650N detection
        fused.append(det_ax)

    # Add non-overlapping RKNN detections
    for idx, det_rk in enumerate(detections_rknn):
      if idx not in used_rknn:
        fused.append(det_rk)

    # Apply NMS to remove any remaining duplicates
    fused = self._apply_nms(fused, nms_threshold=0.45)

    return fused

  @staticmethod
  def _compute_iou(bbox1: Tuple[float, float, float, float], bbox2: Tuple[float, float, float, float]) -> float:
    """Compute Intersection over Union between two bounding boxes."""
    x1_1, y1_1, x2_1, y2_1 = bbox1
    x1_2, y1_2, x2_2, y2_2 = bbox2

    # Intersection
    xi1 = max(x1_1, x1_2)
    yi1 = max(y1_1, y1_2)
    xi2 = min(x2_1, x2_2)
    yi2 = min(y2_1, y2_2)

    if xi2 <= xi1 or yi2 <= yi1:
      return 0.0

    inter_area = (xi2 - xi1) * (yi2 - yi1)

    # Union
    box1_area = (x2_1 - x1_1) * (y2_1 - y1_1)
    box2_area = (x2_2 - x1_2) * (y2_2 - y1_2)
    union_area = box1_area + box2_area - inter_area

    return inter_area / union_area if union_area > 0 else 0.0

  @staticmethod
  def _apply_nms(detections: List[Detection], nms_threshold: float = 0.45) -> List[Detection]:
    """Apply Non-Maximum Suppression to remove duplicate detections."""
    if not detections:
      return []

    # Sort by confidence descending
    sorted_dets = sorted(detections, key=lambda d: d.score, reverse=True)
    keep: List[Detection] = []

    while sorted_dets:
      current = sorted_dets.pop(0)
      keep.append(current)

      # Remove overlapping detections
      sorted_dets = [det for det in sorted_dets if StereoD._compute_iou(current.bbox, det.bbox) < nms_threshold]

    return keep

  @staticmethod
  def _convert_manager_detections(detections: List[ManagerDetection]) -> List[Detection]:
    converted: List[Detection] = []
    for det in detections:
      x1, y1, x2, y2 = det.bbox
      converted.append(
        Detection(
          cls_id=int(det.class_id),
          score=float(det.confidence),
          bbox=(float(x1), float(y1), float(x2), float(y2)),
          mask=det.mask,
        )
      )
    return converted

  def publish_objects(self, camera_objects: List[log.CameraObject]) -> None:
    msg = messaging.new_message('stereoObjects')
    msg.stereoObjects.objects = camera_objects
    self.pm.send('stereoObjects', msg)

  @staticmethod
  def _box_iou(box_a: Tuple[float, float, float, float], box_b: Tuple[float, float, float, float]) -> float:
    ax1, ay1, ax2, ay2 = box_a
    bx1, by1, bx2, by2 = box_b
    inter_x1 = max(ax1, bx1)
    inter_y1 = max(ay1, by1)
    inter_x2 = min(ax2, bx2)
    inter_y2 = min(ay2, by2)
    if inter_x2 <= inter_x1 or inter_y2 <= inter_y1:
      return 0.0
    inter_area = (inter_x2 - inter_x1) * (inter_y2 - inter_y1)
    area_a = max(0.0, (ax2 - ax1)) * max(0.0, (ay2 - ay1))
    area_b = max(0.0, (bx2 - bx1)) * max(0.0, (by2 - by1))
    denom = area_a + area_b - inter_area
    return inter_area / denom if denom > 1e-6 else 0.0

  # REMOVED: Voxel clustering moved to voxeld daemon
  # See: selfdrive/voxeld/voxeld.py for voxel-based unknown obstacle detection

  def _estimate_ground_plane(self, xyz_map: np.ndarray, road_mask: np.ndarray | None) -> Tuple[float, np.ndarray]:
    """
    Estimate ground plane height from road surface points.

    Returns:
        ground_height: Median y-coordinate of road surface (meters)
        ground_plane_map: H×W array of expected ground height
    """
    if road_mask is None:
      # Fallback: use lower 60% of frame as "road"
      H, W = xyz_map.shape[:2]
      road_mask = np.zeros((H, W), dtype=bool)
      road_mask[int(H * 0.4) :, :] = True

    valid_mask = np.isfinite(xyz_map[:, :, 2]) & road_mask
    y_coords = xyz_map[:, :, 1][valid_mask]  # Y = height (up is positive)

    if len(y_coords) < 100:
      # Not enough data
      return 0.0, np.zeros(xyz_map.shape[:2], dtype=np.float32)

    ground_height = float(np.median(y_coords))
    ground_plane_map = np.full(xyz_map.shape[:2], ground_height, dtype=np.float32)

    return ground_height, ground_plane_map

  def _create_yolo_exclusion_mask(self, detections: List[Detection]) -> np.ndarray:
    """
    Create mask of pixels covered by YOLO detections (all obstacles).

    Thailand road obstacles to exclude from ground:
    - Vehicles: car, truck, bus, van, motorcycle, bicycle, tuk-tuk
    - Animals: dog, cat, cow, buffalo, elephant
    - People: person, pedestrian, cyclist, motorcyclist
    - Objects: traffic cone, barrier, tire, debris, fallen tree
    """
    H, W = self.left_cam.H, self.left_cam.W
    exclusion_mask = np.zeros((H, W), dtype=bool)

    # Obstacle class IDs (model-specific, adjust based on training)
    # When retrained on COCO/custom dataset, update these IDs:
    # COCO IDs: person=0, bicycle=1, car=2, motorcycle=3, bus=5, truck=7, dog=16, cat=15, cow=19, elephant=20
    # For now: TACO model (garbage), so exclude ALL detections as potential obstacles
    OBSTACLE_CLASSES = set(range(61))  # All TACO classes (placeholder until retrain)

    # When model is retrained, use specific classes:
    # OBSTACLE_CLASSES = {
    #   0,   # person
    #   1, 2, 3, 5, 7,  # bicycle, car, motorcycle, bus, truck
    #   15, 16, 19, 20,  # cat, dog, cow, elephant
    #   # Add custom classes: tuk-tuk, traffic cone, barrier, etc.
    # }

    for det in detections:
      # Exclude all obstacles from ground
      if det.cls_id not in OBSTACLE_CLASSES:
        continue

      if det.has_mask:
        # Use pixel-precise mask (best accuracy)
        mask_resized = cv2.resize(det.mask.astype(np.uint8), (W, H), interpolation=cv2.INTER_NEAREST).astype(bool)
        exclusion_mask |= mask_resized
      else:
        # Fallback: use bounding box
        x1, y1, x2, y2 = det.bbox
        x1_i, y1_i = max(0, int(x1)), max(0, int(y1))
        x2_i, y2_i = min(W, int(x2)), min(H, int(y2))
        exclusion_mask[y1_i:y2_i, x1_i:x2_i] = True

    return exclusion_mask

  def _compute_ground(
    self, xyz_map: np.ndarray, seg_mask: np.ndarray | None, yolo_detections: List[Detection], ground_plane_map: np.ndarray
  ) -> Tuple[np.ndarray, dict]:
    """
    Compute ground (drivable surface) from stereo depth + segmentation + height analysis.

    Returns:
        ground_mask: H×W bool array (True = ground)
        metadata: dict with boundaries, distances, etc.
    """
    H, W = xyz_map.shape[:2]

    # Component 1: Semantic road mask (from PP-LiteSeg if available)
    if seg_mask is not None:
      if seg_mask.dtype == bool or seg_mask.dtype == np.bool_:
        road_mask = seg_mask
      elif self.seg_road_labels:
        road_mask = np.isin(seg_mask, list(self.seg_road_labels))
      else:
        # Fallback assumption: class 0 corresponds to drivable road
        road_mask = seg_mask == 0
    else:
      road_mask = np.zeros((H, W), dtype=bool)
      road_mask[int(H * 0.4) :, :] = True

    # Component 2: Valid stereo depth (missing depth = pothole/hole)
    valid_depth = np.isfinite(xyz_map[:, :, 2]) & (xyz_map[:, :, 2] > 0.5) & (xyz_map[:, :, 2] < 50.0)

    # Component 3: Height deviation check
    y_actual = xyz_map[:, :, 1]
    y_expected = ground_plane_map
    height_deviation = np.where(valid_depth, np.abs(y_actual - y_expected), 999.0)  # Large value for invalid

    # Allow up to 15cm deviation (bumps)
    ground_by_height = height_deviation < 0.15

    # Component 4: YOLO vehicle exclusion
    yolo_mask = self._create_yolo_exclusion_mask(yolo_detections)

    # Fusion: 4-way AND
    ground_mask = road_mask & valid_depth & ground_by_height & ~yolo_mask

    # Morphological cleanup
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))
    ground_mask = cv2.morphologyEx(ground_mask.astype(np.uint8), cv2.MORPH_CLOSE, kernel).astype(bool)

    # Extract metadata
    metadata = self._extract_ground_metadata(ground_mask, xyz_map)

    return ground_mask, metadata

  def _extract_ground_metadata(self, ground_mask: np.ndarray, xyz_map: np.ndarray) -> dict:
    """Extract boundaries, distances, and statistics from ground mask."""
    ground_points = xyz_map[ground_mask]

    if len(ground_points) == 0:
      return {'min_distance': 0.0, 'max_distance': 0.0, 'left_boundary': [0.0] * 7, 'right_boundary': [0.0] * 7, 'ground_width': 0.0}

    min_distance = float(np.min(ground_points[:, 2]))
    max_distance = float(np.max(ground_points[:, 2]))

    # Extract lateral boundaries at fixed distances
    distances = [0, 5, 10, 15, 20, 25, 30]
    left_boundary = []
    right_boundary = []

    for d in distances:
      dist_mask = (ground_points[:, 2] >= d - 1) & (ground_points[:, 2] <= d + 1)
      if np.sum(dist_mask) > 10:
        lateral_positions = ground_points[dist_mask, 0]
        left_boundary.append(float(np.max(lateral_positions)))
        right_boundary.append(float(np.min(lateral_positions)))
      else:
        left_boundary.append(0.0)
        right_boundary.append(0.0)

    widths = [l - r for l, r in zip(left_boundary, right_boundary) if l != 0 and r != 0]
    ground_width = float(np.mean(widths)) if widths else 0.0

    return {
      'min_distance': min_distance,
      'max_distance': max_distance,
      'left_boundary': left_boundary,
      'right_boundary': right_boundary,
      'ground_width': ground_width,
    }

  def run(self) -> None:
    logger.info("StereoD main loop starting...")
    try:
      while True:
        # Update calibration from liveCalibration
        self.sm.update(0)  # Non-blocking
        if self.sm.updated['liveCalibration']:
          self.depth_corrector.update_from_live_calibration(self.sm['liveCalibration'])

        # Check for memory pressure periodically
        if self._check_memory_pressure():
          self._handle_memory_pressure()

        left_nv12 = self._get_frame('left')
        right_nv12 = self._get_frame('right')

        if left_nv12 is None or right_nv12 is None:
          time.sleep(0.1)
          continue

        ts_left = int(time.time() * 1e9)
        self.vipc.send(VisionStreamType.VISION_STREAM_STEREO_LEFT, left_nv12, self.left_frame, ts_left, ts_left)
        self.left_frame += 1

        ts_right = int(time.time() * 1e9)
        self.vipc.send(VisionStreamType.VISION_STREAM_STEREO_RIGHT, right_nv12, self.right_frame, ts_right, ts_right)
        self.right_frame += 1

        left_gray = self._nv12_to_gray(left_nv12)
        right_gray = self._nv12_to_gray(right_nv12)
        left_gray_rect = cv2.remap(left_gray, self.left_map1, self.left_map2, cv2.INTER_LINEAR)
        right_gray_rect = cv2.remap(right_gray, self.right_map1, self.right_map2, cv2.INTER_LINEAR)
        disparity = self._compute_disparity(left_gray_rect, right_gray_rect)
        xyz_map_raw, stats = self._disparity_to_depth(disparity)

        # Apply stereo calibration (pitch correction + vision calibration)
        # Extract raw depth for calibration
        depth_raw = xyz_map_raw[:, :, 1]  # Y is forward distance in device frame
        xyz_map = self.calibrated_depth.depth_to_point_cloud(depth_raw, apply_calibration=True)

        depth_nv12 = self._depth_to_nv12(xyz_map[:, :, 1])  # Y is forward distance
        ts_depth = int(time.time() * 1e9)
        self.publish_depth(depth_nv12, ts_depth)
        self.publish_xyz(xyz_map, ts_depth)  # Publish calibrated XYZ for voxeld

        left_bgr: np.ndarray | None = None
        left_bgr_rect: np.ndarray | None = None
        if self.seg_model is not None or self.detector is not None:
          left_bgr = self._nv12_to_bgr(left_nv12)
          left_bgr_rect = cv2.remap(left_bgr, self.left_map1, self.left_map2, cv2.INTER_LINEAR)

        seg_mask: np.ndarray | None = None
        if self.seg_model is not None and left_bgr_rect is not None:
          try:
            if self._seg_frame_counter % self.seg_interval == 0:
              seg_result = self.seg_model.infer(left_bgr_rect)
              self._last_seg_mask = seg_result
            seg_mask = self._last_seg_mask
          except Exception as e:
            logger.warning("PP-LiteSeg inference failed, disabling segmentation: %s", e)
            self.seg_model = None
            self._last_seg_mask = None
            seg_mask = None
          finally:
            self._seg_frame_counter = (self._seg_frame_counter + 1) % 1_000_000

        yolo_detections: List[Detection] = []
        camera_objects: List[log.CameraObject] = []
        detection_pairs: List[Tuple[Detection, log.CameraObject]] = []
        if left_bgr_rect is not None and (self.detector is not None or self._inference_client is not None):
          try:
            # Use RGA hardware preprocessing for YOLO when available
            self._ensure_rga_handle()
            if self._rga_backend is not None and self._rga_handle is not None:
              yolo_input = self._rga_backend.process(
                self._rga_handle,
                self._rga_resize_task,
                frame=left_bgr_rect,
                target_size=(STEREO_YOLO_INPUT[0], STEREO_YOLO_INPUT[1]),
              )
            else:
              yolo_input = cv2.resize(left_bgr_rect, (STEREO_YOLO_INPUT[0], STEREO_YOLO_INPUT[1]))

            # Validate RGA output before feeding to detector
            if yolo_input is None or (isinstance(yolo_input, np.ndarray) and yolo_input.size == 0):
              logger.warning("RGA preprocessing failed, skipping YOLO inference")
              camera_objects = []
            else:
              yolo_detections = self._run_yolo_inference(yolo_input)
              camera_objects, detection_pairs = self._detections_to_camera_objects(yolo_detections, xyz_map)
          except Exception as e:
            logger.warning("Stereo YOLO inference failed: %s", e)
            camera_objects = []

        # REMOVED: Voxel clustering now handled by voxeld daemon
        # stereoObjects now only contains YOLO detections

        # Compute ground (drivable surface) with PP-LiteSeg segmentation
        ground_height, ground_plane_map = self._estimate_ground_plane(xyz_map, seg_mask)
        ground_mask, metadata = self._compute_ground(xyz_map, seg_mask, yolo_detections if self.detector else [], ground_plane_map)

        # Publish ground
        ground_msg = messaging.new_message('stereoGround')
        ground_msg.stereoGround.timestamp = ts_left
        ground_msg.stereoGround.leftBoundary = metadata['left_boundary']
        ground_msg.stereoGround.rightBoundary = metadata['right_boundary']
        ground_msg.stereoGround.minGroundDistance = metadata['min_distance']
        ground_msg.stereoGround.maxGroundDistance = metadata['max_distance']
        ground_msg.stereoGround.groundWidth = metadata['ground_width']
        ground_msg.stereoGround.hasStereoDepth = True
        ground_msg.stereoGround.hasSegmentation = seg_mask is not None
        ground_msg.stereoGround.hasGroundPlane = ground_height != 0.0
        # Note: confidenceMap omitted for now (adds overhead, implement when needed)
        ground_msg.stereoGround.confidenceMap = b''  # Empty for now
        ground_msg.stereoGround.confidenceMapShape = [0, 0]

        # NEW: Publish segmentation mask (Phase 1 Road Segmentation Integration)
        if seg_mask is not None:
          ground_msg.stereoGround.segmentationMask = seg_mask.tobytes()
          ground_msg.stereoGround.segmentationMaskShape = [seg_mask.shape[0], seg_mask.shape[1]]
        else:
          ground_msg.stereoGround.segmentationMask = b''
          ground_msg.stereoGround.segmentationMaskShape = [0, 0]

        self.pm.send('stereoGround', ground_msg)

        self.publish_objects(camera_objects)

        if self.log_counter % 60 == 0:
          logger.info(
            "Stereo depth stats: min=%.2fm max=%.2fm mean=%.2fm YOLO_detections=%d",
            stats['min_depth'],
            stats['max_depth'],
            stats['mean_depth'],
            len(camera_objects),
          )
          if metadata['ground_width'] > 0:
            logger.info(
              "Ground: width=%.1fm min=%.1fm max=%.1fm",
              metadata['ground_width'],
              metadata['min_distance'],
              metadata['max_distance'],
            )

          # Log calibration status
          if self.vision_calibrator.params.is_calibrated:
            logger.info("Stereo calibration: %s", self.vision_calibrator.get_calibration_status())

        self.log_counter += 1

        # Save calibration periodically (like calibrationd does)
        current_time = time.monotonic()
        if self.vision_calibrator.params.is_calibrated and (current_time - self._last_calib_save_time > self._calib_save_interval):
          self.vision_calibrator.save_to_params(self.params)
          self._last_calib_save_time = current_time

        self.ratekeeper.keep_time()
    except KeyboardInterrupt:
      pass
    finally:
      self.cleanup()


def main() -> None:
  # ASIL-B perception - stereo depth computation needs big cores
  from openpilot.common.realtime import config_realtime_process, BIG_CORES, Priority

  config_realtime_process(BIG_CORES[2:], Priority.CTRL_HIGH)  # Cores 6-7

  StereoD().run()


if __name__ == "__main__":
  main()
