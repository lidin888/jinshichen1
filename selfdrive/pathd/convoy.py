from __future__ import annotations

import time
from copy import deepcopy
from typing import Any, Dict, Optional


class EOPConvoyController:
  """
  Lightweight convoy state adapter for pathd.

  This controller mirrors the interface of `EOPNOOController` so pathd can
  evaluate convoy vs. navigation overlays uniformly. It does not synthesize
  trajectories yet; instead it tracks activation state and exposes whether NOO
  should be suppressed.
  """

  STATE_TIMEOUT_S = 1.5

  VALID_LANE_CHANGE_HINTS = {'none', 'followLeft', 'followRight', 'abort'}

  def __init__(self) -> None:
    self._state: Dict[str, Any] = {}
    self._last_update: float = 0.0
    self._pending_lane_change_hint: str = 'none'
    self._reset_state()

  def _reset_state(self) -> None:
    self._state.update({
      'active': False,
      'status': 'inactive',
      'lead_distance': None,
      'lead_velocity': None,
      'time_since_seen': None,
      'should_suppress_noo': False,
      'lane_change_hint': 'none',
    })
    self._pending_lane_change_hint = 'none'

  @staticmethod
  def _status_to_string(status: Any) -> str:
    if status is None:
      return 'inactive'

    # cereal enums expose a get descriptor that returns the enum name
    get_method = getattr(status, 'get', None)
    if callable(get_method):
      try:
        return str(get_method())
      except Exception:
        pass

    # raw integers map to enum indices; treat non-zero as active/hold
    if isinstance(status, int):
      if status == 0:
        return 'inactive'
      if status == 1:
        return 'arming'
      if status == 2:
        return 'tracking'
      if status == 3:
        return 'hold'
      if status == 4:
        return 'fallback'
      return f'unknown_{status}'

    return str(status)

  def update_from_controls_state(self, controls_state: Any) -> None:
    """
    Consume the convoy state published by controlsd. Compatible with future
    schema changes; gracefully degrades when convoy is absent.
    """
    convoy_state = getattr(controls_state, 'convoyState', None)
    if convoy_state is None:
      # No convoy state available (feature disabled or schema not yet present).
      return

    self._last_update = time.monotonic()

    status_str = self._status_to_string(getattr(convoy_state, 'status', None))
    lead_distance = getattr(convoy_state, 'targetDistance', None)
    lead_velocity = getattr(convoy_state, 'leadVelocity', None)
    time_since_seen = getattr(convoy_state, 'timeSinceLeadSeen', None)

    active = status_str in {'tracking', 'hold'}
    suppress = active or status_str == 'arming'

    lane_hint = self._normalize_lane_change_hint(getattr(convoy_state, 'laneChangeHint', None))

    self._state.update({
      'active': active,
      'status': status_str,
      'lead_distance': lead_distance,
      'lead_velocity': lead_velocity,
      'time_since_seen': time_since_seen,
      'should_suppress_noo': suppress,
      'lane_change_hint': lane_hint if lane_hint is not None else self._state.get('lane_change_hint', 'none'),
    })

  def _normalize_lane_change_hint(self, hint: Any) -> Optional[str]:
    if hint is None:
      return None
    if isinstance(hint, bytes):
      hint = hint.decode('utf-8', errors='ignore')
    if isinstance(hint, str):
      normalized = hint.strip()
      if normalized in self.VALID_LANE_CHANGE_HINTS:
        return normalized
    if isinstance(hint, int):
      # Map simple enums 0..3 onto the hint set.
      mapping = {
        0: 'none',
        1: 'followLeft',
        2: 'followRight',
        3: 'abort',
      }
      return mapping.get(hint)
    return None

  def tick(self, current_time: Optional[float] = None) -> None:
    """Mark the state inactive if we stop receiving updates."""
    now = current_time if current_time is not None else time.monotonic()
    if self._last_update <= 0.0:
      return

    if (now - self._last_update) > self.STATE_TIMEOUT_S:
      self._reset_state()
      self._last_update = 0.0

  def is_active(self) -> bool:
    return bool(self._state.get('active', False))

  def should_suppress_noo(self) -> bool:
    return bool(self._state.get('should_suppress_noo', False))

  def set_lane_change_hint(self, hint: str) -> None:
    normalized = self._normalize_lane_change_hint(hint) or 'none'
    self._pending_lane_change_hint = normalized
    self._state['lane_change_hint'] = normalized

  def drain_lane_change_hint(self) -> str:
    hint = self._pending_lane_change_hint
    self._pending_lane_change_hint = 'none'
    self._state['lane_change_hint'] = 'none'
    return hint

  def get_state(self) -> Dict[str, Any]:
    return deepcopy(self._state)
