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
import time
from enum import Enum, auto
from typing import Optional, Tuple, List, Dict

from openpilot.common.params import Params
from openpilot.common.swaglog import cloudlog


class MapState(Enum):
  DISABLED = auto()
  ENABLED = auto()
  TURNING = auto()
  OVERRIDING = auto()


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
  # Sunnypilot/FrogPilot jerk-based ramp defaults
  TARGET_JERK = -0.6              # m/s^3 jerk limit during MTSC interventions
  TARGET_ACCEL = -1.2             # m/s^2 steady-state decel target
  TARGET_OFFSET = 1.0             # s offset (distance = speed * offset)
  NAV_GATE_PARAM = "NavIntentGateState"
  NAV_GATE_STALE_S = 2.0
  MAP_DATA_STALE_S = 5.0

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
    self.v_target = 0.0
    self.v_cruise = 0.0
    self.long_enabled = False
    self.long_override = False
    self.state = MapState.DISABLED
    self.is_enabled = False
    self.is_active = False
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

    # Parameter refresh (every 5 seconds)
    self.last_param_refresh = 0.0
    self.PARAM_REFRESH_S = 5.0

    cloudlog.info("EOP MTSC Controller initialized")

  def update(self,
             v_ego: float,
             a_ego: float,
             v_cruise: float,
             long_enabled: bool,
             long_override: bool,
             t_since_boot: float) -> Optional[float]:
    """
    Calculate safe speed limit based on map data.

    Args:
      v_ego: Current vehicle speed (m/s)
      a_ego: Current vehicle acceleration (m/s²)
      v_cruise: Current cruise target (m/s)
      long_enabled: True when longitudinal control is engaged
      long_override: True when driver overrides with pedals
      t_since_boot: Time since boot for parameter refresh

    Returns:
      Safe speed limit (m/s) or None if no limit needed
    """
    # Refresh parameters periodically
    if t_since_boot - self.last_param_refresh > self.PARAM_REFRESH_S:
      self._refresh_params()
      self.last_param_refresh = t_since_boot

    self._update_nav_gate_state()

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

    previous_target_speed = self.v_target

    # Get map curve data
    target_velocities = self._get_target_velocities()
    safe_speed = None
    if target_velocities:
      # Calculate safe speed for upcoming curves
      safe_speed = self._calculate_safe_speed_for_curves(
        gps_position, target_velocities, v_ego, a_ego
      )
    else:
      self.current_safe_speed = 0.0
      self.prev_target_present = False

    candidate_speed = safe_speed if safe_speed is not None else float('inf')
    if previous_target_speed > 0.0 and previous_target_speed < candidate_speed and not self.prev_target_present:
      self.v_target = 0.0
      self.target_lat = 0.0
      self.target_lon = 0.0

    if safe_speed is not None:
      self.v_target = safe_speed
      self.target_lat = self.next_target_lat
      self.target_lon = self.next_target_lon
    else:
      self.v_target = 0.0
      self.target_lat = 0.0
      self.target_lon = 0.0
    self.v_cruise = v_cruise
    self.long_enabled = long_enabled
    self.long_override = long_override
    self._update_state_machine()

    if self.is_active and self.v_target > 0.0:
      return self.v_target
    return None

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

      now = time.monotonic()
      if json_str == self._last_mapd_raw:
        if now - self._last_mapd_time > self.MAP_DATA_STALE_S:
          if not self._mapd_stale_logged:
            cloudlog.event("mtsc.map_target_velocities_stale", error=True)
            self._mapd_stale_logged = True
          return []
        self._last_mapd_time = now
      else:
        self._last_mapd_raw = json_str
        self._last_mapd_time = now
        if self._mapd_stale_logged:
          cloudlog.info("MTSC: MapTargetVelocities fresh again")
        self._mapd_stale_logged = False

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

  def _update_nav_gate_state(self) -> None:
    """
    Mirror FrogPilot/Sunnypilot behaviour by consuming the shared NavIntentGate param pathd publishes.
    When a nav lane change is active but blocked (missing signal/torque/blind-spot), MTSC stays idle.
    """
    try:
      raw = self.mem_params.get(self.NAV_GATE_PARAM, encoding='utf-8')
    except Exception:
      raw = None

    if not raw:
      self.nav_gate_state = None
      self.nav_gate_blocked = False
      return

    try:
      gate = json.loads(raw)
    except Exception:
      self.nav_gate_state = None
      self.nav_gate_blocked = False
      return

    updated_at = gate.get('updatedAt')
    if isinstance(updated_at, (float, int)):
      if time.time() - float(updated_at) > self.NAV_GATE_STALE_S:
        self.nav_gate_state = None
        self.nav_gate_blocked = False
        return

    self.nav_gate_state = gate
    self.nav_gate_blocked = bool(gate.get('active') and gate.get('blocked'))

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

    # Pre-compute distances to each map point and find the closest one so we don't look behind us
    closest_idx = 0
    closest_dist = float('inf')
    distances: List[float] = []
    for idx, curve in enumerate(target_velocities):
      try:
        curve_lat = float(curve["latitude"])
        curve_lon = float(curve["longitude"])
        distance = self._calculate_distance(lat, lon, curve_lat, curve_lon)
      except (KeyError, ValueError, TypeError):
        distances.append(float('inf'))
        continue

      distances.append(distance)
      if distance < closest_dist:
        closest_dist = distance
        closest_idx = idx

    forward_points = target_velocities[closest_idx:]
    forward_distances = distances[closest_idx:]
    self.prev_target_present = self._target_exists_in_forward(forward_points, v_ego)

    valid_targets: List[Tuple[float, float, float]] = []
    for idx, curve in enumerate(forward_points):
      try:
        curve_lat = float(curve["latitude"])
        curve_lon = float(curve["longitude"])
        curve_v = float(curve["velocity"])
        distance = forward_distances[idx]
      except (KeyError, ValueError, TypeError):
        continue

      if curve_v >= v_ego or math.isinf(distance) or distance > self.MAX_LOOKAHEAD:
        continue

      required_distance = self._required_distance_for_target(curve_v, v_ego, a_ego)
      if math.isinf(required_distance):
        continue

      # Sunnypilot targets reaching the desired velocity slightly early using TARGET_OFFSET
      required_distance += max(curve_v, 0.0) * self.TARGET_OFFSET

      if distance <= required_distance:
        valid_targets.append((curve_v, curve_lat, curve_lon))

    selected_target = None
    if valid_targets:
      selected_target = min(valid_targets, key=lambda x: x[0])
      min_safe_speed = selected_target[0]
      cloudlog.debug(f"MTSC: jerk-based target {min_safe_speed:.1f} m/s")
    else:
      min_safe_speed = None

    # Apply safety margin
    if min_safe_speed is not None:
      min_safe_speed = min_safe_speed - self.SAFETY_MARGIN
      min_safe_speed = max(min_safe_speed, self.MIN_SPEED)
      self.current_safe_speed = min_safe_speed
      self.next_target_lat = selected_target[1] if selected_target else 0.0
      self.next_target_lon = selected_target[2] if selected_target else 0.0
    else:
      self.current_safe_speed = 0.0
      self.next_target_lat = 0.0
      self.next_target_lon = 0.0

    return min_safe_speed

  def _target_exists_in_forward(self, forward_points: List[Dict], v_ego: float) -> bool:
    if self.target_lat == 0.0 and self.target_lon == 0.0:
      return False

    for curve in forward_points:
      try:
        curve_v = float(curve["velocity"])
        if curve_v > v_ego:
          continue
        lat = float(curve["latitude"])
        lon = float(curve["longitude"])
      except (KeyError, ValueError, TypeError):
        continue

      if math.isclose(lat, self.target_lat, abs_tol=1e-5) and math.isclose(lon, self.target_lon, abs_tol=1e-5):
        return True
    return False

  @staticmethod
  def _solve_time_to_velocity(v_target: float, v_ego: float, a_ego: float, jerk: float) -> Optional[float]:
    """
    Solve for time needed to reach target velocity under constant jerk + current acceleration.
    Mirrors Sunnypilot's quadratic solution.
    """
    a = 0.5 * jerk
    b = a_ego
    c = v_ego - v_target
    discriminant = b**2 - 4 * a * c
    if discriminant < 0 or a == 0:
      return None

    sqrt_disc = math.sqrt(discriminant)
    roots = [(-(sqrt_disc + b)) / (2 * a), ((sqrt_disc - b)) / (2 * a)]
    roots = [r for r in roots if r is not None and not isinstance(r, complex) and r > 0]
    if not roots:
      return None
    return min(roots)

  @staticmethod
  def _calculate_velocity_with_jerk(t: float, jerk: float, a_ego: float, v_ego: float) -> float:
    return v_ego + a_ego * t + 0.5 * jerk * (t ** 2)

  @staticmethod
  def _calculate_distance_with_jerk(t: float, jerk: float, a_ego: float, v_ego: float) -> float:
    return t * v_ego + 0.5 * a_ego * (t ** 2) + (jerk / 6.0) * (t ** 3)

  def _required_distance_for_target(self, v_target: float, v_ego: float, a_ego: float) -> float:
    """
    Port of Sunnypilot jerk + accel budgeting. Returns meters needed to reach v_target.
    """
    jerk = self.TARGET_JERK
    accel = self.TARGET_ACCEL

    try:
      accel_delta = (a_ego - accel)
      accel_time = abs(accel_delta / jerk) if jerk != 0 else 0.0
      min_accel_velocity = self._calculate_velocity_with_jerk(accel_time, jerk, a_ego, v_ego)

      distance = 0.0
      if v_target > min_accel_velocity:
        time_to_target = self._solve_time_to_velocity(v_target, v_ego, a_ego, jerk)
        if time_to_target is None:
          return float('inf')
        distance = self._calculate_distance_with_jerk(time_to_target, jerk, a_ego, v_ego)
      else:
        distance = self._calculate_distance_with_jerk(accel_time, jerk, a_ego, v_ego)
        if accel != 0:
          time_at_constant_accel = abs((min_accel_velocity - v_target) / accel)
        else:
          time_at_constant_accel = 0.0
        distance += self._calculate_distance_with_jerk(time_at_constant_accel, 0.0, accel, min_accel_velocity)

      # Keep distances non-negative
      return max(distance, 0.0)
    except Exception as e:
      cloudlog.debug(f"MTSC: distance solve error {e}")
      return float('inf')

  def _should_start_turn(self) -> bool:
    if self.nav_gate_blocked:
      return False
    return self.v_target > 0.0 and self.v_cruise > self.v_target

  def _should_exit_turn(self) -> bool:
    return self.v_target <= 0.0 or self.v_cruise <= self.v_target

  def _update_state_machine(self) -> None:
    if not (self.enabled and self.long_enabled):
      self.state = MapState.DISABLED
    elif self.long_override:
      self.state = MapState.OVERRIDING
    else:
      if self.state == MapState.DISABLED:
        self.state = MapState.ENABLED
      elif self.state == MapState.ENABLED:
        if self._should_start_turn():
          self.state = MapState.TURNING
      elif self.state == MapState.TURNING:
        if self._should_exit_turn():
          self.state = MapState.ENABLED
      elif self.state == MapState.OVERRIDING:
        self.state = MapState.TURNING if self._should_start_turn() else MapState.ENABLED

    self.is_enabled = self.state in (MapState.ENABLED, MapState.TURNING, MapState.OVERRIDING)
    self.is_active = self.state == MapState.TURNING

  def _refresh_params(self):
    """Refresh parameters from persistent storage"""
    self.enabled = self.params.get_bool("EOPMTSCEnabled")

    # Read target lateral acceleration (with bounds checking)
    try:
      lat_a_str = self.params.get("EOPMTSCTargetLatAccel", encoding='utf-8')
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
      'mt_state': self.state.name.lower(),
      'long_enabled': self.long_enabled,
      'long_override': self.long_override,
      'nav_gate_active': bool(self.nav_gate_state and self.nav_gate_state.get('active')),
      'nav_gate_blocked': self.nav_gate_blocked,
      'target_lat': self.target_lat,
      'target_lon': self.target_lon,
    }
