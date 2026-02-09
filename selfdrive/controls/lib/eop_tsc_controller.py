#!/usr/bin/env python3
"""
EnhancedOpenPilot Turn Speed Controller (TSC)

Unified curve speed management combining:
- Map-based curve detection (GPS + OSM data)
- Vision-based curve detection (modelV2)
- Self-calibrating lateral acceleration learning

Uses intelligent fusion to provide the safest speed limit from all available sources.

CAMERA INDEPENDENCE: ✅ Works on ALL products (EP2 SE, EP2, EP Pro)
- Vision detection: Uses only modelV2 (always available)
- Map detection: Requires GPS fix + mapd binary (optional)
- Self-calibration: Learns from real driving (adaptive)

Integration: Called from longitudinal_planner.py to limit speed on curves
"""

import json
import math
import time
import numpy as np
from enum import Enum, auto
from typing import Optional, Dict, Tuple

from cereal import log
from openpilot.common.params import Params
from openpilot.common.filter_simple import FirstOrderFilter
from openpilot.common.realtime import DT_MDL
from openpilot.common.swaglog import cloudlog


class MapState(Enum):
  DISABLED = auto()
  ENABLED = auto()
  TURNING = auto()
  OVERRIDING = auto()


class EopTscController:
  """
  Turn Speed Controller - Unified map + vision + self-calibration

  Provides safe curve speed limits by intelligently fusing:
  1. Map data (long lookahead, GPS-dependent)
  2. Vision data (always available, shorter lookahead)
  3. Self-learned lateral acceleration (personalized)
  """

  # Physics constants (FrogPilot-compatible)
  TARGET_LAT_A_DEFAULT = 1.9      # m/s² default lateral acceleration
  SAFETY_MARGIN = 2.0             # m/s safety reduction
  MIN_SPEED = 5.0                 # m/s minimum safe speed
  CURVE_THRESHOLD = 0.002         # 1/m minimum curvature to engage
  MIN_VELOCITY = 0.3              # m/s minimum velocity for curvature calc

  # Map-based constants
  MAX_LOOKAHEAD = 500.0           # m maximum distance to consider curves
  TARGET_JERK = -0.6              # m/s³ jerk limit during interventions
  TARGET_ACCEL = -1.2             # m/s² steady-state decel target
  TARGET_OFFSET = 1.0             # s offset (distance = speed * offset)
  NAV_GATE_PARAM = "NavIntentGateState"
  NAV_GATE_STALE_S = 2.0
  MAP_DATA_STALE_S = 5.0
  EARTH_RADIUS = 6373000.0        # m approximate earth radius
  TO_RADIANS = math.pi / 180.0

  # Self-calibration constants (FrogPilot pattern)
  CRUISING_SPEED = 8.0            # m/s minimum speed for training
  PLANNER_TIME = 2.0              # seconds stable before sampling
  CALIBRATION_PROGRESS_THRESHOLD = 10  # samples per curvature bin
  MAX_CURVATURE = 0.1             # 1/m maximum trackable
  MIN_CURVATURE = 0.001           # 1/m minimum trackable
  PERCENTILE = 90                 # Conservative estimate
  ROUNDING_PRECISION = 5          # Decimal places for curvature keys
  STEP = 0.001                    # Curvature bin resolution
  MIN_LATERAL_ACCEL = 0.5         # m/s² minimum to record

  def __init__(self, params: Params = None):
    self.params = params or Params()
    self.mem_params = Params("/dev/shm/params")  # For real-time GPS/map data

    # Feature toggles
    self.enabled = False
    self.use_map = False
    self.use_vision = False
    self.calibrate = False

    # Core parameters
    self.target_lat_a = self.TARGET_LAT_A_DEFAULT

    # Map detection state
    self.map_state = MapState.DISABLED
    self.map_safe_speed = None
    self.last_gps_position = None
    self.last_target_velocities = []
    self.v_target = 0.0
    self.nav_gate_state: Optional[dict] = None
    self.nav_gate_blocked = False
    self.target_lat = 0.0
    self.target_lon = 0.0
    self.next_target_lat = 0.0
    self.next_target_lon = 0.0
    self.prev_target_present = False
    self._last_mapd_raw = ""
    self._last_mapd_time = 0.0
    self._mapd_stale_logged = False

    # Vision detection state
    self.vision_safe_speed = None
    self.current_curvature = 0.0
    self.curvature_filter = FirstOrderFilter(0.0, 0.3, DT_MDL)

    # Self-calibration state
    self.enable_training = False
    self.training_timer = 0.0
    self.curvature_data = {}
    self.lateral_acceleration = self.TARGET_LAT_A_DEFAULT
    self.calibration_progress = 0.0
    self.required_curvatures = [
      str(round(c, self.ROUNDING_PRECISION))
      for c in np.arange(self.MIN_CURVATURE, self.MAX_CURVATURE + self.STEP, self.STEP)
    ]

    # Load persistent calibration data
    self._load_calibration_data()

    # Parameter refresh (every 5 seconds)
    self.last_param_refresh = 0.0
    self.PARAM_REFRESH_S = 5.0

    cloudlog.info(f"EOP TSC Controller initialized: {len(self.curvature_data)} curvature bins, "
                  f"{self.calibration_progress:.1f}% calibrated, "
                  f"lat_accel={self.lateral_acceleration:.2f} m/s²")

  def update(self,
             v_ego: float,
             a_ego: float,
             v_cruise: float,
             long_enabled: bool,
             long_override: bool,
             t_since_boot: float,
             model_v2: log.ModelDataV2,
             gps_location: Optional[Dict] = None) -> Optional[float]:
    """
    Calculate safe speed limit using fusion of map, vision, and calibration.

    Args:
      v_ego: Current vehicle speed (m/s)
      a_ego: Current vehicle acceleration (m/s²)
      v_cruise: Current cruise target (m/s)
      long_enabled: True when longitudinal control is engaged
      long_override: True when driver overrides with pedals
      t_since_boot: Time since boot for parameter refresh
      model_v2: Vision model data
      gps_location: Optional GPS position dict

    Returns:
      Safe speed limit (m/s) or None if no limit needed
    """
    # Refresh parameters periodically
    if t_since_boot - self.last_param_refresh > self.PARAM_REFRESH_S:
      self._refresh_params()
      self.last_param_refresh = t_since_boot

    # Check if enabled
    if not self.enabled:
      return None

    # Update self-calibration (if enabled)
    if self.calibrate:
      self._update_calibration(v_ego, model_v2, tracking_lead=False)

    # Use calibrated lateral acceleration
    self.target_lat_a = self.lateral_acceleration

    # Minimum speed to engage
    if v_ego < 3.0:
      return None

    # Get limits from each source
    map_limit = None
    vision_limit = None

    if self.use_map and gps_location:
      map_limit = self._update_map_detection(v_ego, a_ego, v_cruise, long_enabled, long_override, gps_location)

    if self.use_vision:
      vision_limit = self._update_vision_detection(v_ego, model_v2)

    # Intelligent fusion: use most conservative (safest) limit
    return self._fuse_limits(map_limit, vision_limit)

  def _fuse_limits(self, map_limit: Optional[float], vision_limit: Optional[float]) -> Optional[float]:
    """
    Fuse map and vision limits intelligently.

    Strategy:
    - If both available: use minimum (most conservative)
    - If only one available: use that one
    - If neither available: no limit

    Args:
      map_limit: Speed limit from map detection (or None)
      vision_limit: Speed limit from vision detection (or None)

    Returns:
      Fused speed limit (m/s) or None
    """
    if map_limit is not None and vision_limit is not None:
      # Both sources agree on a limit - use safer one
      return min(map_limit, vision_limit)
    elif map_limit is not None:
      # Only map available
      return map_limit
    elif vision_limit is not None:
      # Only vision available
      return vision_limit
    else:
      # No limits from any source
      return None

  def _update_map_detection(self, v_ego: float, a_ego: float, v_cruise: float,
                            long_enabled: bool, long_override: bool,
                            gps_location: Dict) -> Optional[float]:
    """
    Update map-based curve detection.

    Returns:
      Safe speed limit from map data or None
    """
    self._update_nav_gate_state()

    # Get GPS position
    if not gps_location or 'latitude' not in gps_location or 'longitude' not in gps_location:
      return None

    lat = gps_location['latitude']
    lon = gps_location['longitude']
    self.last_gps_position = (lat, lon)

    # Get map target velocities from mapd
    target_velocities = self._get_map_target_velocities()
    if not target_velocities:
      return None

    # Calculate safe speed for upcoming curves
    safe_speed = self._calculate_safe_speed_for_curves(v_ego, a_ego, target_velocities)

    self.map_safe_speed = safe_speed
    return safe_speed

  def _update_vision_detection(self, v_ego: float, model_v2: log.ModelDataV2) -> Optional[float]:
    """
    Update vision-based curve detection.

    Returns:
      Safe speed limit from vision or None
    """
    # Calculate current curvature from vision
    curvature = self._calculate_curvature(model_v2)
    if curvature is None or curvature < self.CURVE_THRESHOLD:
      self.vision_safe_speed = None
      return None

    # Calculate physics-based safe speed
    safe_speed = self._calculate_safe_speed(curvature)

    # Only return limit if we need to slow down
    if safe_speed < v_ego:
      self.vision_safe_speed = safe_speed
      return safe_speed

    self.vision_safe_speed = None
    return None

  def _update_calibration(self, v_ego: float, model_v2: log.ModelDataV2,
                         tracking_lead: bool = False,
                         left_blinker: bool = False,
                         right_blinker: bool = False) -> None:
    """
    Update self-calibration with new driving data.

    Args:
      v_ego: Current speed (m/s)
      model_v2: Vision model data
      tracking_lead: True if following a lead vehicle
      left_blinker: True if left blinker active
      right_blinker: True if right blinker active
    """
    # Training trigger conditions (FrogPilot pattern)
    self.enable_training = v_ego > self.CRUISING_SPEED
    self.enable_training &= not tracking_lead

    if self.enable_training:
      self.training_timer += DT_MDL

      # Check if stable enough and in curve (no lane change)
      if (self.training_timer >= self.PLANNER_TIME and
          not (left_blinker or right_blinker)):

        # Calculate current curvature and lateral acceleration
        curvature = self._calculate_curvature(model_v2)
        if curvature is not None and curvature >= self.CURVE_THRESHOLD:
          lateral_accel = self._calculate_lateral_acceleration(v_ego, curvature)

          # Only record significant lateral acceleration
          if lateral_accel >= self.MIN_LATERAL_ACCEL:
            self._record_sample(curvature, lateral_accel)

      else:
        self.enable_training = False

    elif self.training_timer >= self.PLANNER_TIME:
      # Save data and update calibration when training session ends
      self._save_calibration_data()
      self.enable_training = False
      self.training_timer = 0.0

    else:
      self.enable_training = False
      self.training_timer = 0.0

  def _calculate_curvature(self, model_v2: log.ModelDataV2) -> Optional[float]:
    """
    Calculate road curvature from vision model.

    Uses: curvature = orientationRate.z / velocity.x

    Returns:
      Current curvature (1/m) or None if invalid
    """
    try:
      if not hasattr(model_v2, 'orientationRate') or not hasattr(model_v2, 'velocity'):
        return None

      yaw_rates = np.array(model_v2.orientationRate.z)
      velocities = np.array(model_v2.velocity.x)

      if len(yaw_rates) < 10 or len(velocities) < 10:
        return None

      # Calculate curvature = yaw_rate / velocity (avoid division by zero)
      valid_mask = velocities > self.MIN_VELOCITY
      if not np.any(valid_mask):
        return None

      # Calculate curvatures for valid points
      curvatures = np.abs(yaw_rates[valid_mask] / velocities[valid_mask])

      # Get maximum curvature (sharpest curve ahead)
      max_curvature = np.amax(curvatures)

      # Apply smoothing filter
      self.curvature_filter.update(max_curvature)
      filtered_curvature = self.curvature_filter.x

      # Safety validation
      if math.isnan(filtered_curvature) or math.isinf(filtered_curvature):
        return None

      # Cap at reasonable maximum
      if filtered_curvature > self.MAX_CURVATURE:
        filtered_curvature = self.MAX_CURVATURE

      self.current_curvature = filtered_curvature
      return filtered_curvature

    except (IndexError, ValueError, ZeroDivisionError) as e:
      cloudlog.debug(f"TSC: Curvature calculation error: {e}")
      return None

  def _calculate_safe_speed(self, curvature: float) -> float:
    """
    Calculate safe speed for given curvature using physics.

    Formula: v = sqrt(lateral_acceleration / curvature) - safety_margin

    Args:
      curvature: Road curvature (1/m)

    Returns:
      Safe speed (m/s)
    """
    if curvature <= 0:
      return 100.0  # No limit

    try:
      # Physics: v = sqrt(a_lat / curvature)
      safe_speed_raw = math.sqrt(self.target_lat_a / curvature)

      # Apply safety margin
      safe_speed = safe_speed_raw - self.SAFETY_MARGIN

      # Never go below minimum speed
      safe_speed = max(safe_speed, self.MIN_SPEED)

      return safe_speed

    except (ValueError, OverflowError):
      return self.MIN_SPEED

  def _calculate_lateral_acceleration(self, v_ego: float, curvature: float) -> float:
    """
    Calculate lateral acceleration from speed and curvature.

    Formula: a_lat = v² * curvature

    Args:
      v_ego: Current speed (m/s)
      curvature: Road curvature (1/m)

    Returns:
      Lateral acceleration (m/s²)
    """
    return v_ego * v_ego * curvature

  def _record_sample(self, curvature: float, lateral_accel: float) -> None:
    """Record a curvature → lateral_accel data point"""
    # Round curvature to bin key
    key = str(round(curvature, self.ROUNDING_PRECISION))

    if key in self.curvature_data:
      # Update running average
      data = self.curvature_data[key]
      average = data["average"]
      count = data["count"]

      self.curvature_data[key] = {
        "average": ((average * count) + lateral_accel) / (count + 1),
        "count": count + 1
      }
    else:
      # New curvature bin
      self.curvature_data[key] = {
        "average": lateral_accel,
        "count": 1
      }

    # Update calibration immediately
    self._update_lateral_acceleration()

  def _update_lateral_acceleration(self) -> None:
    """Update calibrated lateral acceleration using 90th percentile"""
    if self.curvature_data:
      all_samples = [data["average"] for data in self.curvature_data.values()]
      self.lateral_acceleration = float(np.percentile(all_samples, self.PERCENTILE))
    else:
      self.lateral_acceleration = self.TARGET_LAT_A_DEFAULT

    # Store for other processes
    self.params.put_nonblocking("EOPCalibratedLateralAcceleration", str(self.lateral_acceleration))

    # Update progress
    self._update_calibration_progress()

  def _update_calibration_progress(self) -> None:
    """Calculate calibration progress 0-100%"""
    if not self.required_curvatures:
      self.calibration_progress = 0.0
      return

    progress = 0.0
    for key in self.required_curvatures:
      if key in self.curvature_data:
        bin_progress = min(self.curvature_data[key]["count"] / self.CALIBRATION_PROGRESS_THRESHOLD, 1.0)
        progress += bin_progress

    self.calibration_progress = (progress / len(self.required_curvatures)) * 100.0
    self.params.put_nonblocking("EOPCalibrationProgress", str(self.calibration_progress))

  def _load_calibration_data(self) -> None:
    """Load calibration data from persistent storage"""
    try:
      # Load curvature data (JSON)
      data_bytes = self.params.get("EOPCurvatureData")
      if data_bytes:
        data_str = data_bytes.decode('utf-8') if isinstance(data_bytes, bytes) else data_bytes
        self.curvature_data = json.loads(data_str)
      else:
        self.curvature_data = {}

      # Load calibrated lateral acceleration
      lat_accel_bytes = self.params.get("EOPCalibratedLateralAcceleration")
      if lat_accel_bytes:
        lat_accel_str = lat_accel_bytes.decode('utf-8') if isinstance(lat_accel_bytes, bytes) else lat_accel_bytes
        self.lateral_acceleration = float(lat_accel_str)
      else:
        self.lateral_acceleration = self.TARGET_LAT_A_DEFAULT

      # Load calibration progress
      progress_bytes = self.params.get("EOPCalibrationProgress")
      if progress_bytes:
        progress_str = progress_bytes.decode('utf-8') if isinstance(progress_bytes, bytes) else progress_bytes
        self.calibration_progress = float(progress_str)
      else:
        self.calibration_progress = 0.0

      # Validate loaded data
      if not isinstance(self.curvature_data, dict):
        cloudlog.warning("TSC: Invalid curvature data format, resetting")
        self.curvature_data = {}

    except (json.JSONDecodeError, ValueError, TypeError) as e:
      cloudlog.warning(f"TSC: Failed to load calibration data: {e}, using defaults")
      self.curvature_data = {}
      self.lateral_acceleration = self.TARGET_LAT_A_DEFAULT
      self.calibration_progress = 0.0

  def _save_calibration_data(self) -> None:
    """Save calibration data to persistent storage"""
    try:
      self.params.put_nonblocking("EOPCurvatureData", json.dumps(self.curvature_data))
    except (TypeError, ValueError) as e:
      cloudlog.warning(f"TSC: Failed to save calibration data: {e}")

  def _get_map_target_velocities(self) -> list:
    """Get target velocities from mapd"""
    try:
      mapd_bytes = self.mem_params.get("MapTargetVelocities")
      if not mapd_bytes:
        return []

      mapd_str = mapd_bytes.decode('utf-8') if isinstance(mapd_bytes, bytes) else mapd_bytes

      # Check if data changed
      if mapd_str == self._last_mapd_raw:
        # Same data - check staleness
        if time.monotonic() - self._last_mapd_time > self.MAP_DATA_STALE_S:
          if not self._mapd_stale_logged:
            cloudlog.debug("TSC: Map data stale")
            self._mapd_stale_logged = True
          return []
        return self.last_target_velocities

      # New data
      self._last_mapd_raw = mapd_str
      self._last_mapd_time = time.monotonic()
      self._mapd_stale_logged = False

      target_velocities = json.loads(mapd_str)
      self.last_target_velocities = target_velocities
      return target_velocities

    except (json.JSONDecodeError, ValueError, TypeError) as e:
      cloudlog.debug(f"TSC: Failed to parse map data: {e}")
      return []

  def _calculate_safe_speed_for_curves(self, v_ego: float, a_ego: float, target_velocities: list) -> Optional[float]:
    """Calculate safe speed for upcoming map curves"""
    if not target_velocities:
      return None

    # Find minimum safe speed within lookahead
    min_safe_speed = None
    for target in target_velocities:
      if 'speed' in target and 'distance' in target:
        speed = target['speed']
        distance = target['distance']

        if distance > self.MAX_LOOKAHEAD:
          continue

        if min_safe_speed is None or speed < min_safe_speed:
          min_safe_speed = speed

    return min_safe_speed

  def _update_nav_gate_state(self) -> None:
    """Update navigation gate state"""
    try:
      gate_bytes = self.mem_params.get(self.NAV_GATE_PARAM)
      if gate_bytes:
        gate_str = gate_bytes.decode('utf-8') if isinstance(gate_bytes, bytes) else gate_bytes
        self.nav_gate_state = json.loads(gate_str)
      else:
        self.nav_gate_state = None
    except (json.JSONDecodeError, ValueError, TypeError):
      self.nav_gate_state = None

  def _refresh_params(self) -> None:
    """Refresh parameters from persistent storage"""
    self.enabled = self.params.get_bool("EOPTSCEnabled")
    self.use_map = self.params.get_bool("EOPTSCUseMap")
    self.use_vision = self.params.get_bool("EOPTSCUseVision")
    self.calibrate = self.params.get_bool("EOPTSCCalibrate")

  def reset_calibration(self) -> None:
    """Reset all calibration data"""
    self.curvature_data = {}
    self.lateral_acceleration = self.TARGET_LAT_A_DEFAULT
    self.calibration_progress = 0.0
    self._save_calibration_data()
    cloudlog.info("TSC: Calibration data reset")

  def get_state(self) -> Dict:
    """Get current controller state for debugging/UI"""
    return {
      'enabled': self.enabled,
      'use_map': self.use_map,
      'use_vision': self.use_vision,
      'calibrate': self.calibrate,
      'map_safe_speed': self.map_safe_speed,
      'vision_safe_speed': self.vision_safe_speed,
      'current_curvature': round(self.current_curvature, 6),
      'calibrated_lat_accel': round(self.lateral_acceleration, 2),
      'calibration_progress': round(self.calibration_progress, 1),
      'num_bins': len(self.curvature_data),
      'total_samples': sum(data['count'] for data in self.curvature_data.values()),
      'training': self.enable_training,
    }
