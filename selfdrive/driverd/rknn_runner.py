from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import numpy as np

from openpilot.common.swaglog import cloudlog

try:
  from rknnlite.api import RKNNLite  # type: ignore
  _RKNN_AVAILABLE = True
except Exception:
  _RKNN_AVAILABLE = False
  RKNNLite = None  # type: ignore


@dataclass
class DriverMonitoringResult:
  left_driver: "DriverStatePacked"
  right_driver: "DriverStatePacked"
  wheel_on_right_prob: float
  features: np.ndarray


@dataclass
class DriverStatePacked:
  orientation: np.ndarray
  position: np.ndarray
  orientation_std: np.ndarray
  position_std: np.ndarray
  face_prob: float
  left_eye_prob: float
  right_eye_prob: float
  left_blink_prob: float
  right_blink_prob: float
  sunglasses_prob: float
  not_ready_prob: np.ndarray


class DriverMonitoringRKNN:
  """Wrapper for the RKNN driver monitoring network.

  Currently a stub: attempts to load an RKNN model if present, otherwise falls
  back to returning `None` so the caller can emit default (inactive) driver
  state messages.
  """

  def __init__(self, model_path: Optional[Path] = None) -> None:
    root = Path(__file__).parent
    self.model_path = model_path or (root / "models" / "driver_monitor.rknn")
    self.available = False
    self._rknn = None

    if not _RKNN_AVAILABLE:
      cloudlog.warning("driverd: rknnlite not installed; driver monitoring model disabled")
      return

    if not self.model_path.exists():
      cloudlog.warning("driverd: RKNN model missing at %s", self.model_path)
      return

    try:
      self._rknn = RKNNLite(verbose=False)
      ret = self._rknn.load_rknn(str(self.model_path))
      if ret != 0:
        cloudlog.error("driverd: failed to load RKNN model (%s): %s", self.model_path, ret)
        self._rknn = None
        return

      ret = self._rknn.init_runtime()
      if ret != 0:
        cloudlog.error("driverd: RKNN init_runtime failed: %s", ret)
        self._rknn = None
        return

      self.available = True
      cloudlog.info("driverd: RKNN driver monitoring model initialized from %s", self.model_path)
    except Exception as e:
      cloudlog.error(f"driverd: RKNN initialization error: {e}")
      self._rknn = None
      self.available = False

  def run(self, frame_bgr: np.ndarray, calib: np.ndarray) -> Optional[DriverMonitoringResult]:
    if not self.available or self._rknn is None:
      return None

    try:
      # Example preprocessing: convert to RGB and uint8. Adjust as needed once
      # the actual RKNN model and quantization requirements are known.
      rgb = frame_bgr[:, :, ::-1].astype(np.uint8)
      outputs = self._rknn.inference(inputs=[rgb])
      return self._parse_outputs(outputs)
    except Exception as e:
      cloudlog.error(f"driverd: RKNN inference failure: {e}")
      return None

  def release(self) -> None:
    if self._rknn is not None:
      try:
        self._rknn.release()
      except Exception:
        pass

  def _parse_outputs(self, outputs) -> DriverMonitoringResult:
    # Placeholder parser – replace with real tensor decoding once the RKNN
    # model format is finalized.
    zero = np.zeros(3, dtype=np.float32)
    dummy = DriverStatePacked(
      orientation=zero,
      position=np.zeros(3, dtype=np.float32),
      orientation_std=np.full(3, 0.5, dtype=np.float32),
      position_std=np.full(3, 0.5, dtype=np.float32),
      face_prob=0.0,
      left_eye_prob=0.0,
      right_eye_prob=0.0,
      left_blink_prob=0.0,
      right_blink_prob=0.0,
      sunglasses_prob=0.0,
      not_ready_prob=np.zeros(2, dtype=np.float32),
    )
    features = np.zeros(512, dtype=np.float32)
    return DriverMonitoringResult(
      left_driver=dummy,
      right_driver=dummy,
      wheel_on_right_prob=0.5,
      features=features,
    )


# Re-export for ease of import in driverd.py
__all__ = ["DriverMonitoringRKNN", "DriverMonitoringResult", "DriverStatePacked"]
