#!/usr/bin/env python3
"""EnhancedOpenpilot ALCC Controller.

Ported from DragonPilot's ALKA engagement pattern with sunnypilot's
configurability. Provides Adaptive Lane Centering Control (ALCC) behaviour
that can maintain lateral control when cruise main is available, optionally
allowing standalone operation and configurable brake responses.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from enum import Enum

from cereal import car
from openpilot.common.params import Params


class AlccBrakeMode(Enum):
  MAINTAIN = "maintain"
  PAUSE = "pause"
  DISENGAGE = "disengage"


@dataclass
class AlccStatus:
  lat_active: bool
  assist_active: bool
  paused: bool
  available: bool


class EopAlccController:
  PARAM_REFRESH_S = 0.2
  CONDITION_GRACE_S = 0.75

  def __init__(self, CP: car.CarParams, params: Params | None = None) -> None:
    self.CP = CP
    self.params = params or Params()

    self.enabled = False
    self.allow_always = False
    self.brake_mode = AlccBrakeMode.PAUSE
    self.hold_at_standstill = False

    self._last_param_refresh = 0.0
    self._last_active_time = 0.0
    self._assist_active = False
    self._paused = False
    self._lat_active = False

    self._prime_params()

  # --------------------------------------------------------------------------
  # Public API
  # --------------------------------------------------------------------------
  def update(self,
             selfdrive_state: car.SelfdriveState,
             car_state: car.CarState,
             lat_allowed: bool,
             standstill: bool) -> AlccStatus:
    now = time.monotonic()
    self._refresh_params(now)

    base_lat_active = bool(selfdrive_state.active)

    if not self.enabled:
      self._reset_state()
      return AlccStatus(
        lat_active=base_lat_active and lat_allowed,
        assist_active=False,
        paused=False,
        available=False,
      )

    if base_lat_active:
      self._lat_active = True
      self._assist_active = False
      self._paused = False
      self._last_active_time = now
    else:
      self._update_paused_state(car_state)
      should_enable = self._conditions_met(car_state, lat_allowed, standstill)

      if should_enable:
        self._lat_active = True
        self._assist_active = True
        self._last_active_time = now
      else:
        # Grace period prevents chattering if cruise blips in/out
        if self._assist_active and (now - self._last_active_time) < self.CONDITION_GRACE_S:
          self._lat_active = True
        else:
          self._lat_active = False
          self._assist_active = False

    if not lat_allowed:
      self._lat_active = False
      self._assist_active = False

    return AlccStatus(
      lat_active=self._lat_active and lat_allowed,
      assist_active=self._assist_active,
      paused=self._paused,
      available=self._feature_available(car_state, standstill),
    )

  def set_enabled(self, enabled: bool) -> None:
    if enabled != self.enabled:
      self.enabled = enabled
      self.params.put_bool("EOPLatALCC", enabled)
      if not enabled:
        self._reset_state()

  # --------------------------------------------------------------------------
  # Internal helpers
  # --------------------------------------------------------------------------
  def _prime_params(self) -> None:
    if not self.params.get("EOPALCCBrakeMode"):
      self.params.put("EOPALCCBrakeMode", "1")

    self.enabled = self.params.get_bool("EOPLatALCC")
    self.allow_always = self.params.get_bool("EOPALCCAllowAlways")
    self.hold_at_standstill = self.params.get_bool("EOPALCCHoldAtStandstill")
    self.brake_mode = self._read_brake_mode(self.params.get("EOPALCCBrakeMode", encoding='utf-8'))

  def _refresh_params(self, now: float) -> None:
    if now - self._last_param_refresh < self.PARAM_REFRESH_S:
      return
    self._last_param_refresh = now

    enabled = self.params.get_bool("EOPLatALCC")
    allow = self.params.get_bool("EOPALCCAllowAlways")
    hold = self.params.get_bool("EOPALCCHoldAtStandstill")
    brake_mode_raw = self.params.get("EOPALCCBrakeMode", encoding='utf-8')

    self.enabled = enabled
    self.allow_always = allow
    self.hold_at_standstill = hold
    self.brake_mode = self._read_brake_mode(brake_mode_raw)

  def _update_paused_state(self, car_state: car.CarState) -> None:
    braking = bool(car_state.brakePressed and not car_state.standstill)

    if braking:
      if self.brake_mode == AlccBrakeMode.PAUSE:
        self._paused = True
      elif self.brake_mode == AlccBrakeMode.DISENGAGE:
        self._paused = False
        self._assist_active = False
        self._lat_active = False
    elif self._paused and not braking:
      self._paused = False

  def _conditions_met(self, car_state: car.CarState, lat_allowed: bool, standstill: bool) -> bool:
    if self._paused:
      return False

    if not lat_allowed:
      return False

    if car_state.gearShifter == car.CarState.GearShifter.reverse:
      return False

    if standstill and not self.hold_at_standstill:
      return False

    cruise_available = bool(car_state.cruiseState.available)
    cruise_enabled = bool(car_state.cruiseState.enabled)
    moving = car_state.vEgo > max(0.5, self.CP.minSteerSpeed)

    if self.allow_always:
      if not (cruise_available or cruise_enabled or moving):
        return False
    else:
      if not cruise_available:
        return False

    return True

  def _feature_available(self, car_state: car.CarState, standstill: bool) -> bool:
    if car_state.gearShifter == car.CarState.GearShifter.reverse:
      return False
    if standstill and not self.hold_at_standstill:
      return False
    if self.allow_always:
      return bool(car_state.cruiseState.available or car_state.cruiseState.enabled or car_state.vEgo > 0.5)
    return bool(car_state.cruiseState.available)

  def _reset_state(self) -> None:
    self._lat_active = False
    self._assist_active = False
    self._paused = False

  @staticmethod
  def _read_brake_mode(raw: str | None) -> AlccBrakeMode:
    value = (raw or "pause").strip().lower()

    if value in ("0", "1", "2"):
      index = int(value)
      options = [AlccBrakeMode.MAINTAIN, AlccBrakeMode.PAUSE, AlccBrakeMode.DISENGAGE]
      if 0 <= index < len(options):
        return options[index]

    for mode in AlccBrakeMode:
      if mode.value == value:
        return mode
    return AlccBrakeMode.PAUSE
