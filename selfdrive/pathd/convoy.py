from __future__ import annotations

import math
import time
from dataclasses import dataclass
from enum import Enum
from typing import Iterable, List, Optional, Sequence

from cereal import car


class ConvoyState(Enum):
  INACTIVE = "inactive"
  ARMING = "arming"
  TRACKING = "tracking"
  HOLD = "hold"
  FALLBACK = "fallback"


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
  suppressed_noo: bool
  requires_signal: bool
  signal_confirmed: bool
  requires_torque: bool
  torque_confirmed: bool
  blocked: bool
  lead_distance: Optional[float]
  lead_track_id: Optional[int]
  status: str
  confidence: float


class EOPConvoyController:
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

  @staticmethod
  def _has_side_data(direction: str, tracked_objects: Sequence) -> bool:
    side_cameras = ['leftFront', 'leftRear'] if direction == 'left' else ['rightFront', 'rightRear']
    for obj in tracked_objects or []:
      sources = getattr(obj, 'cameraSources', None)
      if not sources:
        continue
      if any(cam in sources for cam in side_cameras):
        return True
    return False

  @staticmethod
  def _driver_torque_confirmed(car_state, direction: str) -> bool:
    if car_state is None:
      return False
    if not getattr(car_state, 'steeringPressed', False):
      return False
    torque = getattr(car_state, 'steeringTorque', 0.0)
    return torque > 0.0 if direction == 'left' else torque < 0.0

  def update(self,
             car_state,
             button_events: Sequence,
             tracked_objects: Sequence,
             path_y: Sequence[float],
             dt: float) -> ConvoyCommand:
    now = time.monotonic()
    self._refresh_params(now)

    if not self._feature_enabled:
      self._reset("feature_disabled", now)
      return ConvoyCommand(False, 0.0, 'none', False,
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

    if active:
      tgt = lead_y if lead_y is not None else 0.0
      self._rate_limit_offset(tgt, dt)
    else:
      self._rate_limit_offset(0.0, dt)

    hint = self._update_lane_hint(lead_y, now)
    suppressed_noo = self.state in (ConvoyState.ARMING, ConvoyState.TRACKING, ConvoyState.HOLD)

    # Automatically clear abort after hold timeout
    if hint == 'abort' and now > self._pending_abort_until:
      self._lane_hint = 'none'
      hint = self._lane_hint

    status = self.state.value if active or suppressed_noo else "inactive"
    left_signal = bool(getattr(car_state, 'leftBlinker', False)) if car_state is not None else False
    right_signal = bool(getattr(car_state, 'rightBlinker', False)) if car_state is not None else False
    signal_confirmed = (
      (hint == 'followLeft' and left_signal) or
      (hint == 'followRight' and right_signal)
    )
    requires_signal = active and hint in ('followLeft', 'followRight') and not signal_confirmed

    requires_torque = False
    torque_confirmed = False
    if active and hint in ('followLeft', 'followRight'):
      direction = 'left' if hint == 'followLeft' else 'right'
      if not self._has_side_data(direction, tracked_objects):
        requires_torque = True
      torque_confirmed = self._driver_torque_confirmed(car_state, direction)

    offset_allowed = active and not requires_signal and (not requires_torque or torque_confirmed)
    offset = self._current_offset if offset_allowed else 0.0
    blocked = requires_signal or (requires_torque and not torque_confirmed)

    return ConvoyCommand(
      active=active,
      offset=offset,
      lane_change_hint=hint,
      suppressed_noo=suppressed_noo,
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

  def should_suppress_noo(self) -> bool:
    return self.state in (ConvoyState.ARMING, ConvoyState.TRACKING, ConvoyState.HOLD)

  def is_active(self) -> bool:
    return self.state in (ConvoyState.TRACKING, ConvoyState.HOLD)
