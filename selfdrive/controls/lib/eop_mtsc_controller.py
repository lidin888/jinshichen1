#!/usr/bin/env python3
"""
EnhancedOpenpilot Map Turn Speed Controller (MTSC)

Provides map-based curve speed management using GPS position and OSM road data
to safely reduce speed before entering mapped curves.

Uses Haversine distance calculation and simple physics for deceleration planning.

MAP DATA SOURCE: Requires mapd binary (pfeiferj/openpilot-mapd) running
GPS REQUIREMENT: Requires GPS fix for position data

Integration: Called from longitudinal_planner.py to limit speed on mapped curves

Complements VTSC:
- VTSC: Vision-based, always available, shorter lookahead (~2-3s)
- MTSC: Map-based, GPS-dependent, longer lookahead (~500m)
"""

import json
import math
from typing import Optional, Tuple, List, Dict

from openpilot.common.params import Params
from openpilot.common.swaglog import cloudlog


class EopMtscController:
  """
  Map Turn Speed Controller - Minimal implementation using GPS + OSM data

  Calculates safe speed limits based on upcoming curves from map data.
  """

  # Physics constants
  TARGET_LAT_A_DEFAULT = 1.9      # m/s² target lateral acceleration (matches VTSC)
  SAFETY_MARGIN = 2.0             # m/s safety reduction
  MIN_SPEED = 5.0                 # m/s minimum safe speed
  MAX_LOOKAHEAD = 500.0           # m maximum distance to consider curves
  TARGET_DECEL = -1.5             # m/s² deceleration for distance calculation
  DECEL_SAFETY_FACTOR = 1.2       # 20% extra distance for safety

  # Earth constants for GPS distance calculation
  EARTH_RADIUS = 6373000.0        # m approximate earth radius
  TO_RADIANS = math.pi / 180.0

  def __init__(self, params: Params = None):
    self.params = params or Params()
    self.mem_params = Params("/dev/shm/params")  # For real-time GPS/map data

    # Core parameters
    self.enabled = False
    self.target_lat_a = self.TARGET_LAT_A_DEFAULT

    # State tracking
    self.current_safe_speed = 0.0
    self.last_gps_position = None
    self.last_target_velocities = []

    # Parameter refresh (every 5 seconds)
    self.last_param_refresh = 0.0
    self.PARAM_REFRESH_S = 5.0

    cloudlog.info("EOP MTSC Controller initialized")

  def update(self, v_ego: float, a_ego: float, t_since_boot: float) -> Optional[float]:
    """
    Calculate safe speed limit based on map data.

    Args:
      v_ego: Current vehicle speed (m/s)
      a_ego: Current vehicle acceleration (m/s²)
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

    # Minimum speed to engage (avoid low-speed parking lot)
    if v_ego < 3.0:
      return None

    # Get GPS position
    gps_position = self._get_gps_position()
    if gps_position is None:
      return None

    # Get map curve data
    target_velocities = self._get_target_velocities()
    if not target_velocities:
      return None

    # Calculate safe speed for upcoming curves
    safe_speed = self._calculate_safe_speed_for_curves(
      gps_position, target_velocities, v_ego, a_ego
    )

    return safe_speed

  def _get_gps_position(self) -> Optional[Tuple[float, float]]:
    """
    Read GPS position from params.

    Returns:
      (latitude, longitude) tuple or None if unavailable
    """
    try:
      json_str = self.mem_params.get("LastGPSPosition", encoding='utf-8')
      if not json_str:
        return None

      data = json.loads(json_str)
      lat = data.get("latitude")
      lon = data.get("longitude")

      if lat is None or lon is None:
        return None

      # Validate coordinates
      if not (-90 <= lat <= 90) or not (-180 <= lon <= 180):
        cloudlog.warning(f"MTSC: Invalid GPS coordinates: {lat}, {lon}")
        return None

      self.last_gps_position = (lat, lon)
      return (lat, lon)

    except (json.JSONDecodeError, KeyError, TypeError) as e:
      cloudlog.debug(f"MTSC: GPS position parse error: {e}")
      return None

  def _get_target_velocities(self) -> List[Dict]:
    """
    Read map curve data from params.

    Returns:
      List of curve dictionaries: [{"latitude": float, "longitude": float, "velocity": float}, ...]
    """
    try:
      json_str = self.mem_params.get("MapTargetVelocities", encoding='utf-8')
      if not json_str:
        return []

      velocities = json.loads(json_str)
      if not isinstance(velocities, list):
        return []

      # Validate structure
      valid_velocities = []
      for v in velocities:
        if isinstance(v, dict) and all(k in v for k in ("latitude", "longitude", "velocity")):
          valid_velocities.append(v)

      self.last_target_velocities = valid_velocities
      return valid_velocities

    except (json.JSONDecodeError, TypeError) as e:
      cloudlog.debug(f"MTSC: Map data parse error: {e}")
      return []

  def _calculate_distance(self, lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """
    Calculate distance between two GPS coordinates using Haversine formula.

    Args:
      lat1, lon1: Start coordinates (degrees)
      lat2, lon2: End coordinates (degrees)

    Returns:
      Distance in meters
    """
    try:
      # Convert to radians
      lat1_rad = lat1 * self.TO_RADIANS
      lon1_rad = lon1 * self.TO_RADIANS
      lat2_rad = lat2 * self.TO_RADIANS
      lon2_rad = lon2 * self.TO_RADIANS

      # Haversine formula
      dlat = lat2_rad - lat1_rad
      dlon = lon2_rad - lon1_rad
      a = math.sin(dlat/2)**2 + math.cos(lat1_rad) * math.cos(lat2_rad) * math.sin(dlon/2)**2
      c = 2 * math.asin(math.sqrt(a))

      return self.EARTH_RADIUS * c  # meters

    except (ValueError, OverflowError) as e:
      cloudlog.warning(f"MTSC: Distance calculation error: {e}")
      return float('inf')

  def _calculate_decel_distance(self, v_current: float, v_target: float, a_current: float) -> float:
    """
    Calculate distance needed to decelerate safely from v_current to v_target.

    Uses simple physics: v² = u² + 2as → s = (v² - u²) / 2a

    Args:
      v_current: Current speed (m/s)
      v_target: Target speed (m/s)
      a_current: Current acceleration (m/s²) - unused but kept for API consistency

    Returns:
      Distance required (m)
    """
    if v_target >= v_current:
      return 0.0

    try:
      # Use conservative deceleration
      # v² = u² + 2as → s = (v² - u²) / 2a
      distance = (v_target**2 - v_current**2) / (2 * self.TARGET_DECEL)

      # Add safety margin (20% longer distance)
      distance *= self.DECEL_SAFETY_FACTOR

      return max(0.0, distance)

    except (ValueError, ZeroDivisionError):
      return 0.0

  def _calculate_safe_speed_for_curves(
    self,
    gps_pos: Tuple[float, float],
    target_velocities: List[Dict],
    v_ego: float,
    a_ego: float
  ) -> Optional[float]:
    """
    Find minimum safe speed for upcoming curves within lookahead distance.

    Args:
      gps_pos: Current (latitude, longitude)
      target_velocities: List of curve data from map
      v_ego: Current vehicle speed (m/s)
      a_ego: Current vehicle acceleration (m/s²)

    Returns:
      Safe speed limit (m/s) or None if no limiting curves found
    """
    lat, lon = gps_pos
    min_safe_speed = None

    for curve in target_velocities:
      try:
        curve_lat = float(curve["latitude"])
        curve_lon = float(curve["longitude"])
        curve_v = float(curve["velocity"])

        # Only consider curves slower than current speed
        if curve_v >= v_ego:
          continue

        # Calculate distance to curve
        distance = self._calculate_distance(lat, lon, curve_lat, curve_lon)

        # Skip curves too far ahead
        if distance > self.MAX_LOOKAHEAD:
          continue

        # Calculate required deceleration distance
        decel_distance = self._calculate_decel_distance(v_ego, curve_v, a_ego)

        # If we need to start slowing now
        if distance <= decel_distance:
          if min_safe_speed is None or curve_v < min_safe_speed:
            min_safe_speed = curve_v
            cloudlog.debug(f"MTSC: Curve at {distance:.1f}m requires {curve_v:.1f} m/s")

      except (KeyError, ValueError, TypeError) as e:
        cloudlog.debug(f"MTSC: Curve data error: {e}")
        continue

    # Apply safety margin
    if min_safe_speed is not None:
      min_safe_speed = min_safe_speed - self.SAFETY_MARGIN
      min_safe_speed = max(min_safe_speed, self.MIN_SPEED)
      self.current_safe_speed = min_safe_speed

    return min_safe_speed

  def _refresh_params(self):
    """Refresh parameters from persistent storage"""
    self.enabled = self.params.get_bool("eop_mtsc_enabled")

    # Read target lateral acceleration (with bounds checking)
    try:
      lat_a_str = self.params.get("eop_mtsc_target_lat_accel", encoding='utf-8')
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
      'safe_speed_ms': round(self.current_safe_speed, 2),
      'safe_speed_kph': round(self.current_safe_speed * 3.6, 2),
      'target_lat_accel': self.target_lat_a,
      'gps_available': self.last_gps_position is not None,
      'map_curves': len(self.last_target_velocities),
    }
