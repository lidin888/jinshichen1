#!/usr/bin/env python3
"""
Trajectory prediction with road geometry awareness.
Uses modelV2 trajectory curvature to compensate for curves.
"""
import cereal.messaging as messaging
from cereal import log

T = [0.0, 0.5, 1.0, 2.0, 3.0, 4.0, 5.0]  # Prediction times

def extract_road_curvature(model_v2):
  """
  Extract road curvature from ego's planned trajectory.

  Returns lateral displacement at each prediction time,
  representing how much the road curves over the next 5 seconds.

  Args:
    model_v2: ModelDataV2 with position.y trajectory

  Returns:
    List of 7 lateral offsets [0, 0.5s, 1s, 2s, 3s, 4s, 5s]
  """
  if not model_v2 or not hasattr(model_v2, 'position'):
    return [0.0] * 7  # No curvature data available

  if not model_v2.position.y or len(model_v2.position.y) == 0:
    return [0.0] * 7  # No trajectory

  # Ego's planned trajectory (includes road curvature)
  ego_y = list(model_v2.position.y)

  # Compute lateral displacement from current position
  # This represents road curvature over time
  y_current = ego_y[0]
  curvature_offsets = [y - y_current for y in ego_y]

  # Ensure we have exactly 7 points matching T = [0, 0.5, 1, 2, 3, 4, 5]
  while len(curvature_offsets) < 7:
    # Extrapolate if needed (use last value)
    curvature_offsets.append(curvature_offsets[-1] if curvature_offsets else 0.0)

  return curvature_offsets[:7]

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
  """
  x0, y0, v0, a0 = obj.dRel, obj.yRel, obj.vRel, obj.aRel
  t_list, x_list, y_list, v_list = [], [], [], []

  for i, t in enumerate(T):
    # Longitudinal: constant velocity model (unchanged)
    x = x0 + v0*t + 0.5*a0*t*t
    v = v0 + a0*t

    # Lateral: add road curvature compensation
    # Assumes object follows road geometry (like ego does)
    y = y0 + road_curvature[i]

    x_list.append(x)
    y_list.append(y)  # Now includes road curvature!
    v_list.append(v)
    t_list.append(t)

  return t_list, x_list, y_list, v_list

class TrackD:
  def __init__(self):
    self.pm = messaging.PubMaster(['trackedObjects'])
    # Subscribe to both fusedObjects (tracking) and modelV2 (road geometry)
    self.sm = messaging.SubMaster(['fusedObjects', 'modelV2'])

  def update(self):
    self.sm.update(0)
    if not self.sm.updated['fusedObjects']:
      return

    fused = self.sm['fusedObjects']
    model_v2 = self.sm['modelV2'] if self.sm.updated['modelV2'] else None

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
