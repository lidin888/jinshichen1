#!/usr/bin/env python3
"""Dynamic Lane Profile controller for EnhancedOpenpilot.

Implements an AUTO lane profile that mirrors sunnypilot's DLP behaviour while
keeping the moduleized structure used by DragonPilot ports.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from enum import IntEnum
from typing import Tuple

from cereal import car, log
from openpilot.common.params import Params
from openpilot.common.swaglog import cloudlog


class DlpMode(IntEnum):
  LANEFUL = 0
  AUTO = 1
  LANELESS = 2


@dataclass
class DlpStatus:
  mode: DlpMode
  desired_laneless: bool
  active_laneless: bool
  reason: str


class EopDlpController:
  PARAM_REFRESH_S = 2.0
  PARAM_READ_S = 0.5
  MIN_SWITCH_INTERVAL_S = 3.0
  MANUAL_OVERRIDE_GRACE_S = 10.0
  LOW_CONFIDENCE_ENTER_S = 0.6
  HIGH_CONFIDENCE_EXIT_S = 1.2
  CURVE_THRESHOLD = 0.055

  def __init__(self, params: Params | None = None) -> None:
    self.params = params or Params()

    self.mode = DlpMode.AUTO
    self.curve_assist = True

    self._last_param_refresh = 0.0
    self._last_param_read = 0.0
    self._last_switch_time = 0.0
    self._manual_override_until = 0.0
    self._last_update = 0.0

    self._low_conf_time = 0.0
    self._high_conf_time = 0.0

    self._cached_param = bool(self.params.get_bool("ExperimentalMode"))
    self._current_target = self._cached_param

    self._prime_params()

  def update(self,
             model_v2: log.ModelDataV2,
             car_state: car.CarState) -> DlpStatus:
    now = time.monotonic()
    self._refresh_params(now)
    self._sync_with_param(now)

    desired, reason = self._compute_desired(model_v2, car_state, now)

    # honour manual override grace period in AUTO mode
    if self.mode == DlpMode.AUTO and now < self._manual_override_until:
      desired = self._cached_param
      reason = "manual_override_hold"

    if desired != self._cached_param and (now - self._last_switch_time) >= self.MIN_SWITCH_INTERVAL_S:
      self.params.put_bool("ExperimentalMode", desired)
      self._cached_param = desired
      self._current_target = desired
      self._last_switch_time = now
      self._last_param_read = now
      cloudlog.info(f"DLP switched to {'laneless' if desired else 'laneful'} (mode={int(self.mode)}) reason={reason}")
    else:
      self._current_target = self._cached_param

    return DlpStatus(
      mode=self.mode,
      desired_laneless=desired,
      active_laneless=self._cached_param,
      reason=reason,
    )

  # --------------------------------------------------------------------------
  # Internal helpers
  # --------------------------------------------------------------------------
  def _compute_desired(self, model_v2: log.ModelDataV2, car_state: car.CarState, now: float) -> Tuple[bool, str]:
    if self.mode == DlpMode.LANELESS:
      self._low_conf_time = 0.0
      self._high_conf_time = 0.0
      return True, "forced_laneless"

    if self.mode == DlpMode.LANEFUL:
      self._low_conf_time = 0.0
      self._high_conf_time = 0.0
      return False, "forced_laneful"

    dt = now - self._last_update if self._last_update else 0.05
    self._last_update = now

    lane_conf, lane_std = self._lane_quality(model_v2)
    curve_flag = self._predict_curve(model_v2, car_state) if self.curve_assist else False

    poor_lane = (lane_conf < 0.45) or (lane_std > 0.28) or (car_state.vEgo < 3.0) or curve_flag
    strong_lane = (lane_conf > 0.62) and (lane_std < 0.18) and not curve_flag

    self._low_conf_time = max(0.0, min(self._low_conf_time + (dt if poor_lane else -dt), 5.0))
    self._high_conf_time = max(0.0, min(self._high_conf_time + (dt if strong_lane else -dt), 5.0))

    desired = self._current_target
    reason = "maintain"

    if not self._current_target and self._low_conf_time >= self.LOW_CONFIDENCE_ENTER_S:
      desired = True
      reason = "lane_conf_low"
    elif self._current_target and self._high_conf_time >= self.HIGH_CONFIDENCE_EXIT_S:
      desired = False
      reason = "lane_conf_recovered"
    elif curve_flag and not self._current_target:
      desired = True
      reason = "curve_ahead"

    return desired, reason

  def _lane_quality(self, model_v2: log.ModelDataV2) -> Tuple[float, float]:
    probs = model_v2.laneLineProbs
    stds = model_v2.laneLineStds

    left_prob = probs[1] if len(probs) > 1 else 1.0
    right_prob = probs[2] if len(probs) > 2 else 1.0
    lane_conf = min(left_prob, right_prob)

    left_std = stds[1] if len(stds) > 1 else 0.0
    right_std = stds[2] if len(stds) > 2 else 0.0
    lane_std = max(left_std, right_std)
    return lane_conf, lane_std

  def _predict_curve(self, model_v2: log.ModelDataV2, car_state: car.CarState) -> bool:
    z_rates = model_v2.orientationRate.z
    if len(z_rates) == 0:
      return False

    horizon = min(6, len(z_rates))
    max_rate = max(abs(z_rates[i]) for i in range(horizon))
    return bool(max_rate > self.CURVE_THRESHOLD and car_state.vEgo > 8.0)

  def _refresh_params(self, now: float) -> None:
    if now - self._last_param_refresh < self.PARAM_REFRESH_S:
      return
    self._last_param_refresh = now

    raw_mode = self.params.get("eop_dlp_mode", encoding='utf-8')
    try:
      mode_value = int(raw_mode)
    except (TypeError, ValueError):
      mode_value = 1
      self.params.put("eop_dlp_mode", str(mode_value))

    if mode_value not in (0, 1, 2):
      mode_value = 1
      self.params.put("eop_dlp_mode", str(mode_value))
    self.mode = DlpMode(mode_value)

    self.curve_assist = self.params.get_bool("eop_dlp_curves_enabled")

  def _sync_with_param(self, now: float) -> None:
    if now - self._last_param_read < self.PARAM_READ_S:
      return
    self._last_param_read = now

    param_value = bool(self.params.get_bool("ExperimentalMode"))
    if param_value != self._cached_param:
      self._cached_param = param_value
      self._current_target = param_value
      self._manual_override_until = now + self.MANUAL_OVERRIDE_GRACE_S

  def _prime_params(self) -> None:
    if not self.params.get("eop_dlp_mode"):
      self.params.put("eop_dlp_mode", str(int(DlpMode.AUTO)))
    if not self.params.get("eop_dlp_curves_enabled"):
      self.params.put_bool("eop_dlp_curves_enabled", True)

    raw_mode = self.params.get("eop_dlp_mode", encoding='utf-8')
    try:
      mode_value = int(raw_mode)
    except (TypeError, ValueError):
      mode_value = int(DlpMode.AUTO)
      self.params.put("eop_dlp_mode", str(mode_value))

    if mode_value not in (0, 1, 2):
      mode_value = int(DlpMode.AUTO)
      self.params.put("eop_dlp_mode", str(mode_value))

    self.mode = DlpMode(mode_value)
    self.curve_assist = self.params.get_bool("eop_dlp_curves_enabled")
