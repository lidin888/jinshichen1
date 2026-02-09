#!/usr/bin/env python3
"""Side camera daemon for adjacent lane and intersection monitoring.

Monitors BOTH left and right side cameras in a single process.
Similar to stereod handling stereo pairs.

Features:
  * YOLO object detection for vehicles/pedestrians/cyclists
  * Monocular depth estimation via AXCL
  * Adjacent lane monitoring
  * Intersection monitoring
  * Automatic backend selection (AXCL preferred, RKNN fallback)
"""

from __future__ import annotations

import os
import time
from typing import Any

import cv2
import numpy as np
import logging
import cereal.messaging as messaging
from msgq.visionipc import VisionIpcServer, VisionStreamType
from openpilot.common.params import Params
from openpilot.common.realtime import Ratekeeper
from openpilot.common.inference import (
  Backend,
  InferenceClient,
  ModelRegistry,
  get_inference_client,
)
from openpilot.selfdrive.modeld.vision.depth_anything_axcl import DepthAnythingAXCL
from openpilot.common.hardware.rk3588.camera.usb import USBCamera, USBCameraConfig
from openpilot.common.hardware.rk3588.camera.v4l2 import V4L2PixelFormat
from openpilot.common.hardware.rk3588.camera.exposure import ExposureController
from selfdrive.camerad.camera import RK3588Camera

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# Parameter keys
EOP_SIDED_ENABLED = "EOPSidedEnabled"
EOP_SIDED_AVAILABLE = "EOPSidedAvailable"
EOP_LEFT_CAMERA_DEVICE_PATH = "EOPLeftCameraDevicePath"
EOP_RIGHT_CAMERA_DEVICE_PATH = "EOPRightCameraDevicePath"
EOP_SIDE_CAMERAS_SWAPPED = "EOPSideCamerasSwapped"  # Swap L/R if installation is reversed

# Environment configuration
LEFT_CAMERA_DEFAULT = os.getenv("LEFT_CAMERA", "/dev/video2")
RIGHT_CAMERA_DEFAULT = os.getenv("RIGHT_CAMERA", "/dev/video3")
SIDE_CAMERA_WIDTH = int(os.getenv("SIDE_CAMERA_WIDTH", "1280"))
SIDE_CAMERA_HEIGHT = int(os.getenv("SIDE_CAMERA_HEIGHT", "720"))
SIDE_CAMERA_FPS = int(os.getenv("SIDE_CAMERA_FPS", "20"))

# Model configuration
SIDE_YOLO_MODEL_ID = os.getenv("SIDE_YOLO_MODEL_ID", "side_yolo")
SIDE_DEPTH_MODEL_ID = os.getenv("SIDE_DEPTH_MODEL_ID", "side_depth")

# Detection config
SIDE_YOLO_CONF = float(os.getenv("SIDE_YOLO_CONF", "0.25"))
SIDE_YOLO_NMS = float(os.getenv("SIDE_YOLO_NMS", "0.45"))
SIDE_DEPTH_MIN = float(os.getenv("SIDE_DEPTH_MIN", "0.1"))
SIDE_DEPTH_MAX = float(os.getenv("SIDE_DEPTH_MAX", "80.0"))

# Health monitoring
RESTART_COOLDOWN_SEC = float(os.getenv("SIDE_RESTART_COOLDOWN_SEC", "1.0"))

# COCO classes (compact)
COCO_CLASSES = [
  "person",
  "bicycle",
  "car",
  "motorcycle",
  "airplane",
  "bus",
  "train",
  "truck",
  "boat",
  "traffic light",
  "fire hydrant",
  "stop sign",
  "parking meter",
  "bench",
  "bird",
  "cat",
  "dog",
  "horse",
  "sheep",
  "cow",
  "elephant",
  "bear",
  "zebra",
  "giraffe",
  "backpack",
  "umbrella",
  "handbag",
  "tie",
  "suitcase",
  "frisbee",
  "skis",
  "snowboard",
  "sports ball",
  "kite",
  "baseball bat",
  "baseball glove",
  "skateboard",
  "surfboard",
  "tennis racket",
  "bottle",
  "wine glass",
  "cup",
  "fork",
  "knife",
  "spoon",
  "bowl",
  "banana",
  "apple",
  "sandwich",
  "orange",
  "broccoli",
  "carrot",
  "hot dog",
  "pizza",
  "donut",
  "cake",
  "chair",
  "couch",
  "potted plant",
  "bed",
  "dining table",
  "toilet",
  "tv",
  "laptop",
  "mouse",
  "remote",
  "keyboard",
  "cell phone",
  "microwave",
  "oven",
  "toaster",
  "sink",
  "refrigerator",
  "book",
  "clock",
  "vase",
  "scissors",
  "teddy bear",
  "hair drier",
  "toothbrush",
]

# Relevant classes for side monitoring
SIDE_RELEVANT_CLASSES = {0, 1, 2, 3, 5, 7}  # person, bicycle, car, motorcycle, bus, truck


class SideD:
  """Side camera daemon monitoring both left and right adjacent lane cameras."""

  def __init__(self) -> None:
    self.params = Params()

    if not self._param_enabled():
      logger.info("SideD: disabled via %s parameter", EOP_SIDED_ENABLED)
      self._set_available(False)
      raise SystemExit(0)

    # Camera configuration per side
    self.width = SIDE_CAMERA_WIDTH
    self.height = SIDE_CAMERA_HEIGHT
    self.fps = SIDE_CAMERA_FPS

    # Check if cameras are swapped (installation correction)
    self.cameras_swapped = self._get_cameras_swapped()
    if self.cameras_swapped:
      logger.info("SideD: cameras swapped mode enabled (EOPSideCamerasSwapped=true)")

    # Device paths (swap if needed)
    left_path = self._load_device_path("left")
    right_path = self._load_device_path("right")
    if self.cameras_swapped:
      left_path, right_path = right_path, left_path
    self.device_paths = {"left": left_path, "right": right_path}

    # Camera instances
    self.cameras: dict[str, USBCamera | None] = {"left": None, "right": None}
    self.caps: dict[str, cv2.VideoCapture | None] = {"left": None, "right": None}
    self.backends: dict[str, str] = {"left": "none", "right": "none"}

    # Exposure controllers
    self.exposure_controllers: dict[str, ExposureController] = {
      "left": ExposureController(self.device_paths["left"], self.width, self.height),
      "right": ExposureController(self.device_paths["right"], self.width, self.height),
    }
    self.avg_luma: dict[str, float] = {"left": 0.0, "right": 0.0}

    # Health tracking (like stereod)
    self._health_keys = {
      "left": "SideLeftCameraReady",
      "right": "SideRightCameraReady",
    }
    self._camera_health: dict[str, bool] = {"left": False, "right": False}
    self._restart_times: dict[str, float] = {"left": 0.0, "right": 0.0}

    # Initialize cameras
    left_ok = self._open_camera("left", initial=True)
    right_ok = self._open_camera("right", initial=True)
    if not left_ok and not right_ok:
      logger.error("SideD: no cameras available")
      self._set_available(False)
      raise SystemExit(0)
    self._set_available(True)

    # Frame counters per side
    self.frame_ids: dict[str, int] = {"left": 0, "right": 0}

    # Messaging
    self.pm = messaging.PubMaster(['leftCameraState', 'leftObjects', 'rightCameraState', 'rightObjects'])
    self.vipc = VisionIpcServer("sided")
    self.vipc.create_buffers(VisionStreamType.VISION_STREAM_LEFT, 20, self.width, self.height)
    self.vipc.create_buffers(VisionStreamType.VISION_STREAM_RIGHT, 20, self.width, self.height)
    self.vipc.start_listener()

    # Inference
    self._inference_client: InferenceClient | None = None
    self._depth_runner: DepthAnythingAXCL | None = None
    self._init_models()

    # Rate keeper
    self.ratekeeper = Ratekeeper(self.fps, print_delay_threshold=1.0)

    # Performance tracking per side
    self._inference_count: dict[str, int] = {"left": 0, "right": 0}
    self._total_time: dict[str, float] = {"left": 0.0, "right": 0.0}

    logger.info("SideD initialized (both sides)")
    logger.info("Left: %s %sx%s@%sfps", self.device_paths["left"], self.width, self.height, self.fps)
    logger.info("Right: %s %sx%s@%sfps", self.device_paths["right"], self.width, self.height, self.fps)

  def _param_enabled(self) -> bool:
    try:
      return self.params.get_bool(EOP_SIDED_ENABLED)
    except Exception:
      return True

  def _set_available(self, available: bool) -> None:
    try:
      self.params.put_bool(EOP_SIDED_AVAILABLE, available)
    except Exception:
      pass

  def _get_cameras_swapped(self) -> bool:
    """Check if cameras should be swapped (for reversed installations)."""
    try:
      return self.params.get_bool(EOP_SIDE_CAMERAS_SWAPPED)
    except Exception:
      return False

  def _load_device_path(self, side: str) -> str:
    env_key = f"{side.upper()}_CAMERA"
    param_key = EOP_LEFT_CAMERA_DEVICE_PATH if side == "left" else EOP_RIGHT_CAMERA_DEVICE_PATH
    default = LEFT_CAMERA_DEFAULT if side == "left" else RIGHT_CAMERA_DEFAULT

    env_val = os.getenv(env_key)
    if env_val:
      return env_val
    try:
      param_val = self.params.get(param_key)
      if param_val:
        return param_val.decode() if isinstance(param_val, bytes) else str(param_val)
    except Exception:
      pass
    return default

  def _set_camera_health(self, side: str, healthy: bool) -> None:
    if self._camera_health.get(side) == healthy:
      return
    self._camera_health[side] = healthy
    try:
      self.params.put_bool(self._health_keys[side], healthy)
    except Exception:
      pass

  def _open_camera(self, side: str, initial: bool = False) -> bool:
    device = self.device_paths[side]

    # Close existing
    if self.cameras[side]:
      try:
        self.cameras[side].close()
      except Exception:
        pass
      self.cameras[side] = None
    # Try zero-copy RK3588 camera first
    try:
      self.cameras[side] = RK3588Camera(
        cam_type_state=f"{side}CameraState",
        stream_type=VisionStreamType.VISION_STREAM_LEFT if side == "left" else VisionStreamType.VISION_STREAM_RIGHT,
        device_path=device,
        cam_id=f"side_{side}",
      )
      self.backends[side] = "rk3588"
      logger.info("SideD (%s): Initialized RK3588 zero-copy camera", side)
      self._set_camera_health(side, True)
      return True
    except Exception as e:
      logger.warning("SideD (%s): RK3588 camera failed (%s), falling back to USBCamera", side, e)

    # USBCamera fallback
    try:
      config = USBCameraConfig(
        device_path=device,
        width=self.width,
        height=self.height,
        fps=self.fps,
        pixel_format=V4L2PixelFormat.NV12,  # Prefer NV12
      )
      self.cameras[side] = USBCamera(config)
      if not self.cameras[side].full_initialize():
        raise RuntimeError("USBCamera init failed")
      self.backends[side] = "usb_v4l2"
      logger.info("SideD (%s): USBCamera opened %s", side, device)
      self._set_camera_health(side, True)
      return True
    except Exception as e:
      logger.warning("SideD (%s): USB V4L2 failed (%s), trying OpenCV", side, e)

    # OpenCV fallback
    try:
      cap = cv2.VideoCapture(device)
      if not cap.isOpened():
        raise RuntimeError(f"Failed to open {device}")
      cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
      cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
      cap.set(cv2.CAP_PROP_FPS, self.fps)
      self.caps[side] = cap
      self.backends[side] = "opencv"
      logger.info("SideD (%s): OpenCV opened %s", side, device)
      self._set_camera_health(side, True)
      return True
    except Exception as e:
      logger.warning("SideD (%s): failed to open camera: %s", side, e)
      self._set_camera_health(side, False)
      return False

  def _capture_frame(self, side: str) -> np.ndarray | None:
    try:
      if self.backends[side] == "rk3588" and self.cameras[side]:
        # Zero-copy path: get DMA-BUF fd and process with RGA
        dmabuf_fd = self.cameras[side].get_frame_dmabuf()
        if dmabuf_fd is not None:
          # Use RGA to get NV12 frame (hardware accelerated copy)
          nv12 = self.cameras[side].process_frame_zero_copy(dmabuf_fd)
          if nv12 is not None:
            return nv12
        return None

      elif self.backends[side] == "usb_v4l2" and self.cameras[side]:
        nv12 = self.cameras[side].capture_frame()
        if nv12 is None:
          raise RuntimeError("USB capture failed")
        self.avg_luma[side] = self.exposure_controllers[side].update_from_nv12(nv12, self.width, self.height)
        # Return NV12 directly (don't convert to BGR here)
        return nv12

      elif self.backends[side] == "opencv" and self.caps[side]:
        ret, frame = self.caps[side].read()
        if not ret or frame is None:
          raise RuntimeError("OpenCV capture failed")

        nv12 = self._bgr_to_nv12(frame)

        # Update exposure (requires Y plane)
        # nv12 is flat, Y is first H*W bytes
        y_plane = nv12[: self.width * self.height].reshape(self.height, self.width)
        self.avg_luma[side] = self.exposure_controllers[side].update_from_luma(y_plane)

        return nv12
      return None
    except Exception as e:
      logger.warning("SideD (%s): capture error: %s", side, e)
      return None

  def _bgr_to_nv12(self, frame: np.ndarray) -> np.ndarray:
    """CPU BGR->NV12 conversion (host-safe fallback)."""
    import cv2

    h, w = frame.shape[:2]
    yuv = cv2.cvtColor(frame, cv2.COLOR_BGR2YUV_I420)
    y = yuv[: h * w].reshape((h, w))
    uv_planar = yuv[h * w :]
    u = uv_planar[: (h * w) // 4].reshape((h // 2, w // 2))
    v = uv_planar[(h * w) // 4 :].reshape((h // 2, w // 2))

    uv_interleaved = np.empty((h // 2, w), dtype=np.uint8)
    uv_interleaved[:, 0::2] = u
    uv_interleaved[:, 1::2] = v

    return np.concatenate([y.reshape(-1), uv_interleaved.reshape(-1)])

  def _init_models(self) -> None:
    try:
      self._inference_client = get_inference_client()
      logger.info("SideD: YOLO inference ready (model=%s)", SIDE_YOLO_MODEL_ID)
    except Exception as e:
      logger.warning("SideD: inference client failed: %s", e)

    try:
      registry = ModelRegistry()
      spec = registry.get(SIDE_DEPTH_MODEL_ID)
      if spec and spec.backend == Backend.AXCL:
        self._depth_runner = DepthAnythingAXCL(
          model_path=str(spec.model_path),
          input_size=spec.input_size,
          scale_factor=float(spec.metadata.get("scale_factor", 1.0)),
          min_depth_m=SIDE_DEPTH_MIN,
          max_depth_m=SIDE_DEPTH_MAX,
        )
        logger.info("SideD: Depth model ready via AXCL")
    except Exception as e:
      logger.warning("SideD: depth model failed: %s", e)

  def _infer_yolo(self, frame: np.ndarray) -> list[dict[str, Any]]:
    if not self._inference_client:
      return []
    try:
      result = self._inference_client.infer(SIDE_YOLO_MODEL_ID, frame)
      detections = []
      for det in result.get("detections", []):
        cls_id = det["class_id"]
        if cls_id in SIDE_RELEVANT_CLASSES:
          detections.append(
            {
              "bbox": det["bbox"],
              "conf": det["confidence"],
              "cls": cls_id,
              "class_name": COCO_CLASSES[cls_id] if cls_id < len(COCO_CLASSES) else "unknown",
            }
          )
      return detections
    except Exception:
      return []

  def _infer_depth(self, frame: np.ndarray) -> np.ndarray:
    if not self._depth_runner:
      return np.zeros(frame.shape[:2], dtype=np.float32)
    try:
      return self._depth_runner.infer(frame)
    except Exception:
      return np.zeros(frame.shape[:2], dtype=np.float32)

  def _fuse_detections(self, detections: list[dict], depth_map: np.ndarray) -> list[dict]:
    objects = []
    for det in detections:
      x1, y1, x2, y2 = det["bbox"]
      roi = depth_map[y1:y2, x1:x2]
      depth = float(np.median(roi[roi > 0])) if roi.size > 0 and np.any(roi > 0) else 0.0
      obj = det.copy()
      obj["depth_m"] = depth
      objects.append(obj)
    return objects

  def _process_side(self, side: str, frame: np.ndarray) -> dict[str, Any]:
    start = time.monotonic()
    detections = self._infer_yolo(frame)
    depth_map = self._infer_depth(frame)
    objects = self._fuse_detections(detections, depth_map)
    elapsed = (time.monotonic() - start) * 1000
    return {"objects": objects, "depth_map": depth_map, "processing_time_ms": elapsed, "detection_count": len(detections)}

  def _publish_side(self, side: str, frame: np.ndarray, result: dict[str, Any]) -> None:
    stream = VisionStreamType.VISION_STREAM_LEFT if side == "left" else VisionStreamType.VISION_STREAM_RIGHT
    state_topic = f"{side}CameraState"
    objects_topic = f"{side}Objects"
    frame_id = self.frame_ids[side]

    try:
      self.vipc.send(stream, frame, frame_id)

      obj_msg = messaging.new_message(objects_topic)
      setattr(
        obj_msg,
        objects_topic,
        {
          "objects": result["objects"],
          "timestamp": int(time.monotonic() * 1e9),
          "frameId": frame_id,
          "detectionCount": result["detection_count"],
        },
      )
      self.pm.send(objects_topic, obj_msg)

      state_msg = messaging.new_message(state_topic)
      setattr(
        state_msg,
        state_topic,
        {
          "frameId": frame_id,
          "timestamp": int(time.monotonic() * 1e9),
          "cameraReady": self._camera_health[side],
          "processingTime": result["processing_time_ms"] / 1000.0,
        },
      )
      self.pm.send(state_topic, state_msg)
    except Exception as e:
      logger.warning("SideD (%s): publish failed: %s", side, e)

  def _handle_camera_error(self, side: str) -> None:
    self._set_camera_health(side, False)
    now = time.monotonic()
    if now - self._restart_times[side] > RESTART_COOLDOWN_SEC:
      logger.info("SideD (%s): attempting restart...", side)
      self._restart_times[side] = now
      self._open_camera(side)

  def run(self) -> None:
    logger.info("SideD: main loop starting (both sides)...")

    try:
      while True:
        # Process LEFT camera
        if self._camera_health["left"]:
          frame_left = self._capture_frame("left")
          if frame_left is not None:
            result = self._process_side("left", frame_left)
            self._publish_side("left", frame_left, result)
            self.frame_ids["left"] += 1
            self._inference_count["left"] += 1
            self._total_time["left"] += result["processing_time_ms"]
          else:
            self._handle_camera_error("left")

        # Process RIGHT camera
        if self._camera_health["right"]:
          frame_right = self._capture_frame("right")
          if frame_right is not None:
            result = self._process_side("right", frame_right)
            self._publish_side("right", frame_right, result)
            self.frame_ids["right"] += 1
            self._inference_count["right"] += 1
            self._total_time["right"] += result["processing_time_ms"]
          else:
            self._handle_camera_error("right")

        # Performance logging every 100 frames
        for side in ("left", "right"):
          if self._inference_count[side] > 0 and self._inference_count[side] % 100 == 0:
            avg = self._total_time[side] / self._inference_count[side]
            logger.info("SideD (%s): %.1fms avg", side, avg)

        self.ratekeeper.keep_time()

    except KeyboardInterrupt:
      logger.info("SideD: interrupted")
    finally:
      self.cleanup()

  def cleanup(self) -> None:
    logger.info("SideD: cleanup...")
    for side in ("left", "right"):
      if self.cameras[side]:
        try:
          self.cameras[side].close()
        except Exception:
          pass
      if self.caps[side]:
        try:
          self.caps[side].release()
        except Exception:
          pass
    self._set_available(False)


def main():
  daemon = SideD()
  daemon.run()


if __name__ == "__main__":
  main()
