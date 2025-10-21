#!/usr/bin/env python3
"""
Smart Trajectory Adjustment Daemon (STARD)
Combines collision avoidance (safety) and comfort offsetting (SOC integration)

ARCHITECTURE:
  trackd.py → trackedObjects → stard.py → enhancedTrajectory → controlsd.py
                                   ↓
                        (uses np_soc_controller.py for comfort offset)

PRIORITY LOGIC (Safety Always Wins):
  1. If collision detected (safety active):
     - Use collision avoidance adjustment ONLY
     - Suppress SOC comfort offset (comfort_offset = 0)

  2. If no collision (safety inactive):
     - Use SOC comfort offset (if enabled)
     - Safety adjustment = 0

  3. Never add conflicting adjustments!

ENABLE/DISABLE:
  - Collision avoidance: Always active (cannot disable - core safety)
  - Comfort offset (SOC): Controlled by params:
      * np_soc_enabled = 1/0 (enable/disable SOC)
      * np_dlp_mode > 0 (SOC requires DLP foundation)
      * If disabled: comfort_offset = 0.0 (no effect)

EXAMPLE SCENARIOS:
  Scenario 1 - Collision imminent:
    - Safety: +0.3m (move left to avoid object on right)
    - SOC: -0.2m (offset right from truck on left)
    - Result: +0.3m (SAFETY ONLY - SOC suppressed)

  Scenario 2 - No collision, truck adjacent:
    - Safety: 0.0m (no collision)
    - SOC: -0.2m (comfort offset from truck)
    - Result: -0.2m (COMFORT ONLY)

  Scenario 3 - SOC disabled:
    - Safety: 0.0m (no collision)
    - SOC: 0.0m (disabled via params)
    - Result: 0.0m (no adjustment)
"""
import math
import cereal.messaging as messaging
from cereal import log
from selfdrive.controls.lib.np_soc_controller import NpSOCController

# Collision avoidance parameters (SAFETY)
LAT_MARGIN = 1.8  # meters (vehicle width)
LONG_MARGIN = 5.0  # meters
MAX_LAT_ADJ_SAFETY = 0.5  # max lateral adjustment for collision avoidance (m)
MAX_SPEED_ADJ = 2.0  # max speed adjustment (m/s)

# Comfort offsetting parameters (from SOC)
MAX_LAT_ADJ_COMFORT = 0.4  # max lateral adjustment for comfort (m)

def check_collision(ego_x, ego_y, obj, t):
  """Check if ego collides with object at time t."""
  if not obj.t or len(obj.t) == 0:
    return False

  # Interpolate object position at time t
  for i in range(len(obj.t) - 1):
    if obj.t[i] <= t <= obj.t[i+1]:
      alpha = (t - obj.t[i]) / (obj.t[i+1] - obj.t[i])
      obj_x = obj.x[i] + alpha * (obj.x[i+1] - obj.x[i])
      obj_y = obj.y[i] + alpha * (obj.y[i+1] - obj.y[i])

      dx = abs(ego_x - obj_x)
      dy = abs(ego_y - obj_y)

      # Return collision status AND distance for scaled response
      if dx < LONG_MARGIN and dy < LAT_MARGIN:
        return True, dx  # Return distance for scaling

  return False, float('inf')

def compute_collision_avoidance(model_v2, tracked_objects):
  """
  Collision avoidance (SAFETY): reactive adjustment for imminent collisions.

  Returns lateral and speed adjustments to avoid collisions.
  """
  if not model_v2 or not model_v2.position.x or len(model_v2.position.x) == 0:
    return [], []

  num_trajectory_points = len(model_v2.position.x)
  lateral_adjustments = [0.0] * num_trajectory_points
  speed_adjustments = [0.0] * num_trajectory_points

  for traj_index in range(num_trajectory_points):
    # Get ego trajectory point
    time_at_point = model_v2.position.t[traj_index] if traj_index < len(model_v2.position.t) else 0.0
    ego_distance = model_v2.position.x[traj_index]
    ego_lateral = model_v2.position.y[traj_index]

    # Check all tracked objects for collision at this trajectory point
    for tracked_obj in tracked_objects:
      has_collision, collision_distance = check_collision(ego_distance, ego_lateral, tracked_obj, time_at_point)

      if has_collision:
        # Emergency avoidance: nudge away laterally
        # Use trajectory-predicted lateral position (accounts for curves!)
        obj_lateral_at_time = tracked_obj.y[traj_index] if traj_index < len(tracked_obj.y) else tracked_obj.y[0]

        if obj_lateral_at_time > ego_lateral:  # Object to right
          lateral_adjustments[traj_index] = max(lateral_adjustments[traj_index] - 0.2, -MAX_LAT_ADJ_SAFETY)
        else:  # Object to left
          lateral_adjustments[traj_index] = min(lateral_adjustments[traj_index] + 0.2, MAX_LAT_ADJ_SAFETY)

        # Distance-scaled speed reduction (closer = harder braking)
        if collision_distance < 3.0:
          speed_scale = 2.0  # Emergency: -7.2 km/h
        elif collision_distance < 5.0:
          speed_scale = 1.5  # Urgent: -5.4 km/h
        elif collision_distance < 10.0:
          speed_scale = 1.2  # Moderate: -4.3 km/h
        else:
          speed_scale = 1.0  # Standard: -3.6 km/h

        speed_adjustments[traj_index] = min(speed_adjustments[traj_index] - 1.0 * speed_scale, -MAX_SPEED_ADJ)

  return lateral_adjustments, speed_adjustments

def compute_comfort_offset(tracked_objects, soc_controller, ego_velocity, ego_acceleration, model_v2):
  """
  Comfort offsetting (SOC): smooth lateral offset from large vehicles.

  Uses np_soc_controller for smart offset calculation with:
  - Relative speed analysis (only offset when overtaking)
  - Lane width constraints
  - PDA boost blocking
  - Smart return-to-center delays

  Returns constant lateral offset (applied to all trajectory points).
  """
  # Convert trackedObjects to SOC detection format
  soc_detections = []

  for tracked_obj in tracked_objects:
    if tracked_obj.prob < 0.5:
      continue  # Skip low-confidence detections

    # Simple heuristic: classify as truck if far lateral (adjacent lane, likely large vehicle)
    # TODO: Integrate with actual YOLOv8 classification
    vehicle_class = 'truck' if 2.0 < abs(tracked_obj.yRel) < 4.5 else 'car'

    # Create SOC-format detection
    soc_detection = {
      'className': vehicle_class,
      'confidence': tracked_obj.prob,
      'position3D': {
        'x': tracked_obj.dRel,     # Distance ahead
        'y': tracked_obj.yRel,     # Lateral position
        'z': 0.0                   # Height (not used)
      }
    }
    soc_detections.append(soc_detection)

  # Create driving context for SOC
  driving_context = {
    'v_ego': ego_velocity,
    'a_ego': ego_acceleration,
    'sm': {'modelV2': model_v2} if model_v2 else {},
    'pda_status': {'active': False, 'reason': ''}  # TODO: Integrate with PDA
  }

  # Get SOC status (processes detections and calculates offset)
  soc_status = soc_controller.get_status(
    detections=soc_detections if soc_detections else None,
    driving_context=driving_context
  )

  return soc_status['lateral_offset']  # Single offset value

class StarD:
  def __init__(self):
    self.pm = messaging.PubMaster(['enhancedTrajectory'])
    self.sm = messaging.SubMaster(['trackedObjects', 'modelV2', 'carState'])

    # Initialize SOC controller for comfort offsetting
    self.soc = NpSOCController()

  def update(self):
    self.sm.update(0)
    if not self.sm.updated['modelV2']:
      return

    model_v2 = self.sm['modelV2']
    tracked_objects = self.sm['trackedObjects'].objects if self.sm.updated['trackedObjects'] else []

    # Get ego vehicle state
    ego_velocity = self.sm['carState'].vEgo if self.sm.updated['carState'] else 0.0
    ego_acceleration = self.sm['carState'].aEgo if self.sm.updated['carState'] else 0.0

    # 1. Compute collision avoidance (SAFETY - always active)
    lateral_adj_safety, speed_adj_safety = compute_collision_avoidance(model_v2, tracked_objects)

    # 2. Compute comfort offset (SOC - optional, only if no collision)
    # PRIORITY: Safety always wins. SOC suppressed if any collision avoidance active
    collision_detected = any(abs(adj) > 0.01 for adj in lateral_adj_safety) if lateral_adj_safety else False

    if collision_detected:
      # Collision detected - suppress SOC comfort offset for safety
      comfort_offset = 0.0
    else:
      # No collision - allow SOC comfort offset (if enabled)
      comfort_offset = compute_comfort_offset(tracked_objects, self.soc, ego_velocity, ego_acceleration, model_v2)

    # 3. Combine adjustments with priority logic
    # - If collision: lateral_adj_safety ≠ 0, comfort_offset = 0 → SAFETY ONLY
    # - If no collision: lateral_adj_safety = 0, comfort_offset ≠ 0 → COMFORT ONLY
    # - Never add conflicting adjustments!
    num_points = len(lateral_adj_safety) if lateral_adj_safety else 0
    lateral_adj_combined = [lateral_adj_safety[i] + comfort_offset for i in range(num_points)] if num_points > 0 else []

    # Clamp combined adjustment to safe limits
    MAX_TOTAL_LAT_ADJ = MAX_LAT_ADJ_SAFETY + MAX_LAT_ADJ_COMFORT  # 0.9m max
    lateral_adj_combined = [max(-MAX_TOTAL_LAT_ADJ, min(MAX_TOTAL_LAT_ADJ, adj)) for adj in lateral_adj_combined]

    # Build enhanced trajectory message
    msg = messaging.new_message('enhancedTrajectory')
    enhanced_traj = msg.enhancedTrajectory

    # Copy base trajectory from modelV2
    enhanced_traj.t = list(model_v2.position.t) if model_v2.position.t else []
    enhanced_traj.x = list(model_v2.position.x) if model_v2.position.x else []

    # Apply lateral adjustments (collision avoidance + comfort offset)
    enhanced_traj.y = [
      model_v2.position.y[i] + lateral_adj_combined[i] if i < len(lateral_adj_combined) else model_v2.position.y[i]
      for i in range(len(model_v2.position.y))
    ] if model_v2.position.y else []

    # Apply speed adjustments (collision avoidance only)
    enhanced_traj.v = [
      model_v2.velocity.x[i] + speed_adj_safety[i] if i < len(speed_adj_safety) else model_v2.velocity.x[i]
      for i in range(len(model_v2.velocity.x))
    ] if model_v2.velocity.x else []

    # Set adjustment metadata
    enhanced_traj.lateralAdjustment = lateral_adj_combined
    enhanced_traj.speedAdjustment = speed_adj_safety
    enhanced_traj.numObjectsConsidered = len(tracked_objects)

    self.pm.send('enhancedTrajectory', msg)

  def run(self):
    while True:
      self.update()

def main():
  StarD().run()

if __name__ == "__main__":
  main()
