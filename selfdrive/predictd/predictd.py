#!/usr/bin/env python3
"""Trajectory prediction for tracked objects.

Listens to `trackedObjects` (current state only) and `modelV2` for the ego
trajectory, producing `predictedObjects` with a 5s lookahead.
"""

from __future__ import annotations

import math
import time
import logging
from typing import Optional

import cereal.messaging as messaging
from cereal import log
from openpilot.common.params import Params

EOP_PREDICT_ENABLED = "EOPPredictEnabled"
EOP_PREDICT_AVAILABLE = "EOPPredictAvailable"

logger = logging.getLogger(__name__)

PRED_T = [0.0, 0.5, 1.0, 2.0, 3.0, 4.0, 5.0]
MODEL_MAX_AGE = 0.5  # seconds


def _interpolate(times, values, target_t):
  if not times or not values or len(times) != len(values):
    return 0.0

  if target_t <= times[0]:
    return values[0]
  if target_t >= times[-1]:
    return values[-1]

  for idx in range(len(times) - 1):
    t0, t1 = times[idx], times[idx + 1]
    if t0 <= target_t <= t1:
      dt = t1 - t0
      if abs(dt) < 1e-6:
        return values[idx]
      ratio = (target_t - t0) / dt
      return values[idx] + ratio * (values[idx + 1] - values[idx])
  return values[-1]


def _road_curvature(model_v2):
  if not model_v2 or not hasattr(model_v2, 'position'):
    return [0.0] * len(PRED_T)

  times = list(model_v2.position.t or [])
  lat = list(model_v2.position.y or [])
  if not times or len(times) != len(lat):
    return [0.0] * len(PRED_T)

  baseline = lat[0]
  return [_interpolate(times, lat, t) - baseline for t in PRED_T]


class PredictD:
  def __init__(self) -> None:
    self.params = Params()
    if not self._param_enabled():
      logger.info("PredictD: disabled via parameter")
      self._set_available(False)
      raise SystemExit(0)
    self.pm = messaging.PubMaster(['predictedObjects'])
    self.sm = messaging.SubMaster(['trackedObjects', 'modelV2'])
    self._last_model = None
    self._last_model_time = 0.0
    self._set_available(False)

  def _param_enabled(self) -> bool:
    try:
      return self.params.get_bool(EOP_PREDICT_ENABLED)
    except Exception:
      return True

  def _set_available(self, available: bool) -> None:
    try:
      self.params.put_bool(EOP_PREDICT_AVAILABLE, available)
    except Exception:
      pass

  def _current_model(self):
    if self.sm.updated['modelV2']:
      self._last_model = self.sm['modelV2']
      self._last_model_time = time.time()

    if self._last_model is None:
      return None

    if time.time() - self._last_model_time > MODEL_MAX_AGE:
      return None
    return self._last_model

  def update(self) -> None:
    self.sm.update(0)
    if not self.sm.updated['trackedObjects']:
      return

    tracked = self.sm['trackedObjects']
    model_v2 = self._current_model()
    curvature = _road_curvature(model_v2)

    msg = messaging.new_message('predictedObjects')
    msg.predictedObjects.mdMonoTime = tracked.mdMonoTime
    msg.predictedObjects.carStateMonoTime = tracked.carStateMonoTime

    predicted_list = []
    for obj in tracked.objects:
      pred_obj = log.PredictedObjects.PredictedObject.new_message()
      pred_obj.trackId = obj.trackId
      pred_obj.prob = obj.prob
      pred_obj.dRel = obj.dRel
      pred_obj.yRel = obj.yRel
      pred_obj.vRel = obj.vRel
      pred_obj.aRel = obj.aRel
      pred_obj.measured = obj.measured
      pred_obj.stationary = obj.stationary
      pred_obj.oncoming = obj.oncoming
      pred_obj.cameraSources = obj.cameraSources

      x0 = obj.dRel
      y0 = obj.yRel
      v0 = obj.vRel
      a0 = obj.aRel

      t_vals = []
      x_vals = []
      y_vals = []
      v_vals = []
      a_vals = []
      x_std = []
      y_std = []
      v_std = []
      a_std = []

      for idx, t in enumerate(PRED_T):
        x = x0 + v0 * t + 0.5 * a0 * t * t
        v = v0 + a0 * t
        curve = curvature[idx] if idx < len(curvature) else 0.0
        y = y0 + curve

        t_vals.append(t)
        x_vals.append(x)
        y_vals.append(y)
        v_vals.append(v)
        a_vals.append(a0)

        x_std.append(0.0)
        y_std.append(0.0)
        v_std.append(0.0)
        a_std.append(0.0)

      pred_obj.t = t_vals
      pred_obj.x = x_vals
      pred_obj.y = y_vals
      pred_obj.v = v_vals
      pred_obj.a = a_vals
      pred_obj.xStd = x_std
      pred_obj.yStd = y_std
      pred_obj.vStd = v_std
      pred_obj.aStd = a_std

      predicted_list.append(pred_obj)

    msg.predictedObjects.objects = predicted_list
    self.pm.send('predictedObjects', msg)

  def run(self) -> None:
    self._set_available(True)
    try:
      while True:
        self.update()
    except KeyboardInterrupt:
      logger.info("PredictD: interrupted by user")
    finally:
      self._set_available(False)


def main() -> None:
  PredictD().run()


if __name__ == "__main__":
  main()
