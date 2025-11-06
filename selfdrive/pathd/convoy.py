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

  def __init__(self) -> None:
    self._state: Dict[str, Any] = {}
    self._last_update: float = 0.0
    self._reset_state()

  def _reset_state(self) -> None:
    self._state.update({
      'active': False,
      'status': 'inactive',
      'lead_distance': None,
      'lead_velocity': None,
      'time_since_seen': None,
      'should_suppress_noo': False,
    })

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

    self._state.update({
      'active': active,
      'status': status_str,
      'lead_distance': lead_distance,
      'lead_velocity': lead_velocity,
      'time_since_seen': time_since_seen,
      'should_suppress_noo': suppress,
    })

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

  def get_state(self) -> Dict[str, Any]:
    return deepcopy(self._state)
