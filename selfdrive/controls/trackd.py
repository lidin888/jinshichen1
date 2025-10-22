#!/usr/bin/env python3
"""
Trajectory prediction with road geometry awareness.
Uses modelV2 trajectory curvature to compensate for curves.

CRITICAL FIXES:
- Issue #3: Proper time interpolation (not index-based)
- Issue #5: modelV2 timeout/staleness check
- NaN safety checks in trajectory calculations
"""
import time
import math
import cereal.messaging as messaging
from cereal import log

T = [0.0, 0.5, 1.0, 2.0, 3.0, 4.0, 5.0]  # Prediction times

def interpolate_at_time(times, values, target_t):
  """
  Linear interpolation at target time.

  FIXES Issue #3: Correctly interpolates to exact time points instead of
  assuming modelV2 has same sampling as T.

  NaN safety: Returns 0.0 for any invalid inputs.
  """
  if not times or not values or len(times) != len(values):
    return 0.0

  # NaN safety checks
  if not math.isfinite(target_t):
    return 0.0

  if target_t <= times[0]:
    return values[0] if math.isfinite(values[0]) else 0.0
  if target_t >= times[-1]:
    return values[-1] if math.isfinite(values[-1]) else 0.0

  # Find surrounding points
  for i in range(len(times) - 1):
    if times[i] <= target_t <= times[i+1]:
      # NaN safety: check all values before interpolation
      if not (math.isfinite(times[i]) and math.isfinite(times[i+1]) and
              math.isfinite(values[i]) and math.isfinite(values[i+1])):
        return 0.0

      # Linear interpolation
      dt = times[i+1] - times[i]
      if abs(dt) < 1e-6:  # Avoid division by zero
        return values[i]

      alpha = (target_t - times[i]) / dt
      result = values[i] + alpha * (values[i+1] - values[i])

      # NaN safety: check result
      return result if math.isfinite(result) else 0.0

  return values[-1] if math.isfinite(values[-1]) else 0.0

def extract_road_curvature(model_v2):
  """
  Extract road curvature with CORRECT time interpolation.

  CRITICAL FIX (Issue #3): Interpolates to exact T = [0, 0.5, 1, 2, 3, 4, 5]
  instead of assuming modelV2 uses same time points.
  """
  if not model_v2 or not hasattr(model_v2, 'position'):
    return [0.0] * 7

  if not model_v2.position.y or len(model_v2.position.y) == 0:
    return [0.0] * 7

  # Get time and lateral arrays
  ego_t = list(model_v2.position.t) if model_v2.position.t else []
  ego_y = list(model_v2.position.y)

  if not ego_t or len(ego_t) != len(ego_y):
    # No time data - fallback to straight line
    return [0.0] * 7

  # Current lateral position
  y_current = ego_y[0]

  # Interpolate to EXACT time points
  curvature_offsets = []
  for target_time in T:
    y_at_time = interpolate_at_time(ego_t, ego_y, target_time)
    curvature_offsets.append(y_at_time - y_current)

  return curvature_offsets

def predict(obj, road_curvature):
  """
  Predict object trajectory with road curvature compensation.

  Longitudinal: x(t) = x0 + v*t + 0.5*a*t² (constant velocity model)
  Lateral: y(t) = y0 + road_curvature(t) (follows road geometry)

  Args:
    obj: FusedObject with dRel, yRel, vRel, aRel
    road_curvature: List of 7 lateral offsets from road curvature

  Returns:
    t_list, x_list, y_list, v_list (trajectory arrays)

  NaN safety: Replaces any NaN values with safe defaults.
  """
  # NaN safety: ensure inputs are finite
  x0 = obj.dRel if math.isfinite(obj.dRel) else 0.0
  y0 = obj.yRel if math.isfinite(obj.yRel) else 0.0
  v0 = obj.vRel if math.isfinite(obj.vRel) else 0.0
  a0 = obj.aRel if math.isfinite(obj.aRel) else 0.0

  t_list, x_list, y_list, v_list = [], [], [], []

  for i, t in enumerate(T):
    # Longitudinal: constant velocity model (unchanged)
    x = x0 + v0*t + 0.5*a0*t*t
    v = v0 + a0*t

    # Lateral: add road curvature compensation
    # Assumes object follows road geometry (like ego does)
    curve_offset = road_curvature[i] if math.isfinite(road_curvature[i]) else 0.0
    y = y0 + curve_offset

    # NaN safety: clamp to reasonable bounds to prevent propagation
    x_safe = x if math.isfinite(x) else 0.0
    y_safe = y if math.isfinite(y) else 0.0
    v_safe = v if math.isfinite(v) else 0.0

    x_list.append(x_safe)
    y_list.append(y_safe)  # Now includes road curvature!
    v_list.append(v_safe)
    t_list.append(t)

  return t_list, x_list, y_list, v_list

class TrackD:
  def __init__(self):
    self.pm = messaging.PubMaster(['trackedObjects'])
    # Subscribe to both fusedObjects (tracking) and modelV2 (road geometry)
    self.sm = messaging.SubMaster(['fusedObjects', 'modelV2'])

    # FIXES Issue #5: modelV2 timeout tracking
    self.last_model_v2 = None
    self.last_model_time = 0.0
    self.MAX_MODEL_AGE = 0.5  # seconds - max staleness allowed

  def update(self):
    self.sm.update(0)
    if not self.sm.updated['fusedObjects']:
      return

    fused = self.sm['fusedObjects']

    # FIXES Issue #5: Use modelV2 with timeout check
    if self.sm.updated['modelV2']:
      self.last_model_v2 = self.sm['modelV2']
      self.last_model_time = time.time()

    # Check if modelV2 is fresh enough
    current_time = time.time()
    model_age = current_time - self.last_model_time
    if model_age < self.MAX_MODEL_AGE and self.last_model_v2 is not None:
      model_v2 = self.last_model_v2
    else:
      # Too stale or never received - fallback to straight line
      model_v2 = None

    # Extract road curvature from ego's planned trajectory
    road_curvature = extract_road_curvature(model_v2)

    msg = messaging.new_message('trackedObjects')
    tracked = []

    for fused_obj in fused.objects:
      # Predict trajectory with road curvature compensation
      times, distances, lateral_positions, velocities = predict(fused_obj, road_curvature)

      # Create tracked object message
      tracked_obj = log.TrackedObjects.TrackedObject.new_message()

      # Copy current state from fused object
      tracked_obj.trackId = fused_obj.trackId
      tracked_obj.dRel = fused_obj.dRel      # Current distance
      tracked_obj.yRel = fused_obj.yRel      # Current lateral position
      tracked_obj.vRel = fused_obj.vRel      # Current relative velocity
      tracked_obj.aRel = fused_obj.aRel      # Current relative acceleration
      tracked_obj.prob = fused_obj.prob      # Detection probability
      tracked_obj.measured = fused_obj.measured
      tracked_obj.stationary = fused_obj.stationary
      tracked_obj.oncoming = fused_obj.oncoming

      # CRITICAL: Copy camera sources for stard.py camera filtering
      if hasattr(fused_obj, 'cameraSources'):
        tracked_obj.cameraSources = fused_obj.cameraSources

      # Set predicted trajectory (includes road curvature!)
      tracked_obj.t = times                  # [0, 0.5, 1, 2, 3, 4, 5] seconds
      tracked_obj.x = distances              # Predicted longitudinal positions
      tracked_obj.y = lateral_positions      # Predicted lateral (WITH road curve!)
      tracked_obj.v = velocities             # Predicted velocities

      tracked.append(tracked_obj)

    msg.trackedObjects.objects = tracked
    self.pm.send('trackedObjects', msg)

  def run(self):
    while True:
      self.update()

def main():
  TrackD().run()

if __name__ == "__main__":
  main()
