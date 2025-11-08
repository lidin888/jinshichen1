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
from openpilot.common.hwaccel import RGABackend, AccelerationTask, SessionHandle
from openpilot.common.inference import get_inference_client, InferenceClient
from openpilot.common.inference.types import Detection as ManagerDetection
from openpilot.system.hardware import HARDWARE
from selfdrive.camerad.camera import RK3588Camera
from selfdrive.modeld.vision.yolo_rknn import YoloRKNNDetector, Detection
try:
  from selfdrive.modeld.vision.pp_liteseg_rknn import PPLiteSegRKNN
except ImportError:
  PPLiteSegRKNN = None  # Optional dependency; segmentation disabled if unavailable

from .voxel import voxel_obstacles
from .traffic_light_classifier import TrafficLightClassifier, TrafficLightClassifierConfig

EOP_STEREO_ENABLED = "EOPStereoEnabled"
EOP_STEREO_AVAILABLE = "EOPStereoAvailable"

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
_DEFAULT_SEG_MODEL = Path(__file__).resolve().parent / "models" / "pp_liteseg_rk3588.rknn"
STEREO_SEG_MODEL = os.getenv("STEREO_SEG_MODEL", str(_DEFAULT_SEG_MODEL) if _DEFAULT_SEG_MODEL.exists() else "")
STEREO_SEG_INPUT = tuple(int(v) for v in os.getenv("STEREO_SEG_INPUT", "512x512").lower().replace(" ", "").split("x"))
STEREO_SEG_INTERVAL = max(1, int(os.getenv("STEREO_SEG_INTERVAL", "2")))
STEREO_SEG_INCLUDE_SIDEWALK = os.getenv("STEREO_SEG_INCLUDE_SIDEWALK", "0").lower() in ("1", "true", "yes", "on")

def _parse_size_tuple(raw: str, default: Tuple[int, int]) -> Tuple[int, int]:
  try:
    cleaned = raw.lower().replace(" ", "")
    parts = cleaned.split("x")
    if len(parts) != 2:
      raise ValueError
    w, h = int(parts[0]), int(parts[1])
    return max(8, w), max(8, h)
  except Exception:
    return default


_TL_DEFAULT_INPUT = (96, 96)
STEREO_TL_INPUT = _parse_size_tuple(os.getenv("STEREO_TL_INPUT", "96x96"), _TL_DEFAULT_INPUT)
STEREO_TL_MARGIN = max(0, int(os.getenv("STEREO_TL_MARGIN", "8")))
STEREO_TL_MIN_RATIO = float(os.getenv("STEREO_TL_MIN_RATIO", "0.008"))
STEREO_TL_MIN_PIXELS = max(1, int(os.getenv("STEREO_TL_MIN_PIXELS", "9")))
STEREO_TL_CONF_NORM = float(os.getenv("STEREO_TL_CONF_NORM", "20.0"))
STEREO_TL_CLASSIFIER_MODE = os.getenv("STEREO_TL_CLASSIFIER", "autoware").strip().lower()
STEREO_TL_ENABLED = STEREO_TL_CLASSIFIER_MODE not in ("", "0", "off", "disable", "disabled", "none")

STEREO_USE_INFERENCE_CLIENT = os.getenv("STEREO_USE_INFERENCE_CLIENT", "1").strip().lower() not in ("0", "false", "off", "no")
STEREO_INFERENCE_MODEL_ID = os.getenv("STEREO_INFERENCE_MODEL_ID", "stereo_yolo").strip()


def _parse_voxel_env() -> Tuple[float, float, float]:
  raw = os.getenv("STEREO_UNKNOWN_VOXEL", "0.4,0.4,0.4").replace("x", ",")
  parts = [p.strip() for p in raw.split(",") if p.strip()]
  if len(parts) != 3:
    return 0.4, 0.4, 0.4
  return float(parts[0]), float(parts[1]), float(parts[2])


UNKNOWN_VOXEL = _parse_voxel_env()
UNKNOWN_MAX_DISTANCE = float(os.getenv("STEREO_UNKNOWN_MAX_DISTANCE", "30.0"))
UNKNOWN_MIN_POINTS = int(os.getenv("STEREO_UNKNOWN_MIN_POINTS", "80"))
UNKNOWN_GROUND_Y_MAX = float(os.getenv("STEREO_UNKNOWN_GROUND_Y", "2.0"))  # Detect up to 2m above ground (includes overhead obstacles)
UNKNOWN_SKY_Y_MIN = float(os.getenv("STEREO_UNKNOWN_SKY_Y", "-0.2"))  # Start from slightly below ground (catches potholes)
UNKNOWN_LATERAL_LIMIT = float(os.getenv("STEREO_UNKNOWN_LATERAL_LIMIT", "12.0"))
UNKNOWN_IOU_SUPPRESS = float(os.getenv("STEREO_UNKNOWN_IOU", "0.2"))
UNKNOWN_PROB = float(os.getenv("STEREO_UNKNOWN_PROB", "0.45"))
CAMERA_RESTART_COOLDOWN_SEC = float(os.getenv("STEREO_RESTART_COOLDOWN_SEC", "1.0"))

logger = logging.getLogger(__name__)

TRAFFIC_LIGHT_LABEL = "traffic light"
TRAFFIC_LIGHT_STATE_MAP = {
  "unknown": log.CameraObject.TrafficLightState.unknown,
  "red": log.CameraObject.TrafficLightState.red,
  "yellow": log.CameraObject.TrafficLightState.yellow,
  "green": log.CameraObject.TrafficLightState.green,
}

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
      return self.params.get_bool(EOP_STEREO_ENABLED)
    except Exception:
      return True

  def _set_available(self, available: bool) -> None:
    try:
      self.params.put_bool(EOP_STEREO_AVAILABLE, available)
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
      logger.info("StereoD: disabled via EOPStereoEnabled parameter")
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
    self.vipc = VisionIpcServer("stereod")
    self.vipc.create_buffers(VisionStreamType.VISION_STREAM_STEREO_LEFT, 20, self.left_cam.W, self.left_cam.H)
    self.vipc.create_buffers(VisionStreamType.VISION_STREAM_STEREO_RIGHT, 20, self.right_cam.W, self.right_cam.H)
    self.vipc.create_buffers(VisionStreamType.VISION_STREAM_STEREO_DEPTH, 20, self.left_cam.W, self.left_cam.H)
    self.vipc.start_listener()

    self.left_frame = 0
    self.right_frame = 0
    self.depth_frame = 0
    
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

    logger.info("Stereo matcher: %s numDisp=%d block=%d downscale=%dx",
                MATCHER_TYPE.upper(), self.num_disparities, self.matcher_block_size, self.downscale)
    logger.info("Stereo geometry (%s): baseline=%.3f m fx=%.1f cx=%.1f cy=%.1f",
                self.calibration_source, self.baseline_m, self.M1[0, 0], self.M1[0, 2], self.M1[1, 2])
    if self.detector is not None:
      model_name = Path(STEREO_YOLO_MODEL).name if STEREO_YOLO_MODEL else "unknown"
      logger.info("Stereo YOLO: %s format=%s input=%dx%d conf=%.2f nms=%.2f",
                  model_name, STEREO_YOLO_FORMAT, STEREO_YOLO_INPUT[0], STEREO_YOLO_INPUT[1], STEREO_YOLO_CONF, STEREO_YOLO_NMS)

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
          logger.info("PP-LiteSeg enabled (%s), interval=%d, sidewalk=%s",
                      seg_path.name, self.seg_interval, "on" if STEREO_SEG_INCLUDE_SIDEWALK else "off")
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
    self._rga_roi_task = AccelerationTask(name="stereo_rga_roi", priority=5)
    self._traffic_light_classifier: TrafficLightClassifier | None = None
    self._traffic_light_input_size = (int(STEREO_TL_INPUT[0]), int(STEREO_TL_INPUT[1]))
    self._traffic_light_margin = int(STEREO_TL_MARGIN)
    if STEREO_TL_ENABLED:
      cfg = TrafficLightClassifierConfig()
      cfg.min_activation_ratio = max(0.001, STEREO_TL_MIN_RATIO)
      cfg.min_pixels = max(1, STEREO_TL_MIN_PIXELS)
      cfg.confidence_norm = max(1.0, STEREO_TL_CONF_NORM)
      self._traffic_light_classifier = TrafficLightClassifier(cfg)
      logger.info("Stereo traffic light classifier enabled (%s): input=%dx%d margin=%d min_ratio=%.4f",
                  STEREO_TL_CLASSIFIER_MODE or "autoware",
                  self._traffic_light_input_size[0], self._traffic_light_input_size[1],
                  self._traffic_light_margin, cfg.min_activation_ratio)
      if self.detector is None:
        logger.info("Traffic light classifier ready; waiting for stereo YOLO detector to become available")
    else:
      logger.info("Stereo traffic light classifier disabled (mode=%s)", STEREO_TL_CLASSIFIER_MODE or "off")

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
      logger.info("Loaded persistent frame IDs: left=%d right=%d depth=%d",
                  self.left_frame, self.right_frame, self.depth_frame)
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
    self.left_map1, self.left_map2 = cv2.initUndistortRectifyMap(
      self.M1, self.dist1, self.R1, self.P1, (self.left_cam.W, self.left_cam.H), cv2.CV_32FC1)
    self.right_map1, self.right_map2 = cv2.initUndistortRectifyMap(
      self.M2, self.dist2, self.R2, self.P2, (self.right_cam.W, self.right_cam.H), cv2.CV_32FC1)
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

    M1 = np.array([[fx, 0.0, cx],
                   [0.0, fy, cy],
                   [0.0, 0.0, 1.0]], dtype=np.float32)
    M2 = M1.copy()
    dist = np.zeros((5,), dtype=np.float32)
    R = np.eye(3, dtype=np.float32)
    T = np.array([-baseline, 0.0, 0.0], dtype=np.float32).reshape(3, 1)
    return M1, dist, M2, dist.copy(), R, T

  def _setup_rectification(self, width: int, height: int) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    flags = cv2.CALIB_ZERO_DISPARITY
    R1, R2, P1, P2, Q, _, _ = cv2.stereoRectify(
      self.M1, self.dist1, self.M2, self.dist2,
      (width, height),
      self.R, self.T,
      flags=flags, alpha=0)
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

    P1 = 8 * 1 * self.matcher_block_size ** 2
    P2 = 32 * 1 * self.matcher_block_size ** 2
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

  def _detections_to_camera_objects(self, detections: List[Detection], xyz_map: np.ndarray) -> Tuple[List[log.CameraObject], List[Tuple[Detection, log.CameraObject]]]:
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
        weights = np.exp(-(((xx - cx) ** 2 + (yy - cy) ** 2) / (2 * sigma ** 2)))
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
    if self._inference_client is not None and self._inference_model_id:
      try:
        result = self._inference_client.infer(self._inference_model_id, yolo_input)
        return self._convert_manager_detections(result.detections)
      except Exception as e:
        logger.warning("Inference client failed (%s), falling back to local RKNN", e)
    if self.detector is not None:
      try:
        return self.detector.infer(yolo_input)
      except Exception as e:
        logger.warning("Local RKNN inference failed: %s", e)
        return []
    return []

  @staticmethod
  def _convert_manager_detections(detections: List[ManagerDetection]) -> List[Detection]:
    converted: List[Detection] = []
    for det in detections:
      x1, y1, x2, y2 = det.bbox
      converted.append(Detection(
        cls_id=int(det.class_id),
        score=float(det.confidence),
        bbox=(float(x1), float(y1), float(x2), float(y2)),
        mask=det.mask,
      ))
    return converted

  def _expand_bbox_with_margin(self, bbox: Tuple[float, float, float, float], frame_shape: Tuple[int, int, int]) -> Tuple[int, int, int, int]:
    height, width = frame_shape[0], frame_shape[1]
    margin = self._traffic_light_margin
    x1 = int(math.floor(bbox[0])) - margin
    y1 = int(math.floor(bbox[1])) - margin
    x2 = int(math.ceil(bbox[2])) + margin
    y2 = int(math.ceil(bbox[3])) + margin
    x1 = max(0, min(width - 1, x1))
    y1 = max(0, min(height - 1, y1))
    x2 = max(x1 + 1, min(width, x2))
    y2 = max(y1 + 1, min(height, y2))
    return x1, y1, x2, y2

  def _extract_light_roi(self, frame_bgr: np.ndarray, bbox: Tuple[int, int, int, int]) -> np.ndarray | None:
    x1, y1, x2, y2 = bbox
    if x2 - x1 <= 1 or y2 - y1 <= 1:
      return None
    try:
      self._ensure_rga_handle()
      if self._rga_backend is not None and self._rga_handle is not None:
        return self._rga_backend.process(
          self._rga_handle,
          self._rga_roi_task,
          frame=frame_bgr,
          target_size=self._traffic_light_input_size,
          bbox=bbox,
        )
    except Exception as e:
      logger.debug("RGA traffic-light ROI resize failed, using CPU: %s", e)
    crop = frame_bgr[y1:y2, x1:x2]
    if crop.size == 0:
      return None
    return cv2.resize(crop, self._traffic_light_input_size, interpolation=cv2.INTER_LINEAR)

  def _classify_traffic_lights(
      self,
      detection_pairs: List[Tuple[Detection, log.CameraObject]],
      frame_bgr: np.ndarray | None) -> None:
    if not detection_pairs or frame_bgr is None:
      return
    if self._traffic_light_classifier is None:
      return

    for det, obj in detection_pairs:
      if det.label != TRAFFIC_LIGHT_LABEL:
        continue

      bbox = self._expand_bbox_with_margin(det.bbox, frame_bgr.shape)
      roi = self._extract_light_roi(frame_bgr, bbox)
      if roi is None:
        continue

      state_str, confidence, _ = self._traffic_light_classifier.classify(roi)
      enum_state = TRAFFIC_LIGHT_STATE_MAP.get(state_str, log.CameraObject.TrafficLightState.unknown)
      obj.trafficLightState = enum_state
      obj.trafficLightConfidence = float(confidence)
      if enum_state != log.CameraObject.TrafficLightState.unknown:
        obj.obstacleType = log.CameraObject.ObstacleType.trafficLight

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

  def _unknown_obstacles_from_depth(self, xyz_map: np.ndarray, existing_boxes: List[Tuple[float, float, float, float]]) -> List[log.CameraObject]:
    clusters = voxel_obstacles(
      xyz_map,
      voxel_size=UNKNOWN_VOXEL,
      max_distance=UNKNOWN_MAX_DISTANCE,
      min_points=UNKNOWN_MIN_POINTS,
      ground_y_max=UNKNOWN_GROUND_Y_MAX,
      sky_y_min=UNKNOWN_SKY_Y_MIN,
      lateral_limit=UNKNOWN_LATERAL_LIMIT,
    )

    objects: List[log.CameraObject] = []
    for cluster in clusters:
      depth = float(cluster.centroid[2])
      lateral = float(-cluster.centroid[0])
      if not np.isfinite(depth) or depth <= 0.5 or depth > MAX_DEPTH_METERS:
        continue

      box = cluster.pixel_bounds
      if any(self._box_iou((float(box[0]), float(box[1]), float(box[2]), float(box[3])), existing) > UNKNOWN_IOU_SUPPRESS for existing in existing_boxes):
        continue

      obj = log.CameraObject.new_message()
      obj.trackId = -1
      obj.dRel = depth
      obj.yRel = lateral
      obj.vRel = 0.0
      obj.prob = UNKNOWN_PROB
      x_min = max(0.0, min(float(self.left_cam.W - 1), float(box[0])))
      y_min = max(0.0, min(float(self.left_cam.H - 1), float(box[1])))
      x_max = max(x_min + 1.0, min(float(self.left_cam.W), float(box[2])))
      y_max = max(y_min + 1.0, min(float(self.left_cam.H), float(box[3])))
      obj.x = [x_min, x_max]
      obj.y = [y_min, y_max]
      obj.v = []
      obj.xStd = max(cluster.extent[2] * 0.3, 0.5)
      obj.yStd = max(np.hypot(cluster.extent[0], cluster.extent[1]) * 0.3, 0.5)
      obj.vStd = 1.0
      obj.depthSource = log.CameraObject.DepthSource.bboxCenter  # Voxel-based (no mask available)

      # Classify by geometry (height, width, position)
      height = cluster.extent[1]  # Y extent (vertical)
      width = cluster.extent[0]   # X extent (lateral)
      length = cluster.extent[2]  # Z extent (longitudinal)
      y_pos = cluster.centroid[1]  # Y position (height above ground)

      # Classification by position and geometry
      # NOTE: Ground-based obstacles (bump, speedBump, debris) are STATIC and belong to groundd
      # Overhead obstacles (tollGate) are DYNAMIC (might move, block path) and belong to gridd
      if y_pos > 1.5 and width > 2.0:
        # High overhead obstacle: toll gate, low bridge, overhead sign
        # → gridd processes (dynamic path blocker)
        obj.obstacleType = log.CameraObject.ObstacleType.tollGate
        obj.prob = 0.7  # High confidence for overhead obstacles
      elif width > 2.0 and 0.3 < length < 1.5 and 0.05 < height < 0.25 and y_pos < 0.3:
        # Speed bump: wide (spans lane), short longitudinally, low height, on ground
        # → groundd processes (static ground hazard)
        obj.obstacleType = log.CameraObject.ObstacleType.speedBump
        obj.prob = 0.75  # High confidence for clear geometry match
      elif height > 0.4 and y_pos > 0.1:
        # Obstacle on road surface: debris, tire, large pothole
        # → groundd processes (static ground hazard)
        obj.obstacleType = log.CameraObject.ObstacleType.debris
        obj.prob = 0.6
      elif height < 0.2 and y_pos > 0.05:
        # Small bump (narrower or irregular shape compared to speed bump)
        # → groundd processes (static ground hazard)
        obj.obstacleType = log.CameraObject.ObstacleType.bump
        obj.prob = 0.5
      else:
        # Unknown obstacle (default) - could be anything
        # → gridd processes (assume dynamic for safety)
        obj.obstacleType = log.CameraObject.ObstacleType.unknown
        obj.prob = UNKNOWN_PROB

      objects.append(obj)

    return objects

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
      road_mask[int(H * 0.4):, :] = True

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
        mask_resized = cv2.resize(det.mask.astype(np.uint8),
                                  (W, H), interpolation=cv2.INTER_NEAREST).astype(bool)
        exclusion_mask |= mask_resized
      else:
        # Fallback: use bounding box
        x1, y1, x2, y2 = det.bbox
        x1_i, y1_i = max(0, int(x1)), max(0, int(y1))
        x2_i, y2_i = min(W, int(x2)), min(H, int(y2))
        exclusion_mask[y1_i:y2_i, x1_i:x2_i] = True

    return exclusion_mask

  def _compute_ground(self, xyz_map: np.ndarray, seg_mask: np.ndarray | None,
                      yolo_detections: List[Detection], ground_plane_map: np.ndarray) -> Tuple[np.ndarray, dict]:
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
        road_mask = (seg_mask == 0)
    else:
      road_mask = np.zeros((H, W), dtype=bool)
      road_mask[int(H * 0.4):, :] = True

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
    ground_mask = cv2.morphologyEx(ground_mask.astype(np.uint8),
                                    cv2.MORPH_CLOSE, kernel).astype(bool)

    # Extract metadata
    metadata = self._extract_ground_metadata(ground_mask, xyz_map)

    return ground_mask, metadata

  def _extract_ground_metadata(self, ground_mask: np.ndarray, xyz_map: np.ndarray) -> dict:
    """Extract boundaries, distances, and statistics from ground mask."""
    ground_points = xyz_map[ground_mask]

    if len(ground_points) == 0:
      return {
        'min_distance': 0.0,
        'max_distance': 0.0,
        'left_boundary': [0.0] * 7,
        'right_boundary': [0.0] * 7,
        'ground_width': 0.0
      }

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
      'ground_width': ground_width
    }

  def run(self) -> None:
    logger.info("StereoD main loop starting...")
    try:
      while True:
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
        xyz_map, stats = self._disparity_to_depth(disparity)
        depth_nv12 = self._depth_to_nv12(xyz_map[:, :, 2])
        ts_depth = int(time.time() * 1e9)
        self.publish_depth(depth_nv12, ts_depth)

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
              self._classify_traffic_lights(detection_pairs, left_bgr_rect)
          except Exception as e:
            logger.warning("Stereo YOLO inference failed: %s", e)
            camera_objects = []

        existing_boxes = [(obj.x[0], obj.y[0], obj.x[1], obj.y[1]) for obj in camera_objects]
        unknown_objects = self._unknown_obstacles_from_depth(xyz_map, existing_boxes)
        unknown_count = len(unknown_objects)
        camera_objects.extend(unknown_objects)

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
        ground_msg.stereoGround.hasGroundPlane = (ground_height != 0.0)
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
          yolo_count = len(camera_objects) - unknown_count
          logger.info(
            "Stereo depth stats: min=%.2fm max=%.2fm mean=%.2fm detections=%d (YOLO %d / unknown %d)",
            stats['min_depth'], stats['max_depth'], stats['mean_depth'], len(camera_objects), yolo_count, unknown_count,
          )
          if metadata['ground_width'] > 0:
            logger.info(
              "Ground: width=%.1fm min=%.1fm max=%.1fm",
              metadata['ground_width'], metadata['min_distance'], metadata['max_distance'],
            )
        self.log_counter += 1

        self.ratekeeper.keep_time()
    except KeyboardInterrupt:
      pass
    finally:
      self.cleanup()


def main() -> None:
  StereoD().run()


if __name__ == "__main__":
  main()
