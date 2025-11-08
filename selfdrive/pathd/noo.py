from __future__ import annotations

"""
NOO (Navigation On Openpilot) Controller

DISABLEMENT NOTICE:
==================
This NOO controller has been temporarily disabled for testing purposes.
The source code is fully preserved and will be re-enabled when navigation
functionality is restored.

DISABLED COMPONENTS:
- EOPNOOEnabled parameter (common/params_keys.h)
- NOO UI toggle (selfdrive/ui/qt/offroad/eop_panel.cc)
- Navigation message subscriptions (selfdrive/pathd/pathd.py)
- NOO controller usage in pathd.py
- navd daemon (system/manager/process_config.py)

PRESERVED FUNCTIONALITY:
- All NOO state management logic
- Navigation instruction parsing
- Maneuver detection and interpretation
- Lane change requirement detection
- Navigation availability tracking
- Suppression mechanism for other controllers

TO RE-ENABLE:
1. Uncomment EOPNOOEnabled parameter in common/params_keys.h
2. Uncomment NOO UI toggle in selfdrive/ui/qt/offroad/eop_panel.cc
3. Uncomment navigation subscriptions in selfdrive/pathd/pathd.py
4. Uncomment NOO controller usage in selfdrive/pathd/pathd.py
5. Uncomment navd process in system/manager/process_config.py
"""

import time
from copy import deepcopy
from typing import Any, Dict, Optional

try:
  from openpilot.common.params import Params
except ImportError:
  # Fallback for legacy import paths
  from common.params import Params  # type: ignore

from selfdrive.pathd.intent import NavIntent, parse_nav_instruction

class EOPNOOController:
  """
  Encapsulates Navigation On Openpilot (NOO) state management.

  Responsibilities:
  - Watch the persistent NOO enable flag.
  - Parse navInstruction messages into a structured state dictionary.
  - Track staleness and gracefully mark navigation as unavailable.
  - Expose a suppression hook so other controllers (e.g., convoy) can temporarily disable NOO outputs.
  """

  NAV_STALE_TIMEOUT_S = 1.0

  def __init__(self, params: Optional[Params] = None) -> None:
    self._params = params or Params()
    self._enabled_param_key = "EOPNOOEnabled"
    self._enabled: bool = self._params.get_bool(self._enabled_param_key)
    self._suppressed: bool = False
    self._last_nav_update: float = 0.0
    self._state: Dict[str, Any] = {}
    self._reset_state()

  def _reset_state(self) -> None:
    self._state.update({
      'active': False,
      'navigation_available': False,
      'last_maneuver_distance': 0.0,
      'maneuver_type': None,
      'maneuver_modifier': None,
      'speed_limit': 0.0,
      'distance_remaining': 0.0,
      'time_remaining': 0.0,
      'turn_direction': None,         # 'left', 'right', 'straight', 'slight_left', 'slight_right'
      'requires_lane_change': False,  # True when upcoming maneuver needs lateral shift
      'show_full': False,
      'all_maneuvers': [],
      'nav_intent': None,
      'intent_description': None,
      'intent_severity': 'unknown',
    })

  def refresh_params(self) -> None:
    """Pull the current NOO enable flag from Params."""
    enabled = self._params.get_bool(self._enabled_param_key)
    if enabled != self._enabled:
      self._enabled = enabled
      if not self._enabled:
        self._reset_state()
        self._suppressed = False

  def update_from_nav_instruction(self, nav_instruction: Any) -> None:
    """Consume the latest navInstruction message."""
    self._last_nav_update = time.monotonic()

    if not self._enabled or nav_instruction is None:
      self._state['navigation_available'] = False
      self._state['active'] = False
      return

    intent = parse_nav_instruction(nav_instruction)
    self._state['nav_intent'] = intent.to_dict()
    self._state['intent_description'] = intent.description
    self._state['intent_severity'] = intent.severity

    self._state['navigation_available'] = True
    self._state['maneuver_type'] = intent.maneuver_type
    self._state['maneuver_modifier'] = intent.maneuver_modifier
    self._state['last_maneuver_distance'] = intent.distance
    self._state['speed_limit'] = float(getattr(nav_instruction, 'speedLimit', 0.0) or 0.0)
    self._state['distance_remaining'] = float(getattr(nav_instruction, 'distanceRemaining', 0.0) or 0.0)
    self._state['time_remaining'] = float(getattr(nav_instruction, 'timeRemaining', 0.0) or 0.0)
    self._state['show_full'] = bool(getattr(nav_instruction, 'showFull', False))

    self._state['all_maneuvers'] = intent.upcoming_maneuvers

    self._state['active'] = (
      self._state['navigation_available']
      and self._state['distance_remaining'] > 10.0
      and self._state['time_remaining'] > 5.0
    )

    self._state['turn_direction'] = intent.direction
    self._state['requires_lane_change'] = intent.lane_change_required

  def tick(self, current_time: Optional[float] = None) -> None:
    """Update staleness bookkeeping when navInstruction is not refreshed."""
    if not self._enabled:
      return

    now = current_time if current_time is not None else time.monotonic()
    if self._last_nav_update <= 0.0:
      # We have never received nav data.
      self._state['navigation_available'] = False
      self._state['active'] = False
      return

    if (now - self._last_nav_update) > self.NAV_STALE_TIMEOUT_S:
      self._state['navigation_available'] = False
      self._state['active'] = False

  def set_suppressed(self, suppressed: bool) -> None:
    """Temporarily suppress NOO outputs (e.g., during convoy mode)."""
    self._suppressed = suppressed

  @property
  def suppressed(self) -> bool:
    return self._suppressed

  @property
  def enabled(self) -> bool:
    return self._enabled

  def get_state(self) -> Optional[Dict[str, Any]]:
    """Return a copy of the public state dictionary, or None if NOO is disabled."""
    if not self._enabled:
      return None

    state = deepcopy(self._state)
    state['suppressed'] = self._suppressed
    state['enabled'] = True
    if self._suppressed:
      state['active'] = False
    return state
