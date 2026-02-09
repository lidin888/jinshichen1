from __future__ import annotations

import math
import time
from dataclasses import dataclass
from enum import Enum
from typing import Iterable, Optional, Sequence, Literal

from cereal import car, log
from openpilot.common.swaglog import cloudlog
from selfdrive.pathd.lane_change import evaluate_lane_change_gate


class ConvoyState(Enum):
  INACTIVE = "inactive"
  ARMING = "arming"
  TRACKING = "tracking"
  HOLD = "hold"


CONVOY_BUTTON_TYPES = {
  car.CarState.ButtonEvent.Type.convoy,
  car.CarState.ButtonEvent.Type.altButton2,  # fallback for ports without explicit convoy button mapping
}

LANE_CHANGE_THRESHOLD = 1.8
LANE_CHANGE_RELEASE = 1.2
MAX_LATERAL_OFFSET = 3.5
OFFSET_RATE = 0.45  # m/s
HOLD_TIMEOUT_S = 1.5
ARMING_TIMEOUT_S = 1.0
PARAM_REFRESH_S = 5.0

LEAD_MAX_DISTANCE = 60.0
LEAD_MIN_DISTANCE = 4.0
LEAD_MAX_LATERAL = 4.0
LEAD_MIN_PROB = 0.45
MIN_CONVOY_SPEED = 1.0  # m/s
DRIVER_TORQUE_CANCEL = 1.5  # Nm, approximate


@dataclass
class ConvoyCommand:
  active: bool
  offset: float
  lane_change_hint: str
  requires_signal: bool
  signal_confirmed: bool
  requires_torque: bool
  torque_confirmed: bool
  blocked: bool
  lead_distance: Optional[float]
  lead_track_id: Optional[int]
  status: str
  confidence: float
  # Note: suppressed_noo removed (NOO feature removed 2025-11-09)


@dataclass
class SafetyBoundary:
  """
  Lateral safety boundaries for convoy offset constraint.

  Constrains convoy following to stay within safe lateral limits based on:
  - Lane lines (when available, higher precision)
  - Drivable area edges (fallback for roads without lane markings)
  - Conservative defaults (when no data available)

  Attributes:
    left_limit: Maximum safe left offset in meters (positive)
    right_limit: Maximum safe right offset in meters (negative)
    source: Data source used for boundary detection
    confidence: Confidence in boundary detection (0.0 - 1.0)
  """
  left_limit: float   # meters, positive
  right_limit: float  # meters, negative
  source: Literal['lane_lines', 'drivable_area', 'default']
  confidence: float   # 0.0 - 1.0


def compute_safety_boundaries(ground_objects: Optional[log.GroundObjects],
                              log_interval_s: float = 5.0,
                              last_log_time: list = [0.0]) -> SafetyBoundary:
  """
  Compute safe lateral boundaries for convoy offset from groundd road geometry.

  Priority:
  1. Lane lines (groundObjects.roadGeometry.laneLines) - most precise
  2. Drivable area (groundObjects.roadGeometry.roadEdges) - fallback
  3. Conservative defaults - last resort

  Args:
    ground_objects: GroundObjects message from groundd with roadGeometry
    log_interval_s: Minimum seconds between log messages (default 5s)
    last_log_time: Mutable list holding last log timestamp (default [0.0])

  Returns:
    SafetyBoundary with left/right limits and metadata
  """
  now = time.monotonic()
  should_log = (now - last_log_time[0]) >= log_interval_s

  # Try lane lines first (higher precision, higher confidence)
  if ground_objects and hasattr(ground_objects, 'roadGeometry'):
    road_geom = ground_objects.roadGeometry

    # Mode 1: Try lane lines (from lined integrated in groundd)
    if hasattr(road_geom, 'laneLines') and road_geom.laneLines:
      lane_boundaries = _extract_lane_boundaries(road_geom)
      if lane_boundaries is not None:
        if should_log:
          cloudlog.info(f"convoy_safety: Using lane lines, confidence={lane_boundaries.confidence:.2f}, "
                       f"limits=[{lane_boundaries.right_limit:.2f}, {lane_boundaries.left_limit:.2f}]")
          last_log_time[0] = now
        return lane_boundaries

    # Mode 2: Fallback to drivable area from PP-LiteSeg
    if hasattr(road_geom, 'roadEdges') and road_geom.roadEdges:
      drivable_boundaries = _extract_drivable_boundaries(road_geom)
      if drivable_boundaries is not None:
        if should_log:
          cloudlog.info(f"convoy_safety: Using drivable area, confidence={drivable_boundaries.confidence:.2f}, "
                       f"limits=[{drivable_boundaries.right_limit:.2f}, {drivable_boundaries.left_limit:.2f}]")
          last_log_time[0] = now
        return drivable_boundaries

  # Conservative fallback (no data available)
  if should_log:
    cloudlog.warning("convoy_safety: No road geometry available, using conservative defaults (±1.5m)")
    last_log_time[0] = now

  return SafetyBoundary(
    left_limit=1.5,
    right_limit=-1.5,
    source='default',
    confidence=0.3
  )


def _extract_lane_boundaries(road_geom: log.GroundObjects.RoadGeometry) -> Optional[SafetyBoundary]:
  """
  Extract safe boundaries from lane line detections.

  groundd provides ALL detected lanes sorted left-to-right (like modelV2):
  - 2 lanes: [ego_left, ego_right]
  - 3 lanes: [left_left, ego_left, ego_right] OR [ego_left, ego_right, right_right]
  - 4 lanes: [left_left, ego_left, ego_right, right_right]

  This function identifies the ego lane (closest to vehicle center) and uses those boundaries.

  Returns None if lane lines not detected or invalid.
  """
  LANE_MARGIN = 0.3  # Stay 0.3m inside lane boundaries
  MIN_CONFIDENCE = 0.4  # Minimum confidence to use lane lines

  try:
    num_lanes = len(road_geom.laneLines)
    if num_lanes < 2:
      return None

    # Identify ego lane boundaries based on number of detected lanes
    if num_lanes == 2:
      # [ego_left, ego_right]
      left_idx, right_idx = 0, 1
    elif num_lanes == 3:
      # Could be [left_left, ego_left, ego_right] OR [ego_left, ego_right, right_right]
      # Heuristic: Ego lane has smallest absolute lateral offsets (closest to center)
      # Check which pair of adjacent lanes is closest to vehicle center (x=0)
      avg_0_1 = (abs(road_geom.laneLines[0].x[10]) + abs(road_geom.laneLines[1].x[10])) / 2.0
      avg_1_2 = (abs(road_geom.laneLines[1].x[10]) + abs(road_geom.laneLines[2].x[10])) / 2.0
      if avg_0_1 < avg_1_2:
        left_idx, right_idx = 0, 1  # [ego_left, ego_right, right_right]
      else:
        left_idx, right_idx = 1, 2  # [left_left, ego_left, ego_right]
    else:  # num_lanes >= 4
      # [left_left, ego_left, ego_right, right_right, ...]
      # Ego lane is always the center two lanes
      left_idx = num_lanes // 2 - 1
      right_idx = num_lanes // 2

    left_line = road_geom.laneLines[left_idx]
    right_line = road_geom.laneLines[right_idx]

    # Get lane position at ~10m ahead (reasonable look-ahead for convoy)
    if not (left_line and hasattr(left_line, 'x') and len(left_line.x) > 10):
      return None
    if not (right_line and hasattr(right_line, 'x') and len(right_line.x) > 10):
      return None

    left_x = left_line.x[10]
    right_x = right_line.x[10]

    if not (math.isfinite(left_x) and math.isfinite(right_x)):
      return None

    # Confidence from lane line probability
    if hasattr(road_geom, 'laneLineConfidence') and len(road_geom.laneLineConfidence) > max(left_idx, right_idx):
      left_prob = road_geom.laneLineConfidence[left_idx]
      right_prob = road_geom.laneLineConfidence[right_idx]
      confidence = (left_prob + right_prob) / 2.0
    else:
      confidence = 0.7  # Default confidence if not available

    # Only use if both lines have reasonable confidence
    if confidence < MIN_CONFIDENCE:
      return None

    # Apply safety margins
    left_limit = left_x - LANE_MARGIN
    right_limit = right_x + LANE_MARGIN

    # Sanity check: left should be positive, right should be negative, left > right
    if left_limit <= right_limit:
      return None  # Invalid lane geometry (inverted or zero-width)

    # Sanity check: lane width should be reasonable (1.5m - 6.0m)
    lane_width = left_limit - right_limit
    if lane_width < 1.5 or lane_width > 6.0:
      return None  # Unrealistic lane width

    return SafetyBoundary(
      left_limit=left_limit,
      right_limit=right_limit,
      source='lane_lines',
      confidence=confidence
    )

  except (AttributeError, IndexError, TypeError):
    return None


def _extract_drivable_boundaries(road_geom: log.GroundObjects.RoadGeometry) -> Optional[SafetyBoundary]:
  """
  Extract safe boundaries from PP-LiteSeg drivable area segmentation.

  Finds left/right edges of road surface from segmentation.
  Adds safety margin (0.5m) to stay on drivable surface.

  Returns None if segmentation data invalid or missing.
  """
  DRIVABLE_MARGIN = 0.5  # Stay 0.5m inside drivable area
  MIN_CONFIDENCE = 0.5  # Minimum confidence to use drivable area

  try:
    # roadGeometry.roadEdges: [left, right] boundaries from PP-LiteSeg
    if len(road_geom.roadEdges) < 2:
      return None

    left_edge = road_geom.roadEdges[0]   # Left edge of drivable area
    right_edge = road_geom.roadEdges[1]  # Right edge of drivable area

    # Get edge position at ~10m ahead
    if not (left_edge and hasattr(left_edge, 'x') and len(left_edge.x) > 10):
      return None
    if not (right_edge and hasattr(right_edge, 'x') and len(right_edge.x) > 10):
      return None

    left_x = left_edge.x[10]
    right_x = right_edge.x[10]

    if not (math.isfinite(left_x) and math.isfinite(right_x)):
      return None

    # Confidence from road edge confidence
    confidence = float(getattr(road_geom, 'roadEdgeConfidence', 0.7))

    # Only use if confidence is reasonable
    if confidence < MIN_CONFIDENCE:
      return None

    # Apply safety margins
    left_limit = left_x - DRIVABLE_MARGIN
    right_limit = right_x + DRIVABLE_MARGIN

    # Sanity check: left should be positive, right should be negative, left > right
    if left_limit <= right_limit:
      return None  # Invalid road geometry (inverted or zero-width)

    # Sanity check: drivable width should be reasonable (1.0m - 10.0m for rural roads)
    drivable_width = left_limit - right_limit
    if drivable_width < 1.0 or drivable_width > 10.0:
      return None  # Unrealistic drivable width

    return SafetyBoundary(
      left_limit=left_limit,
      right_limit=right_limit,
      source='drivable_area',
      confidence=confidence
    )

  except (AttributeError, IndexError, TypeError):
    return None


class ConvoyController:
  """
  Manages convoy activation, lead tracking, and lateral offset generation directly within pathd.

  The controller consumes tracked/predicted objects, button events, and basic vehicle state to decide
  when to shadow the current lead vehicle. When active it produces a constant lateral offset (rate-limited)
  that nudges the enhanced trajectory toward the lead's lateral position while signalling lane-change
  intent through `convoyLaneChangeHint`.
  """

  def __init__(self, params=None) -> None:
    self._params = params
    self._feature_enabled = self._read_param()
    self._last_param_refresh = 0.0

    self.state: ConvoyState = ConvoyState.INACTIVE
    self._arming_start = 0.0
    self._last_update = time.monotonic()
    self._last_lead_time = 0.0
    self._lead_track_id: Optional[int] = None
    self._current_offset = 0.0
    self._lane_hint = 'none'
    self._debug_reason = 'idle'
    self._confidence = 0.0

    self._pending_abort_until = 0.0

  def _read_param(self) -> bool:
    try:
      return bool(self._params.get_bool("EOPConvoyEnabled")) if self._params is not None else True
    except Exception:
      return True

  def _refresh_params(self, now: float) -> None:
    if (now - self._last_param_refresh) >= PARAM_REFRESH_S:
      self._feature_enabled = self._read_param()
      self._last_param_refresh = now

  def _reset(self, reason: str, now: float) -> None:
    self.state = ConvoyState.INACTIVE
    self._lead_track_id = None
    self._current_offset = 0.0
    self._lane_hint = 'none'
    self._confidence = 0.0
    self._pending_abort_until = 0.0
    self._debug_reason = reason
    self._last_lead_time = now

  def _can_arm(self, car_state) -> bool:
    if not self._feature_enabled:
      return False
    if car_state is None or not hasattr(car_state, 'cruiseState'):
      return False
    if not car_state.cruiseState.enabled:
      return False
    if getattr(car_state, 'brakePressed', False):
      return False
    if getattr(car_state, 'gasPressed', False):
      return False
    if not math.isfinite(getattr(car_state, 'vEgo', 0.0)) or car_state.vEgo < MIN_CONVOY_SPEED:
      return False
    return True

  def _process_buttons(self, button_events: Sequence, car_state, now: float) -> None:
    if not button_events:
      return
    for event in button_events:
      try:
        btn_type = event.type
        pressed = bool(event.pressed)
      except AttributeError:
        continue
      if btn_type not in CONVOY_BUTTON_TYPES:
        continue

      if pressed:
        continue  # only toggle on release

      if self.state == ConvoyState.INACTIVE:
        if self._can_arm(car_state):
          self.state = ConvoyState.ARMING
          self._arming_start = now
          self._debug_reason = "arming_request"
        else:
          self._debug_reason = "arming_rejected"
      else:
        self._reset("user_cancel", now)

  @staticmethod
  def _is_candidate(obj) -> bool:
    try:
      d_rel = float(obj.dRel)
      y_rel = float(obj.yRel)
      prob = float(obj.prob)
    except (AttributeError, ValueError):
      return False

    if not math.isfinite(d_rel) or not math.isfinite(y_rel) or not math.isfinite(prob):
      return False

    if d_rel < LEAD_MIN_DISTANCE or d_rel > LEAD_MAX_DISTANCE:
      return False
    if abs(y_rel) > LEAD_MAX_LATERAL:
      return False
    if prob < LEAD_MIN_PROB:
      return False
    return True

  def _select_lead(self, tracked_objects: Iterable) -> Optional:
    existing_candidate = None
    best_candidate = None
    best_distance = float('inf')

    for obj in tracked_objects or []:
      if not self._is_candidate(obj):
        continue
      if self._lead_track_id is not None and getattr(obj, 'trackId', None) == self._lead_track_id:
        existing_candidate = obj
        break
      distance = abs(float(obj.dRel))
      if distance < best_distance:
        best_distance = distance
        best_candidate = obj

    return existing_candidate or best_candidate

  def _rate_limit_offset(self, target: float, dt: float) -> None:
    target = max(-MAX_LATERAL_OFFSET, min(MAX_LATERAL_OFFSET, target))
    diff = target - self._current_offset
    max_step = OFFSET_RATE * max(dt, 0.0)
    if abs(diff) <= max_step:
      self._current_offset = target
    else:
      self._current_offset += math.copysign(max_step, diff)

  def _update_lane_hint(self, lead_y: Optional[float], now: float) -> str:
    if lead_y is None:
      if self._lane_hint in ('followLeft', 'followRight'):
        self._lane_hint = 'abort'
        self._pending_abort_until = now + 0.5
      elif self._lane_hint == 'abort' and now > self._pending_abort_until:
        self._lane_hint = 'none'
      return self._lane_hint

    if abs(lead_y) >= LANE_CHANGE_THRESHOLD:
      self._lane_hint = 'followLeft' if lead_y > 0 else 'followRight'
    elif abs(lead_y) <= LANE_CHANGE_RELEASE and abs(self._current_offset) <= LANE_CHANGE_RELEASE:
      self._lane_hint = 'none'
    return self._lane_hint

  def _driver_override(self, car_state) -> bool:
    if car_state is None:
      return False
    if getattr(car_state, 'steeringPressed', False):
      if abs(getattr(car_state, 'steeringTorque', 0.0)) > DRIVER_TORQUE_CANCEL:
        return True
    if getattr(car_state, 'brakePressed', False):
      return True
    if not getattr(car_state.cruiseState, 'enabled', True):
      return True
    return False

  def update(self,
             car_state,
             button_events: Sequence,
             tracked_objects: Sequence,
             dt: float,
             ground_objects: Optional[log.GroundObjects] = None) -> ConvoyCommand:
    now = time.monotonic()
    self._refresh_params(now)

    if not self._feature_enabled:
      self._reset("feature_disabled", now)
      return ConvoyCommand(False, 0.0, 'none',
                           False, False, False, False, False,
                           lead_distance=None, lead_track_id=None,
                           status=self._debug_reason, confidence=0.0)

    self._process_buttons(button_events, car_state, now)

    if self._driver_override(car_state):
      self._reset("driver_override", now)

    self._last_update = now

    if self.state == ConvoyState.ARMING and (now - self._arming_start) > ARMING_TIMEOUT_S:
      self._reset("arming_timeout", now)

    lead_obj = self._select_lead(tracked_objects)
    lead_distance = float(lead_obj.dRel) if lead_obj is not None else None
    lead_y = float(lead_obj.yRel) if lead_obj is not None else None

    if lead_obj is not None:
      self._lead_track_id = getattr(lead_obj, 'trackId', None)
      self._last_lead_time = now
      self._confidence = float(getattr(lead_obj, 'prob', 0.0))
      if self.state in (ConvoyState.ARMING, ConvoyState.HOLD):
        self.state = ConvoyState.TRACKING
        self._debug_reason = "tracking"
    else:
      self._confidence = 0.0
      if self.state == ConvoyState.TRACKING and (now - self._last_lead_time) <= HOLD_TIMEOUT_S:
        self.state = ConvoyState.HOLD
        self._debug_reason = "hold_lead_missing"
      elif self.state == ConvoyState.HOLD and (now - self._last_lead_time) > HOLD_TIMEOUT_S:
        self._reset("lead_lost", now)

    active = self.state in (ConvoyState.TRACKING, ConvoyState.HOLD)

    # SAFETY: Compute lateral boundaries from road geometry
    safety_boundary = compute_safety_boundaries(ground_objects)

    if active:
      tgt = lead_y if lead_y is not None else 0.0

      # CRITICAL: Constrain target offset within safety boundaries
      # This prevents convoy from blindly following lead off-road or into oncoming traffic
      constrained_tgt = max(safety_boundary.right_limit, min(tgt, safety_boundary.left_limit))

      # Log when offset is constrained (safety intervention)
      if constrained_tgt != tgt:
        cloudlog.warning(f"convoy_safety: Offset constrained! target={tgt:.2f}m → {constrained_tgt:.2f}m, "
                        f"source={safety_boundary.source}, limits=[{safety_boundary.right_limit:.2f}, {safety_boundary.left_limit:.2f}]")

      self._rate_limit_offset(constrained_tgt, dt)
    else:
      self._rate_limit_offset(0.0, dt)

    hint = self._update_lane_hint(lead_y, now)

    # Automatically clear abort after hold timeout
    if hint == 'abort' and now > self._pending_abort_until:
      self._lane_hint = 'none'
      hint = self._lane_hint

    status = self.state.value if active else "inactive"

    signal_confirmed = False
    requires_signal = False
    requires_torque = False
    torque_confirmed = False
    gate_safe = True

    if active and hint in ('followLeft', 'followRight'):
      direction = 'left' if hint == 'followLeft' else 'right'
      gate = evaluate_lane_change_gate(
        direction=direction,
        car_state=car_state,
        tracked_objects=tracked_objects,
        predicted_objects=None,
        ego_velocity=getattr(car_state, 'vEgo', 0.0),
      )
      signal_confirmed = gate.signal_confirmed
      torque_confirmed = gate.torque_confirmed
      gate_safe = gate.safe

      # ADAPTIVE GATING: Requirements based on safety boundary source
      if safety_boundary.source == 'lane_lines':
        # Mode 1: Lane lines detected - require turn signal for lane crossing
        crossing_threshold = abs(safety_boundary.left_limit) * 0.8  # 80% of lane width
        crossing_lane = abs(self._current_offset) > crossing_threshold
        requires_signal = crossing_lane or gate.requires_signal
        requires_torque = gate.requires_torque

      elif safety_boundary.source == 'drivable_area':
        # Mode 2: No lane lines - require driver torque for large lateral movements
        # (Driver must actively participate when no clear lane boundaries)
        large_movement = abs(self._current_offset) > 1.0  # > 1m movement
        requires_signal = False  # No lane lines, so no turn signal requirement
        requires_torque = large_movement or gate.requires_torque

      else:  # 'default' - conservative fallback
        # Mode 3: No road geometry data - require both signal AND torque for safety
        requires_signal = True
        requires_torque = True

    offset_allowed = active and gate_safe and not requires_signal and (not requires_torque or torque_confirmed)
    offset = self._current_offset if offset_allowed else 0.0
    blocked = not gate_safe or requires_signal or (requires_torque and not torque_confirmed)

    return ConvoyCommand(
      active=active,
      offset=offset,
      lane_change_hint=hint,
      requires_signal=requires_signal,
      signal_confirmed=signal_confirmed,
      requires_torque=requires_torque,
      torque_confirmed=torque_confirmed,
      blocked=blocked,
      lead_distance=lead_distance,
      lead_track_id=self._lead_track_id,
      status=status,
      confidence=self._confidence,
    )

  def is_active(self) -> bool:
    return self.state in (ConvoyState.TRACKING, ConvoyState.HOLD)
