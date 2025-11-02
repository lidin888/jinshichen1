#!/usr/bin/env python3
"""
EnhancedOpenpilot Vision Turn Speed Controller (VTSC)

Provides vision-based curve speed management using real-time model predictions
to safely reduce speed before entering curves.

Based on FrogPilot's proven curvature-based speed control with physics:
  v_safe = sqrt(lateral_acceleration / curvature) - safety_margin

CAMERA INDEPENDENCE: ✅ Works on ALL products (EOP2 SE, EOP2, EOP Pro)
- Uses only modelV2 (position, velocity, orientationRate)
- No stereo/multi-camera dependencies
- Zero map data requirements

Integration: Called from longitudinal_planner.py to limit speed on curves
"""

import math
import numpy as np
from typing import Optional

from cereal import log
from openpilot.common.params import Params
from openpilot.common.filter_simple import FirstOrderFilter
from openpilot.common.realtime import DT_MDL
from openpilot.common.swaglog import cloudlog


class EopVtscController:
  """
  Vision Turn Speed Controller - Minimal FrogPilot-style implementation

  Calculates safe speed limits based on predicted road curvature from vision model.
  """

  # Physics constants (FrogPilot-compatible)
  TARGET_LAT_A_DEFAULT = 1.9      # m/s² target lateral acceleration
  SAFETY_MARGIN = 2.0             # m/s safety reduction (FrogPilot standard)
  MIN_SPEED = 5.0                 # m/s minimum safe speed
  CURVE_THRESHOLD = 0.002         # 1/m minimum curvature to engage
  MIN_VELOCITY = 0.3              # m/s minimum velocity for curvature calc

  def __init__(self, params: Params = None):
    self.params = params or Params()

    # Core parameters
    self.enabled = False
    self.target_lat_a = self.TARGET_LAT_A_DEFAULT

    # State tracking
    self.current_curvature = 0.0
    self.current_safe_speed = 0.0

    # Smoothing filter for curvature (reduce jitter)
    self.curvature_filter = FirstOrderFilter(0.0, 0.3, DT_MDL)

    # Parameter refresh (every 5 seconds)
    self.last_param_refresh = 0.0
    self.PARAM_REFRESH_S = 5.0

    cloudlog.info("EOP VTSC Controller initialized")

  def update(self, model_v2: log.ModelDataV2, v_ego: float, t_since_boot: float) -> Optional[float]:
    """
    Calculate safe speed limit based on vision model curvature.

    Args:
      model_v2: Vision model data with orientationRate and velocity
      v_ego: Current vehicle speed (m/s)
      t_since_boot: Time since boot for parameter refresh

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

    # Minimum speed to engage (avoid low-speed parking lot curves)
    if v_ego < 3.0:
      return None

    # Calculate current curvature from vision
    curvature = self._calculate_curvature(model_v2)
    if curvature is None or curvature < self.CURVE_THRESHOLD:
      return None

    # Calculate physics-based safe speed
    safe_speed = self._calculate_safe_speed(curvature)

    # Only return limit if we need to slow down
    if safe_speed < v_ego:
      return safe_speed

    return None

  def _calculate_curvature(self, model_v2: log.ModelDataV2) -> Optional[float]:
    """
    Calculate road curvature from vision model trajectory.

    Uses FrogPilot method: curvature = orientationRate.z / velocity.x

    Returns:
      Maximum curvature in prediction horizon or None if invalid
    """
    try:
      # Validate model data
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
        cloudlog.warning("VTSC: Invalid curvature calculation")
        return None

      # Cap at reasonable maximum (safety)
      if filtered_curvature > 0.5:
        cloudlog.warning(f"VTSC: Extreme curvature {filtered_curvature:.4f}, capping")
        filtered_curvature = 0.5

      self.current_curvature = filtered_curvature
      return filtered_curvature

    except (IndexError, ValueError, ZeroDivisionError) as e:
      cloudlog.debug(f"VTSC: Curvature calculation error: {e}")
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

      # Apply safety margin (FrogPilot standard: -2.0 m/s)
      safe_speed = safe_speed_raw - self.SAFETY_MARGIN

      # Never go below minimum speed
      safe_speed = max(safe_speed, self.MIN_SPEED)

      self.current_safe_speed = safe_speed
      return safe_speed

    except (ValueError, OverflowError):
      return self.MIN_SPEED

  def _refresh_params(self):
    """Refresh parameters from persistent storage"""
    self.enabled = self.params.get_bool("eop_vtsc_enabled")

    # Read target lateral acceleration (with bounds checking)
    try:
      lat_a_str = self.params.get("eop_vtsc_target_lat_accel", encoding='utf-8')
      if lat_a_str:
        self.target_lat_a = float(lat_a_str)
        # Safety bounds: 0.5 - 3.0 m/s²
        self.target_lat_a = max(0.5, min(3.0, self.target_lat_a))
      else:
        self.target_lat_a = self.TARGET_LAT_A_DEFAULT
    except (ValueError, TypeError):
      self.target_lat_a = self.TARGET_LAT_A_DEFAULT

  def get_state(self) -> dict:
    """Get current controller state for debugging/UI"""
    return {
      'enabled': self.enabled,
      'curvature': round(self.current_curvature, 6),
      'safe_speed_ms': round(self.current_safe_speed, 2),
      'safe_speed_kph': round(self.current_safe_speed * 3.6, 2),
      'target_lat_accel': self.target_lat_a,
    }
