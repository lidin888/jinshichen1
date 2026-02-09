"""
Stereo Vision Calibration Module

Provides geometric calibration for stereo depth measurements using camerad modelV2
as ground truth. Corrects for camera pitch/yaw variations and calibrates depth scale.

Architecture:
  1. StereoDepthCorrector - Apply pitch/yaw correction from liveCalibration
  2. StereoVisionCalibrator - Calibrate using modelV2 lanes/leads
  3. CalibratedDepthMap - Apply calibration to full depth map
  4. StereoGeometryValidator - Validate against hardware specs
  5. StereoCalibrationLogger - Log calibration data

Author: EnhancedOpenPilot
Date: 2025-11-10
"""

import numpy as np
from dataclasses import dataclass
from typing import Optional, List, Tuple
from collections import deque
import time

from cereal import log
from openpilot.common.transformations.camera import DEVICE_CAMERAS
from openpilot.common.swaglog import cloudlog
from openpilot.common.transformations.model import get_camera_frame_from_model_frame


@dataclass
class CalibrationParameters:
  """Calibration parameters for stereo depth measurements."""

  # Lateral calibration (X-axis, from lane lines)
  lateral_scale: float = 1.0
  lateral_offset: float = 0.0
  lateral_r2: float = 0.0
  lateral_samples: int = 0

  # Forward calibration (Y-axis, from lead vehicle)
  forward_scale: float = 1.0
  forward_offset: float = 0.0
  forward_r2: float = 0.0
  forward_samples: int = 0

  # Calibration quality
  is_calibrated: bool = False
  calibration_time: float = 0.0

  def is_valid(self) -> bool:
    """Check if calibration parameters are valid and safe to use."""
    import math

    # Basic checks
    if not (self.is_calibrated and
            self.lateral_r2 > 0.9 and
            self.forward_r2 > 0.9 and
            self.lateral_samples >= 50 and
            self.forward_samples >= 50):
      return False

    # Validate scale factors are reasonable (near 1.0, within 0.5-2.0 range)
    if not (0.5 < self.lateral_scale < 2.0):
      return False
    if not (0.5 < self.forward_scale < 2.0):
      return False

    # Validate offsets are small (<2m - larger values indicate system error)
    if abs(self.lateral_offset) > 2.0:
      return False
    if abs(self.forward_offset) > 2.0:
      return False

    # Validate no NaN/Inf in parameters
    if not (math.isfinite(self.lateral_scale) and math.isfinite(self.forward_scale) and
            math.isfinite(self.lateral_offset) and math.isfinite(self.forward_offset)):
      return False

    return True

  def to_dict(self) -> dict:
    """Convert to dictionary for JSON serialization."""
    return {
      'lateral_scale': self.lateral_scale,
      'lateral_offset': self.lateral_offset,
      'lateral_r2': self.lateral_r2,
      'lateral_samples': self.lateral_samples,
      'forward_scale': self.forward_scale,
      'forward_offset': self.forward_offset,
      'forward_r2': self.forward_r2,
      'forward_samples': self.forward_samples,
      'is_calibrated': self.is_calibrated,
      'calibration_time': self.calibration_time,
    }

  @classmethod
  def from_dict(cls, data: dict) -> 'CalibrationParameters':
    """Create from dictionary (JSON deserialization)."""
    return cls(
      lateral_scale=data.get('lateral_scale', 1.0),
      lateral_offset=data.get('lateral_offset', 0.0),
      lateral_r2=data.get('lateral_r2', 0.0),
      lateral_samples=data.get('lateral_samples', 0),
      forward_scale=data.get('forward_scale', 1.0),
      forward_offset=data.get('forward_offset', 0.0),
      forward_r2=data.get('forward_r2', 0.0),
      forward_samples=data.get('forward_samples', 0),
      is_calibrated=data.get('is_calibrated', False),
      calibration_time=data.get('calibration_time', 0.0),
    )


class StereoDepthCorrector:
  """
  Apply pitch/yaw corrections to stereo depth measurements.

  Uses liveCalibration message to correct for camera mounting variations.
  This is the foundation - without pitch correction, depth measurements are incorrect.
  """

  def __init__(self):
    # Camera intrinsics (from DEVICE_CAMERAS - stereod uses same as wide_road_camera)
    self.focal_length = DEVICE_CAMERAS['wide_road_camera']['focal_length']  # Pixels
    self.cx = DEVICE_CAMERAS['wide_road_camera']['image_size'][0] / 2  # Principal point X
    self.cy = DEVICE_CAMERAS['wide_road_camera']['image_size'][1] / 2  # Principal point Y

    # Current calibration state (from liveCalibration message)
    self.pitch = 0.0  # Radians
    self.yaw = 0.0    # Radians
    self.roll = 0.0   # Radians
    self.height = 1.22  # Meters (default vehicle camera height)

    # Calibration valid flag
    self.calibration_valid = False

  def update_from_live_calibration(self, live_calib: log.LiveCalibrationData):
    """
    Update pitch/yaw/roll from liveCalibration message.

    Args:
      live_calib: LiveCalibrationData from calibrationd
    """
    if live_calib.calStatus == log.LiveCalibrationData.Status.calibrated:
      # Extract RPY (roll, pitch, yaw) from calibration
      self.roll = live_calib.rpyCalib[0]
      self.pitch = live_calib.rpyCalib[1]
      self.yaw = live_calib.rpyCalib[2]
      self.height = live_calib.height[0] if len(live_calib.height) > 0 else 1.22
      self.calibration_valid = True
    else:
      self.calibration_valid = False

  def correct_depth_point(self, pixel_x: float, pixel_y: float, depth_raw: float) -> Tuple[float, float, float]:
    """
    Apply pitch/yaw correction to a single depth measurement.

    Args:
      pixel_x: Pixel X coordinate
      pixel_y: Pixel Y coordinate
      depth_raw: Raw depth from stereo matching (meters)

    Returns:
      (X, Y, Z) in device frame (x=forward, y=right, z=down)
    """
    if not self.calibration_valid or depth_raw <= 0:
      # No calibration available - use raw depth (uncorrected)
      X_raw = (pixel_x - self.cx) * depth_raw / self.focal_length
      Y_raw = depth_raw
      Z_raw = (pixel_y - self.cy) * depth_raw / self.focal_length
      return X_raw, Y_raw, Z_raw

    # Step 1: Convert pixel to camera frame ray (normalized direction)
    ray_x = (pixel_x - self.cx) / self.focal_length
    ray_y = (pixel_y - self.cy) / self.focal_length
    ray_z = 1.0  # Normalized depth direction

    # Step 2: Apply pitch correction (most significant for depth)
    # Pitch down (positive) makes objects appear closer
    # Pitch up (negative) makes objects appear farther
    cos_pitch = np.cos(self.pitch)
    sin_pitch = np.sin(self.pitch)

    # Rotate ray by pitch (around X-axis in camera frame)
    ray_y_corrected = ray_y * cos_pitch - ray_z * sin_pitch
    ray_z_corrected = ray_y * sin_pitch + ray_z * cos_pitch

    # Step 3: Apply yaw correction (less significant, but matters for lateral)
    cos_yaw = np.cos(self.yaw)
    sin_yaw = np.sin(self.yaw)

    # Rotate ray by yaw (around Z-axis)
    ray_x_corrected = ray_x * cos_yaw - ray_y_corrected * sin_yaw
    ray_y_final = ray_x * sin_yaw + ray_y_corrected * cos_yaw

    # Step 4: Scale corrected ray by raw depth (produces view frame coordinates)
    view_x = ray_x_corrected * depth_raw      # RIGHT (lateral)
    view_y = ray_y_final * depth_raw          # DOWN (vertical, after pitch rotation)
    view_z = ray_z_corrected * depth_raw      # FORWARD (depth, after pitch rotation)

    # Step 5: Transform from view frame to device frame
    # device frame: x=forward, y=right, z=down
    # view frame: x=right, y=down, z=forward
    device_x = view_z  # FORWARD = view_z
    device_y = view_x  # RIGHT = view_x
    device_z = view_y  # DOWN = view_y

    return device_x, device_y, device_z

  def correct_depth_map(self, depth_map: np.ndarray) -> np.ndarray:
    """
    Apply pitch/yaw correction to entire depth map.

    Args:
      depth_map: Raw depth map (H×W) in meters

    Returns:
      Corrected depth map (H×W×3) with (X, Y, Z) coordinates
    """
    H, W = depth_map.shape

    # Create meshgrid of pixel coordinates
    pixel_y, pixel_x = np.meshgrid(np.arange(H), np.arange(W), indexing='ij')

    # Vectorized correction
    if not self.calibration_valid:
      # No calibration - use raw depth
      X_raw = (pixel_x - self.cx) * depth_map / self.focal_length
      Y_raw = depth_map
      Z_raw = (pixel_y - self.cy) * depth_map / self.focal_length
      return np.stack([X_raw, Y_raw, Z_raw], axis=-1)

    # Apply pitch/yaw correction (vectorized)
    ray_x = (pixel_x - self.cx) / self.focal_length
    ray_y = (pixel_y - self.cy) / self.focal_length
    ray_z = np.ones_like(ray_x)

    # Pitch correction
    cos_pitch = np.cos(self.pitch)
    sin_pitch = np.sin(self.pitch)
    ray_y_corrected = ray_y * cos_pitch - ray_z * sin_pitch
    ray_z_corrected = ray_y * sin_pitch + ray_z * cos_pitch

    # Yaw correction
    cos_yaw = np.cos(self.yaw)
    sin_yaw = np.sin(self.yaw)
    ray_x_corrected = ray_x * cos_yaw - ray_y_corrected * sin_yaw
    ray_y_final = ray_x * sin_yaw + ray_y_corrected * cos_yaw

    # Scale by depth (produces view frame coordinates)
    view_x = ray_x_corrected * depth_map      # RIGHT (lateral)
    view_y = ray_y_final * depth_map          # DOWN (vertical)
    view_z = ray_z_corrected * depth_map      # FORWARD (depth)

    # Transform from view frame to device frame
    # device: x=forward, y=right, z=down
    # view: x=right, y=down, z=forward
    device_x = view_z  # FORWARD
    device_y = view_x  # RIGHT
    device_z = view_y  # DOWN

    return np.stack([device_x, device_y, device_z], axis=-1)


class StereoVisionCalibrator:
  """
  Calibrate stereo measurements using camerad modelV2 as ground truth.

  Performs two-axis calibration:
    1. Lateral (X-axis): Using lane lines from modelV2.laneLines
    2. Forward (Y-axis): Using lead vehicle from modelV2.leadsV3

  This builds on top of pitch correction to refine scale/offset.
  """

  # Configuration
  MIN_SAMPLES_FOR_CALIBRATION = 50  # Minimum samples before calibration is valid
  MAX_SAMPLES_BUFFER = 500  # Keep last 500 samples for rolling calibration

  # Sample quality thresholds
  MIN_LANE_CONFIDENCE = 0.5  # Minimum modelV2 lane confidence
  MIN_LEAD_CONFIDENCE = 0.5  # Minimum modelV2 lead confidence
  MAX_SAMPLE_ERROR = 5.0     # Reject outliers >5m error

  def __init__(self):
    # Lateral calibration samples (X-axis, from lanes)
    self.lane_samples = deque(maxlen=self.MAX_SAMPLES_BUFFER)

    # Forward calibration samples (Y-axis, from lead)
    self.lead_samples = deque(maxlen=self.MAX_SAMPLES_BUFFER)

    # Current calibration parameters
    self.params = CalibrationParameters()

    # Last calibration time
    self.last_calibration_time = 0.0

  def add_lane_sample(self, model_lane_x: float, stereo_lane_x: float, confidence: float):
    """
    Add a lane line sample for lateral calibration.

    Args:
      model_lane_x: Lateral position from modelV2.laneLines (meters)
      stereo_lane_x: Lateral position from stereo detection (meters)
      confidence: Lane confidence from modelV2 (0-1)
    """
    if confidence < self.MIN_LANE_CONFIDENCE:
      return  # Skip low-confidence samples

    # Outlier rejection: Check if sample is within 3-sigma of existing distribution
    # Require at least 10 samples for meaningful statistics (avoid empty/small array issues)
    if len(self.lane_samples) >= max(10, self.MIN_SAMPLES_FOR_CALIBRATION) and self.params.lateral_r2 > 0.5:
      # Compute expected stereo value from model using current calibration
      expected_stereo = model_lane_x * self.params.lateral_scale + self.params.lateral_offset
      residual = abs(stereo_lane_x - expected_stereo)

      # Compute 3-sigma threshold from sample distribution
      stereo_values = np.array([s[1] for s in self.lane_samples])
      model_values = np.array([s[0] for s in self.lane_samples])
      residuals = stereo_values - (model_values * self.params.lateral_scale + self.params.lateral_offset)

      # Protect against empty array or single sample (std would be 0 or nan)
      if len(residuals) >= 3:
        threshold = max(3.0 * np.std(residuals), 1.0)  # At least 1m threshold
      else:
        threshold = 1.0  # Use fixed threshold for small sample sets

      if residual > threshold:
        cloudlog.warning(f"Rejecting lane outlier: residual={residual:.2f}m > threshold={threshold:.2f}m")
        return

    self.lane_samples.append((model_lane_x, stereo_lane_x, confidence))

  def add_lead_sample(self, model_lead_x: float, model_lead_y: float,
                     stereo_lead_x: float, stereo_lead_y: float,
                     stereo_width_m: Optional[float], stereo_height_m: Optional[float],
                     confidence: float):
    """
    Add a lead vehicle sample for calibration (both lateral and forward).

    Lead vehicles provide rich calibration data:
      - X position (lateral) - use for lateral calibration
      - Y position (forward) - use for forward calibration
      - Width (meters) - cross-check lateral scale at distance
      - Height (meters) - cross-check vertical scale

    Args:
      model_lead_x: Lateral position from modelV2.leadsV3 (meters, y[0])
      model_lead_y: Forward distance from modelV2.leadsV3 (meters, x[0])
      stereo_lead_x: Lateral position from stereo detection (meters)
      stereo_lead_y: Forward distance from stereo detection (meters)
      stereo_width_m: Vehicle width from stereo bbox (meters, optional)
      stereo_height_m: Vehicle height from stereo bbox (meters, optional)
      confidence: Lead confidence from modelV2 (0-1)
    """
    if confidence < self.MIN_LEAD_CONFIDENCE:
      return  # Skip low-confidence samples

    # CRITICAL: Validate match quality before adding sample
    # Reject if positions are too different (likely wrong vehicle matched)
    if not self._validate_lead_match(model_lead_x, model_lead_y, stereo_lead_x, stereo_lead_y):
      return  # Skip mismatched vehicles

    # Statistical outlier rejection (additional layer beyond match validation)
    # Require at least 10 samples for meaningful statistics
    if len(self.lead_samples) >= max(10, self.MIN_SAMPLES_FOR_CALIBRATION) and self.params.forward_r2 > 0.5:
      # Check forward (Y) outliers
      expected_stereo_y = model_lead_y * self.params.forward_scale + self.params.forward_offset
      residual_y = abs(stereo_lead_y - expected_stereo_y)

      stereo_y_values = np.array([s[3] for s in self.lead_samples])
      model_y_values = np.array([s[1] for s in self.lead_samples])
      residuals_y = stereo_y_values - (model_y_values * self.params.forward_scale + self.params.forward_offset)

      # Protect against empty/small arrays
      if len(residuals_y) >= 3:
        threshold_y = max(3.0 * np.std(residuals_y), 2.0)  # At least 2m threshold for forward
      else:
        threshold_y = 2.0  # Use fixed threshold

      if residual_y > threshold_y:
        cloudlog.warning(f"Rejecting lead outlier (forward): residual={residual_y:.2f}m > threshold={threshold_y:.2f}m")
        return

    # Store as tuple: (model_x, model_y, stereo_x, stereo_y, stereo_w, stereo_h, conf)
    self.lead_samples.append((model_lead_x, model_lead_y, stereo_lead_x, stereo_lead_y,
                              stereo_width_m, stereo_height_m, confidence))

    # ALSO add to lane_samples for lateral calibration (lead X position is like a lane marker)
    # This increases lateral sample count and improves calibration robustness
    # Apply same outlier rejection as regular lane samples
    if len(self.lane_samples) >= max(10, self.MIN_SAMPLES_FOR_CALIBRATION) and self.params.lateral_r2 > 0.5:
      expected_stereo_x = model_lead_x * self.params.lateral_scale + self.params.lateral_offset
      residual_x = abs(stereo_lead_x - expected_stereo_x)
      stereo_x_values = np.array([s[1] for s in self.lane_samples])
      model_x_values = np.array([s[0] for s in self.lane_samples])
      residuals_x = stereo_x_values - (model_x_values * self.params.lateral_scale + self.params.lateral_offset)

      # Protect against empty/small arrays
      if len(residuals_x) >= 3:
        threshold_x = max(3.0 * np.std(residuals_x), 1.0)
      else:
        threshold_x = 1.0

      if residual_x > threshold_x:
        cloudlog.warning(f"Rejecting lead outlier (lateral): residual={residual_x:.2f}m > threshold={threshold_x:.2f}m")
        return  # Don't add to lane_samples either

    self.lane_samples.append((model_lead_x, stereo_lead_x, confidence))

  def _validate_lead_match(self, model_x: float, model_y: float,
                           stereo_x: float, stereo_y: float) -> bool:
    """
    Validate that stereo detection matches modelV2 lead (not a different vehicle).

    Critical for rejecting wrong matches when gridd detects 10-20 vehicles
    but modelV2 only tracks 2-3 leads.

    Args:
      model_x: Lateral position from modelV2 (meters)
      model_y: Forward distance from modelV2 (meters)
      stereo_x: Lateral position from stereo (meters)
      stereo_y: Forward distance from stereo (meters)

    Returns:
      True if match is valid, False if likely wrong vehicle
    """
    # Before calibration: Allow large errors (up to 3m lateral, 10m forward)
    # After calibration: Tighten thresholds based on current calibration quality
    if not self.params.is_calibrated:
      # Initial collection: Be lenient (stereo is uncalibrated)
      max_lateral_error = 3.0   # 3m lateral tolerance (1-2 lane widths)
      max_forward_error = 10.0  # 10m forward tolerance
    else:
      # After calibration: Tighten based on R² quality
      # If R² is high (good calibration), expect small errors
      max_lateral_error = 1.0 / self.params.lateral_r2 if self.params.lateral_r2 > 0.5 else 3.0
      max_forward_error = 5.0 / self.params.forward_r2 if self.params.forward_r2 > 0.5 else 10.0

    # Check lateral match
    lateral_error = abs(model_x - stereo_x)
    if lateral_error > max_lateral_error:
      return False  # Different vehicle (wrong lane)

    # Check forward match
    forward_error = abs(model_y - stereo_y)
    if forward_error > max_forward_error:
      return False  # Different vehicle (too far ahead/behind)

    # Both X and Y match within tolerance
    return True

  def calibrate_lateral(self) -> bool:
    """
    Perform lateral (X-axis) calibration using lane samples.

    Computes: X_calibrated = (X_stereo - offset) / scale

    Returns:
      True if calibration successful (R² > 0.9)
    """
    if len(self.lane_samples) < self.MIN_SAMPLES_FOR_CALIBRATION:
      return False

    # Extract samples
    model_x = np.array([s[0] for s in self.lane_samples])
    stereo_x = np.array([s[1] for s in self.lane_samples])
    weights = np.array([s[2] for s in self.lane_samples])  # Use confidence as weight

    # Weighted least squares: model_x = scale * stereo_x + offset
    # Rearrange: stereo_x = (model_x - offset) / scale
    W = np.diag(weights)
    A = np.column_stack([stereo_x, np.ones_like(stereo_x)])

    # Solve: (A^T W A)^-1 A^T W model_x
    try:
      params, residuals, rank, s = np.linalg.lstsq(A.T @ W @ A, A.T @ W @ model_x, rcond=None)
      scale = params[0]
      offset = params[1]
    except np.linalg.LinAlgError:
      return False

    # Compute R² score
    ss_res = np.sum(weights * (model_x - (scale * stereo_x + offset))**2)
    ss_tot = np.sum(weights * (model_x - np.average(model_x, weights=weights))**2)
    r2 = 1 - (ss_res / ss_tot) if ss_tot > 0 else 0.0

    # Update parameters (inverse transform for calibration)
    self.params.lateral_scale = scale
    self.params.lateral_offset = offset
    self.params.lateral_r2 = r2
    self.params.lateral_samples = len(self.lane_samples)

    return r2 > 0.9

  def calibrate_forward(self) -> bool:
    """
    Perform forward (Y-axis) calibration using lead samples.

    Computes: Y_calibrated = (Y_stereo - offset) / scale

    Returns:
      True if calibration successful (R² > 0.9)
    """
    if len(self.lead_samples) < self.MIN_SAMPLES_FOR_CALIBRATION:
      return False

    # Extract samples: (model_x, model_y, stereo_x, stereo_y, stereo_w, stereo_h, conf)
    model_y = np.array([s[1] for s in self.lead_samples])    # model_lead_y
    stereo_y = np.array([s[3] for s in self.lead_samples])   # stereo_lead_y
    weights = np.array([s[6] for s in self.lead_samples])    # confidence

    # Weighted least squares: model_y = scale * stereo_y + offset
    W = np.diag(weights)
    A = np.column_stack([stereo_y, np.ones_like(stereo_y)])

    try:
      params, residuals, rank, s = np.linalg.lstsq(A.T @ W @ A, A.T @ W @ model_y, rcond=None)
      scale = params[0]
      offset = params[1]
    except np.linalg.LinAlgError:
      return False

    # Compute R² score
    ss_res = np.sum(weights * (model_y - (scale * stereo_y + offset))**2)
    ss_tot = np.sum(weights * (model_y - np.average(model_y, weights=weights))**2)
    r2 = 1 - (ss_res / ss_tot) if ss_tot > 0 else 0.0

    # Update parameters
    self.params.forward_scale = scale
    self.params.forward_offset = offset
    self.params.forward_r2 = r2
    self.params.forward_samples = len(self.lead_samples)

    return r2 > 0.9

  def calibrate(self) -> bool:
    """
    Perform full calibration (lateral + forward).

    Returns:
      True if both axes calibrated successfully
    """
    lateral_ok = self.calibrate_lateral()
    forward_ok = self.calibrate_forward()

    if lateral_ok and forward_ok:
      self.params.is_calibrated = True
      self.params.calibration_time = time.monotonic()
      self.last_calibration_time = self.params.calibration_time
      return True

    return False

  def apply_calibration(self, x_raw: float, y_raw: float) -> Tuple[float, float]:
    """
    Apply calibration to raw stereo measurements.

    Args:
      x_raw: Raw lateral position (meters)
      y_raw: Raw forward distance (meters)

    Returns:
      (x_calibrated, y_calibrated) in meters
    """
    # Use is_valid() instead of just is_calibrated to ensure parameters are safe
    if not self.params.is_valid():
      return x_raw, y_raw

    # Additional division by zero check (redundant with is_valid but defensive)
    if abs(self.params.lateral_scale) < 1e-6 or abs(self.params.forward_scale) < 1e-6:
      cloudlog.error(f"Invalid calibration scale: lateral={self.params.lateral_scale}, forward={self.params.forward_scale}")
      return x_raw, y_raw

    # Apply inverse transform: calibrated = (raw - offset) / scale
    x_cal = (x_raw - self.params.lateral_offset) / self.params.lateral_scale
    y_cal = (y_raw - self.params.forward_offset) / self.params.forward_scale

    return x_cal, y_cal

  def get_calibration_status(self) -> str:
    """Get human-readable calibration status."""
    if not self.params.is_calibrated:
      return f"Not calibrated (lateral: {len(self.lane_samples)}/{self.MIN_SAMPLES_FOR_CALIBRATION}, forward: {len(self.lead_samples)}/{self.MIN_SAMPLES_FOR_CALIBRATION})"

    return (f"Calibrated - Lateral: scale={self.params.lateral_scale:.3f}, offset={self.params.lateral_offset:.3f}m, R²={self.params.lateral_r2:.3f} | "
            f"Forward: scale={self.params.forward_scale:.3f}, offset={self.params.forward_offset:.3f}m, R²={self.params.forward_r2:.3f}")

  def save_to_params(self, params_instance) -> None:
    """
    Save calibration to Params (persistent storage).

    Args:
      params_instance: Params() instance
    """
    import json
    params_dict = self.params.to_dict()
    params_json = json.dumps(params_dict)
    params_instance.put_nonblocking("StereoCalibrationParams", params_json)

  def load_from_params(self, params_instance) -> bool:
    """
    Load calibration from Params (persistent storage).

    Args:
      params_instance: Params() instance

    Returns:
      True if calibration loaded successfully
    """
    import json
    try:
      params_json = params_instance.get("StereoCalibrationParams")
      if params_json is None:
        return False

      params_dict = json.loads(params_json)
      self.params = CalibrationParameters.from_dict(params_dict)
      return self.params.is_calibrated
    except Exception as e:
      # Failed to load, keep default parameters
      return False


class CalibratedDepthMap:
  """
  Apply full-frame calibration to stereo depth maps.

  Combines pitch correction + vision calibration for all pixels.
  Provides calibrated (X, Y, Z) coordinates for entire depth map.
  """

  def __init__(self, depth_corrector: StereoDepthCorrector, vision_calibrator: StereoVisionCalibrator):
    self.depth_corrector = depth_corrector
    self.vision_calibrator = vision_calibrator

    # Camera intrinsics (copied from depth_corrector)
    self.focal_length = depth_corrector.focal_length
    self.cx = depth_corrector.cx
    self.cy = depth_corrector.cy

  def depth_to_point_cloud(self, depth_map: np.ndarray, apply_calibration: bool = True) -> np.ndarray:
    """
    Convert depth map to calibrated 3D point cloud.

    Args:
      depth_map: Raw depth map (H×W) in meters
      apply_calibration: If True, apply vision calibration (default True)

    Returns:
      Point cloud (H×W×3) with (X, Y, Z) in device frame
    """
    # Step 1: Apply pitch/yaw correction
    xyz_corrected = self.depth_corrector.correct_depth_map(depth_map)

    # Use is_valid() instead of is_calibrated to ensure parameters are safe
    if not apply_calibration or not self.vision_calibrator.params.is_valid():
      return xyz_corrected

    # Step 2: Apply vision calibration (scale/offset)
    X_raw = xyz_corrected[:, :, 0]
    Y_raw = xyz_corrected[:, :, 1]
    Z_raw = xyz_corrected[:, :, 2]

    # Apply lateral calibration (X-axis)
    X_calibrated = (X_raw - self.vision_calibrator.params.lateral_offset) / self.vision_calibrator.params.lateral_scale

    # Apply forward calibration (Y-axis)
    Y_calibrated = (Y_raw - self.vision_calibrator.params.forward_offset) / self.vision_calibrator.params.forward_scale

    # Z is derived from pitch correction, no separate calibration needed
    Z_calibrated = Z_raw

    return np.stack([X_calibrated, Y_calibrated, Z_calibrated], axis=-1)

  def get_calibrated_point(self, pixel_x: int, pixel_y: int, depth_map: np.ndarray) -> Tuple[float, float, float]:
    """
    Get calibrated 3D point for a single pixel.

    Args:
      pixel_x: Pixel X coordinate
      pixel_y: Pixel Y coordinate
      depth_map: Raw depth map (H×W)

    Returns:
      (X, Y, Z) in device frame (calibrated)
    """
    depth_raw = depth_map[pixel_y, pixel_x]

    # Apply pitch/yaw correction
    X_raw, Y_raw, Z_raw = self.depth_corrector.correct_depth_point(pixel_x, pixel_y, depth_raw)

    # Apply vision calibration (use is_valid() for safety)
    if self.vision_calibrator.params.is_valid():
      X_cal, Y_cal = self.vision_calibrator.apply_calibration(X_raw, Y_raw)
      return X_cal, Y_cal, Z_raw
    else:
      return X_raw, Y_raw, Z_raw


class StereoGeometryValidator:
  """
  Validate stereo calibration against hardware specifications.

  Ensures calibration parameters are physically realistic based on:
    - IMX415 2.8mm lens → focal ~843 pixels
    - Baseline: 80mm
    - Scale factors should be close to 1.0 (within ±15%)
    - Offsets should be small (<0.5m)
  """

  # IMX415 2.8mm lens specifications
  THEORETICAL_FOCAL_PX = 843.0      # Theoretical focal length in pixels
  THEORETICAL_BASELINE_M = 0.080    # 80mm physical separation

  # Validation tolerances
  FOCAL_TOLERANCE = 0.10       # ±10% focal length variation allowed
  BASELINE_TOLERANCE = 0.10    # ±10% baseline variation allowed
  SCALE_TOLERANCE = 0.15       # ±15% scale factor variation allowed
  MAX_OFFSET_M = 0.5           # Maximum offset: 0.5 meters

  def __init__(self):
    self.validation_errors: List[str] = []

  def validate_calibration(self, calibrator: StereoVisionCalibrator,
                          depth_corrector: StereoDepthCorrector) -> bool:
    """
    Validate calibration parameters against hardware specs.

    Args:
      calibrator: StereoVisionCalibrator with calibration results
      depth_corrector: StereoDepthCorrector with camera intrinsics

    Returns:
      True if all validation checks pass
    """
    self.validation_errors.clear()

    if not calibrator.params.is_calibrated:
      self.validation_errors.append("Calibration not complete")
      return False

    # Check 1: Focal length within tolerance
    focal_error = abs(depth_corrector.focal_length - self.THEORETICAL_FOCAL_PX) / self.THEORETICAL_FOCAL_PX
    if focal_error > self.FOCAL_TOLERANCE:
      self.validation_errors.append(
        f"Focal length {depth_corrector.focal_length:.1f}px deviates {focal_error*100:.1f}% from theoretical {self.THEORETICAL_FOCAL_PX}px (max {self.FOCAL_TOLERANCE*100:.1f}%)"
      )

    # Check 2: Lateral scale within tolerance (should be close to 1.0)
    lateral_scale_error = abs(calibrator.params.lateral_scale - 1.0)
    if lateral_scale_error > self.SCALE_TOLERANCE:
      self.validation_errors.append(
        f"Lateral scale {calibrator.params.lateral_scale:.3f} deviates {lateral_scale_error*100:.1f}% from 1.0 (max {self.SCALE_TOLERANCE*100:.1f}%)"
      )

    # Check 3: Forward scale within tolerance
    forward_scale_error = abs(calibrator.params.forward_scale - 1.0)
    if forward_scale_error > self.SCALE_TOLERANCE:
      self.validation_errors.append(
        f"Forward scale {calibrator.params.forward_scale:.3f} deviates {forward_scale_error*100:.1f}% from 1.0 (max {self.SCALE_TOLERANCE*100:.1f}%)"
      )

    # Check 4: Lateral offset within bounds
    if abs(calibrator.params.lateral_offset) > self.MAX_OFFSET_M:
      self.validation_errors.append(
        f"Lateral offset {calibrator.params.lateral_offset:.2f}m exceeds maximum {self.MAX_OFFSET_M}m"
      )

    # Check 5: Forward offset within bounds
    if abs(calibrator.params.forward_offset) > self.MAX_OFFSET_M:
      self.validation_errors.append(
        f"Forward offset {calibrator.params.forward_offset:.2f}m exceeds maximum {self.MAX_OFFSET_M}m"
      )

    # Check 6: R² scores acceptable
    if calibrator.params.lateral_r2 < 0.9:
      self.validation_errors.append(
        f"Lateral R² {calibrator.params.lateral_r2:.3f} below minimum 0.9 (poor fit)"
      )

    if calibrator.params.forward_r2 < 0.9:
      self.validation_errors.append(
        f"Forward R² {calibrator.params.forward_r2:.3f} below minimum 0.9 (poor fit)"
      )

    return len(self.validation_errors) == 0

  def get_validation_report(self) -> str:
    """Get human-readable validation report."""
    if len(self.validation_errors) == 0:
      return "✅ All validation checks passed"

    report = "❌ Validation failed:\n"
    for error in self.validation_errors:
      report += f"  - {error}\n"
    return report


class StereoCalibrationLogger:
  """
  Log calibration data for analysis and debugging.

  Outputs:
    - calibration_samples_<session>.jsonl - Raw samples (streaming)
    - calibration_result_<session>.yaml - Human-readable summary
    - validation_report_<session>.json - Accuracy metrics
    - error_analysis_<session>.csv - Per-sample errors for plotting
  """

  def __init__(self, output_dir: str = "/data/stereo_calibration"):
    import os
    self.output_dir = output_dir
    os.makedirs(output_dir, exist_ok=True)

    # Generate session ID
    import datetime
    self.session_id = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")

    # File paths
    self.samples_file = os.path.join(output_dir, f"calibration_samples_{self.session_id}.jsonl")
    self.result_file = os.path.join(output_dir, f"calibration_result_{self.session_id}.yaml")
    self.validation_file = os.path.join(output_dir, f"validation_report_{self.session_id}.json")
    self.error_file = os.path.join(output_dir, f"error_analysis_{self.session_id}.csv")

    # Open sample log file
    self.samples_fd = open(self.samples_file, 'w')

    # Sample counter
    self.sample_count = 0

  def log_lane_sample(self, model_x: float, stereo_x: float, confidence: float, timestamp: float):
    """Log a lane sample (JSONL format)."""
    import json
    sample = {
      "type": "lane",
      "timestamp": timestamp,
      "model_x": model_x,
      "stereo_x": stereo_x,
      "confidence": confidence,
      "error": abs(model_x - stereo_x)
    }
    self.samples_fd.write(json.dumps(sample) + "\n")
    self.samples_fd.flush()
    self.sample_count += 1

  def log_lead_sample(self, model_x: float, model_y: float,
                     stereo_x: float, stereo_y: float,
                     stereo_width_m: Optional[float], stereo_height_m: Optional[float],
                     confidence: float, timestamp: float):
    """Log a lead sample (JSONL format) with full 3D data."""
    import json
    sample = {
      "type": "lead",
      "timestamp": timestamp,
      "model_x": model_x,
      "model_y": model_y,
      "stereo_x": stereo_x,
      "stereo_y": stereo_y,
      "stereo_width_m": stereo_width_m,
      "stereo_height_m": stereo_height_m,
      "confidence": confidence,
      "error_x": abs(model_x - stereo_x),
      "error_y": abs(model_y - stereo_y)
    }
    self.samples_fd.write(json.dumps(sample) + "\n")
    self.samples_fd.flush()
    self.sample_count += 1

  def log_calibration_result(self, calibrator: StereoVisionCalibrator,
                             validator: StereoGeometryValidator):
    """Write calibration result to YAML file."""
    import yaml

    result = {
      "session_id": self.session_id,
      "calibration": {
        "is_calibrated": calibrator.params.is_calibrated,
        "calibration_time": calibrator.params.calibration_time,
        "lateral": {
          "scale": float(calibrator.params.lateral_scale),
          "offset": float(calibrator.params.lateral_offset),
          "r2": float(calibrator.params.lateral_r2),
          "samples": calibrator.params.lateral_samples
        },
        "forward": {
          "scale": float(calibrator.params.forward_scale),
          "offset": float(calibrator.params.forward_offset),
          "r2": float(calibrator.params.forward_r2),
          "samples": calibrator.params.forward_samples
        }
      },
      "validation": {
        "passed": len(validator.validation_errors) == 0,
        "errors": validator.validation_errors
      },
      "samples_logged": self.sample_count
    }

    with open(self.result_file, 'w') as f:
      yaml.dump(result, f, default_flow_style=False)

  def compute_error_statistics(self, calibrator: StereoVisionCalibrator) -> dict:
    """Compute error statistics from calibration samples."""
    # Lateral errors
    lateral_errors = []
    for model_x, stereo_x, conf in calibrator.lane_samples:
      # Apply calibration
      x_cal = (stereo_x - calibrator.params.lateral_offset) / calibrator.params.lateral_scale
      error = abs(model_x - x_cal)
      lateral_errors.append(error)

    # Forward errors
    forward_errors = []
    for model_y, stereo_y, conf in calibrator.lead_samples:
      # Apply calibration
      y_cal = (stereo_y - calibrator.params.forward_offset) / calibrator.params.forward_scale
      error = abs(model_y - y_cal)
      forward_errors.append(error)

    # Statistics
    stats = {}

    if len(lateral_errors) > 0:
      lateral_errors = np.array(lateral_errors)
      stats["lateral"] = {
        "mean_error_m": float(np.mean(lateral_errors)),
        "median_error_m": float(np.median(lateral_errors)),
        "rmse_m": float(np.sqrt(np.mean(lateral_errors**2))),
        "p95_error_m": float(np.percentile(lateral_errors, 95)),
        "max_error_m": float(np.max(lateral_errors)),
        "samples": len(lateral_errors)
      }

    if len(forward_errors) > 0:
      forward_errors = np.array(forward_errors)
      stats["forward"] = {
        "mean_error_m": float(np.mean(forward_errors)),
        "median_error_m": float(np.median(forward_errors)),
        "rmse_m": float(np.sqrt(np.mean(forward_errors**2))),
        "p95_error_m": float(np.percentile(forward_errors, 95)),
        "max_error_m": float(np.max(forward_errors)),
        "samples": len(forward_errors)
      }

    return stats

  def log_validation_report(self, calibrator: StereoVisionCalibrator,
                            validator: StereoGeometryValidator):
    """Write validation report with error statistics to JSON."""
    import json

    stats = self.compute_error_statistics(calibrator)

    report = {
      "session_id": self.session_id,
      "validation_passed": len(validator.validation_errors) == 0,
      "validation_errors": validator.validation_errors,
      "error_statistics": stats,
      "accuracy_targets": {
        "lateral_target_m": 0.05,  # 5cm target
        "forward_target_m": 0.50,  # 50cm target
        "lateral_achieved": stats.get("lateral", {}).get("median_error_m", 999) < 0.05 if "lateral" in stats else False,
        "forward_achieved": stats.get("forward", {}).get("median_error_m", 999) < 0.50 if "forward" in stats else False
      }
    }

    with open(self.validation_file, 'w') as f:
      json.dump(report, f, indent=2)

  def write_error_csv(self, calibrator: StereoVisionCalibrator):
    """Write per-sample error analysis to CSV for plotting."""
    import csv

    with open(self.error_file, 'w', newline='') as f:
      writer = csv.writer(f)

      # Header
      writer.writerow(["sample_id", "type", "model_value", "stereo_raw", "stereo_calibrated", "error_raw", "error_calibrated", "confidence", "width_m", "height_m"])

      # Lateral samples (from lanes)
      for i, (model_x, stereo_x, conf) in enumerate(calibrator.lane_samples):
        x_cal = (stereo_x - calibrator.params.lateral_offset) / calibrator.params.lateral_scale
        error_raw = abs(model_x - stereo_x)
        error_cal = abs(model_x - x_cal)
        writer.writerow([i, "lateral", model_x, stereo_x, x_cal, error_raw, error_cal, conf, None, None])

      # Forward samples (from leads): (model_x, model_y, stereo_x, stereo_y, stereo_w, stereo_h, conf)
      for i, sample in enumerate(calibrator.lead_samples):
        model_x, model_y, stereo_x, stereo_y, stereo_w, stereo_h, conf = sample

        # Forward (Y) calibration error
        y_cal = (stereo_y - calibrator.params.forward_offset) / calibrator.params.forward_scale
        error_raw_y = abs(model_y - stereo_y)
        error_cal_y = abs(model_y - y_cal)
        writer.writerow([i, "forward", model_y, stereo_y, y_cal, error_raw_y, error_cal_y, conf, stereo_w, stereo_h])

        # Lateral (X) calibration error from lead position
        x_cal = (stereo_x - calibrator.params.lateral_offset) / calibrator.params.lateral_scale
        error_raw_x = abs(model_x - stereo_x)
        error_cal_x = abs(model_x - x_cal)
        writer.writerow([i, "lateral_lead", model_x, stereo_x, x_cal, error_raw_x, error_cal_x, conf, stereo_w, stereo_h])

  def close(self):
    """Close log files."""
    if self.samples_fd:
      self.samples_fd.close()
