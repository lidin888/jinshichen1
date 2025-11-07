#!/usr/bin/env python3
"""EnhancedOpenpilot Traffic Jam Assist (TJA) controller.

Provides two behaviours when the TJA toggle is enabled:
1. A configurable standstill hold timer that requests the driver to resume
   after a certain timeout (default 2 minutes, adjustable up to 20).
2. A gentle acceleration ramp any time the vehicle departs from a stop,
   starting at 0.25 m/s² and linearly releasing to the normal planner limit
   over two seconds before handing control back to cruise.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

from cereal import car
from openpilot.common.params import Params
from openpilot.common.swaglog import cloudlog


@dataclass
class TjaStatus:
  """Lightweight snapshot for UI/tests."""

  active: bool
  hold_time_s: float
  limit_time_s: float
  resume_command: bool
  resume_required: bool
  brand_profile: str
  accel_limit: float | None
  fast_resume: bool


class EopTjaController:
  """Traffic Jam Assist standstill timer with acceleration shaping."""

  PARAM_KEY = "EOPTJAMaxHoldMinutes"
  ENABLE_PARAM = "EOPTJAEnabled"
  PARAM_REFRESH_S = 1.0

  DEFAULT_DURATION_MIN = 2
  MIN_DURATION_MIN = 2
  MAX_DURATION_MIN = 20

  STOP_SPEED_THRESHOLD = 0.1  # m/s
  TJA_MAX_ACCEL = 1.2         # m/s² ceiling while the ramp is active
  FAST_RELEASE_DURATION = 2.0 # seconds to return to normal cruise accel
  FAST_RELEASE_MIN = 0.4      # initial accel allowance in m/s²
  FAST_RESUME_MAX_SPEED = 5.0 # safety guard to avoid commanding resume above ~18 km/h

  BRAND_DEFAULTS = {
    "tesla": 2,
    "brownpanda": 2,
  }

  def __init__(self, CP: car.CarParams, params: Params | None = None) -> None:
    self.CP = CP
    self.params = params or Params()

    self.brand_profile = (CP.brand or "unknown").lower()
    self._duration_min = self._brand_default_minutes()
    self._hold_limit_s = self._duration_min * 60.0
    self._ready_since: float | None = None
    self._fast_resume_start: float | None = None
    self._last_param_refresh = 0.0
    self._alert_logged = False
    self.enabled = self.params.get_bool(self.ENABLE_PARAM)

    self.status = TjaStatus(
      active=self.enabled,
      hold_time_s=0.0,
      limit_time_s=self._hold_limit_s,
      resume_command=False,
      resume_required=False,
      brand_profile=self.brand_profile,
      accel_limit=None,
      fast_resume=False,
    )

    self._prime_params()

  # --------------------------------------------------------------------------
  # Public API
  # --------------------------------------------------------------------------
  def update(self,
             enabled: bool,
             cruise_enabled: bool,
             standstill: bool,
             cruise_standstill: bool,
             should_stop: bool,
             brake_pressed: bool,
             gas_pressed: bool,
             v_ego: float,
             now: float | None = None) -> TjaStatus:
    """
    Args:
      enabled: Selfdrive enabled flag.
      cruise_enabled: Car cruise availability (ACC main on).
      standstill: True when the vehicle is stationary.
      cruise_standstill: Stock cruise standstill signal (if provided).
      should_stop: Planner is commanding a stop (lead present, red light, etc).
      brake_pressed: Driver brake override.
      gas_pressed: Driver accelerator override (used to acknowledge hold timer).
      v_ego: Current velocity (m/s) for safety gating.
      now: Optional monotonic timestamp (useful for deterministic tests).
    """
    now = now if now is not None else time.monotonic()
    self._refresh_params(now)

    base_resume_command = enabled and cruise_standstill and not should_stop

    if not self.enabled or not self.CP.autoResumeSng:
      # Pass-through when TJA is disabled or the platform cannot resume solo.
      self._ready_since = None
      self._fast_resume_start = None
      self._alert_logged = False
      self.status = TjaStatus(
        active=False,
        hold_time_s=0.0,
        limit_time_s=self._hold_limit_s,
        resume_command=base_resume_command,
        resume_required=False,
        brand_profile=self.brand_profile,
        accel_limit=None,
        fast_resume=False,
      )
      return self.status

    ready_for_resume = (
      enabled and cruise_enabled and standstill and
      not should_stop and not brake_pressed and v_ego <= self.FAST_RESUME_MAX_SPEED
    )

    if ready_for_resume:
      if self._ready_since is None:
        self._ready_since = now
      hold_time = now - self._ready_since
    else:
      self._ready_since = None
      self._alert_logged = False
      hold_time = 0.0

    if gas_pressed and standstill:
      # Driver intends to creep manually; reset hold timer so resume isn't blocked.
      self._ready_since = now
      hold_time = 0.0
      self._alert_logged = False

    resume_blocked = ready_for_resume and hold_time >= self._hold_limit_s
    if resume_blocked and not self._alert_logged:
      cloudlog.info("EOP TJA reached hold limit (brand=%s, limit=%.0fs)", self.brand_profile, self._hold_limit_s)
      self._alert_logged = True

    resume_command = base_resume_command and not resume_blocked

    # Acceleration ramp handling
    accel_limit: float | None = None
    fast_resume = False

    if ready_for_resume and not resume_blocked:
      if self._fast_resume_start is None:
        self._fast_resume_start = now
    elif should_stop or brake_pressed or standstill:
      self._fast_resume_start = None

    if self._fast_resume_start is not None:
      elapsed = now - self._fast_resume_start
      if elapsed < self.FAST_RELEASE_DURATION:
        accel_limit = self._fast_resume_limit(elapsed)
        fast_resume = True
      else:
        self._fast_resume_start = None
        accel_limit = None

    self.status = TjaStatus(
      active=True,
      hold_time_s=hold_time,
      limit_time_s=self._hold_limit_s,
      resume_command=resume_command,
      resume_required=resume_blocked,
      brand_profile=self.brand_profile,
      accel_limit=accel_limit,
      fast_resume=fast_resume,
    )
    return self.status

  # --------------------------------------------------------------------------
  # Internal helpers
  # --------------------------------------------------------------------------
  def _prime_params(self) -> None:
    if self.params.get(self.PARAM_KEY) is None:
      self.params.put(self.PARAM_KEY, str(self._duration_min))
    else:
      self._duration_min = self._parse_duration(self.params.get(self.PARAM_KEY, encoding='utf-8'))
      self._hold_limit_s = self._duration_min * 60.0
    self.status.limit_time_s = self._hold_limit_s

    if self.params.get(self.ENABLE_PARAM) is None:
      self.params.put_bool(self.ENABLE_PARAM, False)

  def _refresh_params(self, now: float) -> None:
    if now - self._last_param_refresh < self.PARAM_REFRESH_S:
      return
    self._last_param_refresh = now

    raw_value = self.params.get(self.PARAM_KEY, encoding='utf-8')
    new_duration = self._parse_duration(raw_value)
    if new_duration != self._duration_min:
      self._duration_min = new_duration
      self._hold_limit_s = self._duration_min * 60.0
      self.status.limit_time_s = self._hold_limit_s
      cloudlog.info("EOP TJA hold limit updated to %d minutes", self._duration_min)

    self.enabled = self.params.get_bool(self.ENABLE_PARAM)

  def _brand_default_minutes(self) -> int:
    return self.BRAND_DEFAULTS.get(self.brand_profile, self.DEFAULT_DURATION_MIN)

  def _parse_duration(self, raw: str | None) -> int:
    if raw is None:
      return self._brand_default_minutes()

    try:
      minutes = int(round(float(raw)))
    except (TypeError, ValueError):
      return self._brand_default_minutes()

    minutes = max(self.MIN_DURATION_MIN, min(self.MAX_DURATION_MIN, minutes))
    return minutes

  def _fast_resume_limit(self, elapsed: float) -> float:
    progress = max(0.0, min(1.0, elapsed / self.FAST_RELEASE_DURATION))
    return self.FAST_RELEASE_MIN + progress * (self.TJA_MAX_ACCEL - self.FAST_RELEASE_MIN)
