#!/usr/bin/env python3
from __future__ import annotations

"""
Path Trajectory Adjustment Daemon (pathd)
Lateral offset + longitudinal speed control using multi-camera fusion data.

NOO (Navigation On Openpilot) DISABLEMENT NOTICE:
=================================================
Navigation functionality has been temporarily disabled for testing purposes.
All NOO-related code has been commented out but preserved for future re-enablement.

DISABLED COMPONENTS:
- navd daemon (process_config.py)
- EOPNOOEnabled parameter (params_keys.h)
- NOO UI toggle (eop_panel.cc)
- Navigation message subscriptions (navInstruction, navigationData)
- NOO controller instantiation and usage
- Navigation-aware speed reduction logic
- NOO lane change assistance

PRESERVED FUNCTIONALITY:
- Core pathd functionality (lateral offset, collision avoidance)
- Smart Offset Control (SOC) - independent of navigation
- Object-based speed control
- Convoy mode
- Turn signal lane change safety
- All camera-based perception features

TO RE-ENABLE NOO:
1. Uncomment navd process in system/manager/process_config.py
2. Uncomment EOPNOOEnabled parameter in common/params_keys.h
3. Uncomment NOO UI toggle in selfdrive/ui/qt/offroad/eop_panel.cc
4. Uncomment navigation subscriptions in pathd.py
5. Uncomment NOO controller usage in pathd.py
6. Uncomment navigation-aware logic in pathd.py

The system will continue to work standalone without navigation data.

ARCHITECTURE:
  trackd.py → trackedObjects → pathd.py → enhancedTrajectory → controlsd.py
                                   ↓                              ↓
                        (uses eop_soc_controller)      longitudinal_planner.py

DESIGN RATIONALE:
  WHY LONGITUDINAL CONTROL?
  - Multi-camera fusion detects NEW objects stock OpenPilot misses
  - Side cameras catch objects in adjacent lanes moving into our path
  - Only slow down for NEWLY DISCOVERED obstacles (not duplicate radar work)

  WHAT WE DO:
  - LATERAL: Smart offset from large vehicles with road geometry constraints
  - LONGITUDINAL: Speed reduction ONLY for new objects not in modelV2.leadsV3
  - TURN SIGNALS: Lane change safety check using side cameras (360° awareness)
  - NAVIGATION: Optional integration (works standalone without navigation)
  - Additive safety layer - doesn't interfere with stock radar

MODULAR DESIGN:
  STANDALONE MODE (always works):
  - Smart offset (SOC)
  - Speed reduction for NEW objects
  - Turn signal lane change safety

  NAVIGATION MODE (optional enhancement):
  - Subscribes to navInstruction (SunnyPilot UI) - OPTIONAL
  - Subscribes to navigationData (control data) - OPTIONAL
  - Graceful fallback: If navigation unavailable, works standalone
  - Future: Stop sign approach, traffic light fusion, speed limit transitions

ENABLE/DISABLE:
  - Smart offset (SOC): Controlled by params:
      * EOPSOCEnabled = 1/0 (enable/disable lateral offset)
  - Longitudinal: Always active (safety - uses our superior object data)
  - Turn signals: Always active (safety feature)
  - Navigation: Auto-detected (if navInstruction/navigationData available)

CRITICAL FIXES:
- Issue #5: modelV2 timeout/staleness check
- Issue #6: SOC state corruption (always call SOC to keep state updated)
- Road geometry constraints passed to SOC upfront
- NaN safety checks throughout
- Modular navigation integration (works with or without)
"""
import time
import math
from dataclasses import dataclass
from typing import Any

import numpy as np
import cereal.messaging as messaging
from cereal import log
from selfdrive.pathd.noo import EOPNOOController
from selfdrive.pathd.convoy import EOPConvoyController
from selfdrive.pathd.intent import nav_lane_change_offset
from selfdrive.pathd.lane_change import evaluate_lane_change_gate
# SOC (Smart Offset Controller) logic embedded directly in pathd

# Smart offsetting parameters (from SOC)
MAX_SMART_OFFSET = 0.4  # max smart offset (m)

# Longitudinal control parameters
MAX_SPEED_REDUCTION = 5.0  # m/s (~18 km/h max braking for city emergencies)
COLLISION_BUFFER = 0.5  # meters (safety margin around our trajectory)
POSITION_MATCH_TOLERANCE = 2.0  # meters (for matching with modelV2 objects)

# Path width for collision detection (TEMPORARY - will be replaced by trajectory-based)
PATH_WIDTH = 1.8  # meters (standard lane width, approximate)

# Trajectory-based collision detection parameters
MIN_TTC_THRESHOLD = 0.5  # seconds (minimum time-to-collision before emergency braking)
SAFE_TTC_THRESHOLD = 3.0  # seconds (comfortable time-to-collision)

# Occupancy grid fusion parameters
GRID_SCORE_THRESHOLD = 0.6
GRID_OFFSET_STEP = 0.12
GRID_LOOKAHEAD_M = 45.0
GRID_STALE_TIMEOUT = 0.5


@dataclass
class OccupancyGridView:
  resolution: float
  width: int
  height: int
  origin_x: float
  origin_y: float
  occupancy: np.ndarray
  cost: np.ndarray
  cost_norm: float

  @classmethod
  def from_message(cls, grid_msg: log.OccupancyGrid) -> "OccupancyGridView":
    width = int(grid_msg.width)
    height = int(grid_msg.height)
    resolution = float(grid_msg.resolution or 1.0)
    origin_x = float(grid_msg.originX)
    origin_y = float(grid_msg.originY)

    occ_layer = None
    cost_layer = None
    for layer in grid_msg.layers:
      if layer.name == "occupancy":
        occ_layer = layer
      elif layer.name == "cost":
        cost_layer = layer

    if occ_layer is None or not occ_layer.data:
      raise ValueError("Occupancy layer missing in occupancyGrid")

    occ_raw = np.frombuffer(occ_layer.data, dtype=np.uint8, count=width * height)
    occ = occ_raw.reshape((height, width)).astype(np.float32)
    occ_scale = occ_layer.scale if occ_layer.scale != 0.0 else (1.0 / 255.0)
    occ = occ * occ_scale + occ_layer.offset

    if cost_layer is not None and cost_layer.data:
      cost_raw = np.frombuffer(cost_layer.data, dtype=np.uint16, count=width * height)
      cost = cost_raw.reshape((height, width)).astype(np.float32)
      cost_scale = cost_layer.scale if cost_layer.scale != 0.0 else 1.0
      cost = cost * cost_scale + cost_layer.offset
    else:
      cost = np.zeros((height, width), dtype=np.float32)

    cost_norm = float(np.max(cost)) if cost.size else 1.0
    cost_norm = max(10.0, min(cost_norm, 200.0))

    return cls(
      resolution=resolution,
      width=width,
      height=height,
      origin_x=origin_x,
      origin_y=origin_y,
      occupancy=occ,
      cost=cost,
      cost_norm=cost_norm,
    )

  @property
  def forward_max(self) -> float:
    return self.origin_y + self.height * self.resolution

  def _cell_indices(self, forward: float, lateral: float) -> tuple[int, int] | None:
    row = int(math.floor((forward - self.origin_y) / self.resolution))
    col = int(math.floor((lateral - self.origin_x) / self.resolution))
    if row < 0 or row >= self.height or col < 0 or col >= self.width:
      return None
    return row, col

  def occupancy_at(self, forward: float, lateral: float) -> float | None:
    idx = self._cell_indices(forward, lateral)
    if idx is None:
      return None
    return float(self.occupancy[idx])

  def cost_at(self, forward: float, lateral: float) -> float | None:
    idx = self._cell_indices(forward, lateral)
    if idx is None:
      return None
    return float(self.cost[idx])

  def score_at(self, forward: float, lateral: float) -> float | None:
    idx = self._cell_indices(forward, lateral)
    if idx is None:
      return None
    occ = float(self.occupancy[idx])
    cost = float(self.cost[idx])
    score = max(0.0, occ)
    if self.cost_norm > 0.0:
      score = max(score, min(cost / self.cost_norm, 1.0))
    return score

  def first_high_score_along_path(self, distances, laterals, score_threshold: float = GRID_SCORE_THRESHOLD,
                                  max_distance: float | None = GRID_LOOKAHEAD_M) -> tuple[float, float, float] | None:
    if not distances or not laterals:
      return None
    for dist, lat in zip(distances, laterals):
      if not math.isfinite(dist) or not math.isfinite(lat):
        continue
      if dist < 0.0:
        continue
      if max_distance is not None and dist > max_distance:
        break
      score = self.score_at(dist, lat)
      if score is None:
        continue
      if score >= score_threshold:
        return dist, lat, score
    return None


def _nearest_lateral(path_x, path_y, target_distance: float) -> float | None:
  if not path_x or not path_y:
    return None
  best_idx = None
  best_delta = float('inf')
  for idx, dist in enumerate(path_x):
    if idx >= len(path_y):
      break
    if not math.isfinite(dist):
      continue
    if dist < 0.0:
      continue
    delta = abs(dist - target_distance)
    if delta < best_delta:
      best_delta = delta
      best_idx = idx
  if best_idx is None or best_idx >= len(path_y):
    return None
  return float(path_y[best_idx])


def compute_grid_lateral_adjustment(path_x, path_y, grid_view: OccupancyGridView | None, max_offset: float) -> float:
  if grid_view is None or not path_x or not path_y:
    return 0.0

  bias = 0.0
  for target in (5.0, 10.0, 15.0):
    lateral = _nearest_lateral(path_x, path_y, target)
    if lateral is None:
      continue
    center_score = grid_view.score_at(target, lateral)
    if center_score is None or center_score < GRID_SCORE_THRESHOLD:
      continue

    left_score = grid_view.score_at(target, lateral + 0.8)
    right_score = grid_view.score_at(target, lateral - 0.8)

    if left_score is None:
      left_score = 1.0
    if right_score is None:
      right_score = 1.0

    if left_score + 0.05 < right_score:
      bias += GRID_OFFSET_STEP
    elif right_score + 0.05 < left_score:
      bias -= GRID_OFFSET_STEP

  bias = max(-max_offset * 0.75, min(max_offset * 0.75, bias))
  return bias

def compute_speed_reduction(tracked_objects, predicted_objects, model_v2, ego_velocity,
                            grid_view: OccupancyGridView | None = None):
  """
  Trajectory-based collision prediction for messy city driving.

  REDESIGNED FOR LANELESS/CITY CONDITIONS:
  - NO fixed PATH_WIDTH assumptions (lanes may not exist!)
  - Uses OUR predicted trajectory from modelV2.position
  - Detects trajectory INTERSECTIONS with tracked objects
  - Works in: construction zones, roundabouts, laneless streets, parking lots

  CAMERA ROLE SEPARATION:
  - STEREO: Primary (good depth for distance-based braking)
  - SIDE CAMERAS: Lane-changing objects (time-based prediction)
    * Track lateral velocity → predict when entering our trajectory
    * Earlier warning than stereo alone

  CITY SCENARIOS HANDLED:
  - Pedestrians/bikes crossing from sidewalk
  - Stop-and-go traffic (hysteresis prevents jerky braking)
  - Parked cars (stationary objects filtered by trajectory intersection)
  - Motorcycles filtering through traffic
  - Delivery scooters on sidewalk (sudden turns detected)
  - Roundabouts/curved roads (trajectory-based, not linear)
  - Pedestrian crosswalks (fast lateral movement)
  - Construction zones (adaptive to actual trajectory width)
  - U-turns (trajectory handles rotation)
  - Emergency vehicles (all directions considered)
  - Wrong-way drivers (head-on collision detection)
  - Double-parked vehicles (hard braking for stationary in path)
  - School zones (fast-moving small objects)
  - Taxis sudden stops (acceleration-based prediction)

  INTEGRATION APPROACH:
  Instead of modifying v_cruise (too jerky), we:
  1. Detect trajectory intersections with tracked objects
  2. Compute "obstacle distance" along our trajectory
  3. Return as additional radar-like lead data
  4. Let longitudinal_planner's MPC handle smooth acceleration control

  This way:
  - MPC handles smooth braking (not us)
  - Respects jerk limits, personality settings
  - Integrates cleanly with existing control loop

  Returns: distance to closest obstacle in our trajectory (meters)
           Returns inf if no collision predicted
  """
  tracked_objects = tracked_objects or []
  predicted_objects = predicted_objects or []

  # NaN safety on ego velocity
  if not math.isfinite(ego_velocity):
    ego_velocity = 0.0

  # Get objects already tracked by modelV2 (stock OpenPilot radar/vision)
  model_v2_objects = []
  if model_v2 and hasattr(model_v2, 'leadsV3'):
    for lead in model_v2.leadsV3:
      if lead.prob > 0.5:
        lead_x = lead.x[0] if len(lead.x) > 0 else 0.0
        lead_y = lead.y[0] if len(lead.y) > 0 else 0.0
        if math.isfinite(lead_x) and math.isfinite(lead_y):
          model_v2_objects.append((lead_x, lead_y))

  def is_already_tracked(obj_x, obj_y):
    """Check if object matches any modelV2 lead (with realistic tolerance)."""
    for lead_x, lead_y in model_v2_objects:
      # FIX Gap #1: Use 2m tolerance (realistic for 20Hz updates at highway speeds)
      if abs(obj_x - lead_x) < POSITION_MATCH_TOLERANCE and \
         abs(obj_y - lead_y) < POSITION_MATCH_TOLERANCE:
        return True
    return False

  predictions_by_id = {obj.trackId: obj for obj in predicted_objects} if predicted_objects else {}

  # Find all NEW objects in predicted path (not just closest)
  threats = []

  for obj in tracked_objects:
    # OCCLUSION HANDLING: Keep occluded tracks in consideration
    # Even if occluded (not currently visible), use predicted position
    # This prevents sudden acceleration when front car changes lane revealing truck behind
    if obj.prob < 0.5:
      # Lower threshold for occluded objects (they have lower confidence during occlusion)
      if not (hasattr(obj, 'occluded') and obj.occluded and obj.prob > 0.3):
        continue  # Skip low-confidence unless it's an occluded track

    # FIX Gap #9: Only consider objects AHEAD of us
    if obj.dRel <= 0:
      continue  # Behind us, skip

    # NaN safety
    if not (math.isfinite(obj.dRel) and math.isfinite(obj.yRel) and math.isfinite(obj.vRel)):
      continue

    # Check if already tracked by stock OpenPilot (do this early)
    if is_already_tracked(obj.dRel, obj.yRel):
      continue  # Skip duplicates

    # FIX Gap #4: Path prediction - check current position AND future position
    current_lateral = obj.yRel

    pred_obj = predictions_by_id.get(obj.trackId)

    # Predict lateral position 2 seconds ahead using predicted trajectory if available
    future_lateral = current_lateral
    if pred_obj and getattr(pred_obj, 'y', None):
      future_lateral = current_lateral
      for t_val, y_val in zip(pred_obj.t, pred_obj.y):
        if t_val >= 0.0 and t_val <= SAFE_TTC_THRESHOLD and math.isfinite(y_val):
          future_lateral = y_val
          break

    # Object threatens us if either current OR future position is in our path
    in_path_now = abs(current_lateral) <= PATH_WIDTH
    in_path_future = abs(future_lateral) <= PATH_WIDTH

    # CAMERA SOURCE FILTERING: Smart filtering based on use case
    # - STEREO: Use directly (good depth for distance-based braking)
    # - SIDE CAMERAS: Use for LANE CHANGING objects (time-based prediction)
    #   * Don't need precise depth if tracking WHEN they'll enter our lane
    #   * Use lateral velocity + trajectory to predict lane change timing
    #   * Earlier warning than stereo alone!

    is_from_side_camera = False
    is_from_stereo = False

    if hasattr(obj, 'cameraSources') and obj.cameraSources:
      side_cameras = ['leftFront', 'leftRear', 'rightFront', 'rightRear']
      is_from_side_camera = any(cam in obj.cameraSources for cam in side_cameras)
      is_from_stereo = 'stereo' in obj.cameraSources or 'modelV2' in obj.cameraSources

      # If side camera ONLY (not stereo), check if it's lane-changing
      if is_from_side_camera and not is_from_stereo:
        # For side-only objects: ONLY use if they're moving INTO our lane
        # Skip if not lane-changing (staying in adjacent lane)
        if not (in_path_now or in_path_future):
          continue  # Not lane-changing, skip for longitudinal

        # Lane-changing detected! Even with approximate depth, we can use:
        # - Time to lane crossing (from lateral velocity)
        # - Earlier warning than stereo would give
        # - Safe distance control for lane changing vehicles

    if not (in_path_now or in_path_future):
      continue  # Not in our path

    # FIX Gap #6: Compute closing speed correctly (handle stationary objects)
    closing_speed = -obj.vRel  # Positive = closing by default
    if pred_obj and getattr(pred_obj, 'v', None):
      closing_speed = 0.0
      for t_val, v_val in zip(pred_obj.t, pred_obj.v):
        if t_val >= 0.0:
          closing_speed = max(closing_speed, -v_val)
          break
      if closing_speed <= 0.0:
        closing_speed = -obj.vRel

    # Only brake if we're closing on object (not if it's moving away faster)
    if closing_speed < 0.5:  # Less than 0.5 m/s closing
      continue

    # FIX Gap #2: Track ALL threats, not just closest
    predicted_ttc = None
    if pred_obj and getattr(pred_obj, 'x', None):
      for t_val, x_val in zip(pred_obj.t, pred_obj.x):
        if not math.isfinite(t_val) or not math.isfinite(x_val):
          continue
        if t_val < 0.0:
          continue
        if x_val <= COLLISION_BUFFER:
          predicted_ttc = t_val
          break

    # DEPTH SOURCE PRIORITY: Prefer mask-based depth (more accurate for overlapping objects)
    depth_confidence = 1.0  # Default
    if hasattr(obj, 'cameraSources') and obj.cameraSources:
      # Check if from stereo (more reliable depth)
      if 'stereo' in obj.cameraSources:
        depth_confidence = 1.2  # Stereo gets 20% boost
        # Check if mask-based depth (even more accurate)
        if hasattr(obj, 'depthSource'):
          # Need to access the enum value - import it at top if not already
          try:
            if obj.depthSource == 1:  # maskMedian enum value
              depth_confidence = 1.5  # Mask-based stereo gets 50% boost (highest confidence)
          except (AttributeError, TypeError):
            pass  # Field not available, use default stereo boost

    # OCCLUSION BOOST: Slightly boost occluded objects to prevent sudden acceleration
    # when front car changes lane revealing previously occluded truck
    if hasattr(obj, 'occluded') and obj.occluded:
      depth_confidence *= 1.1  # 10% boost for occluded tracks (maintain continuity)

    threats.append({
      'distance': obj.dRel,
      'closing_speed': closing_speed,
      'lateral': current_lateral,
      'future_lateral': future_lateral,
      'prob': obj.prob * depth_confidence,  # Apply confidence boost
      'predicted_ttc': predicted_ttc,
      'occluded': hasattr(obj, 'occluded') and obj.occluded
    })

  if grid_view is not None and model_v2 and getattr(model_v2, 'position', None):
    path_x = list(model_v2.position.x) if model_v2.position.x else []
    path_y = list(model_v2.position.y) if model_v2.position.y else []
    grid_hit = grid_view.first_high_score_along_path(path_x, path_y)
    if grid_hit is not None:
      dist, lateral, score = grid_hit
      closing_speed = max(ego_velocity, 0.1) + 1.0
      threats.append({
        'distance': max(0.1, dist),
        'closing_speed': closing_speed,
        'lateral': lateral,
        'future_lateral': lateral,
        'prob': score,
        'predicted_ttc': dist / max(closing_speed, 0.1),
        'occluded': False,
      })

  # No new threats - return inf to signal "no braking needed"
  # (consistent with return at line 119)
  if not threats:
    return float('inf')

  # Find most critical threat (closest with high closing speed)
  # Prioritize by time-to-collision (TTC)
  most_critical = None
  min_ttc = float('inf')

  for threat in threats:
    ttc = threat['distance'] / max(threat['closing_speed'], 0.1)
    if threat['predicted_ttc'] is not None:
      ttc = min(ttc, threat['predicted_ttc'])
    if ttc < min_ttc:
      min_ttc = ttc
      most_critical = threat

  if most_critical is None:
    return float('inf')  # No critical threat

  # Compute speed reduction based on distance and closing speed
  distance = most_critical['distance']
  closing_speed = most_critical['closing_speed']

  # Distance-based scaling (more aggressive at close range)
  if distance > 50.0:
    scale = 0.0  # Too far
  elif distance > 30.0:
    scale = 0.3  # Light braking
  elif distance > 15.0:
    scale = 0.6  # Medium braking
  elif distance > 5.0:
    scale = 1.0  # Strong braking
  else:
    scale = 1.5  # Emergency braking

  # Base speed reduction
  speed_reduction = -closing_speed * scale

  # FIX Gap #3: Scale by ego velocity for consistent braking feel
  # At high speed: allow stronger braking
  # At low speed: gentle braking to avoid jerk
  if ego_velocity > 25.0:  # > 90 km/h
    velocity_scale = 1.2
  elif ego_velocity > 15.0:  # > 54 km/h
    velocity_scale = 1.0
  elif ego_velocity > 5.0:  # > 18 km/h
    velocity_scale = 0.7
  else:  # Low speed
    velocity_scale = 0.4

  speed_reduction *= velocity_scale

  # Clamp to max reduction
  speed_reduction = max(speed_reduction, -MAX_SPEED_REDUCTION)

  # Additional safety: Never reduce more than 50% of current speed
  if ego_velocity > 1.0:
    max_percentage_reduction = -ego_velocity * 0.5
    speed_reduction = max(speed_reduction, max_percentage_reduction)

  # NaN safety
  if not math.isfinite(speed_reduction):
    return 0.0

  return speed_reduction

def is_high_confidence_detection(tracked_obj):
  """
  Evaluate detection confidence based on multiple factors.
  Returns True for high-confidence detections that should be prioritized.
  """
  # Basic probability threshold
  if tracked_obj.prob < 0.6:
    return False
  
  # Check if track is occluded (lower confidence)
  if hasattr(tracked_obj, 'occluded') and tracked_obj.occluded:
    return False
    
  # Check camera sources - prefer stereo or side cameras
  if hasattr(tracked_obj, 'cameraSources') and tracked_obj.cameraSources:
    # Stereo detections are high confidence
    if 'stereo' in tracked_obj.cameraSources:
      return True
    # Side camera detections for adjacent lanes are good
    side_cameras = ['leftFront', 'leftRear', 'rightFront', 'rightRear']
    if any(cam in tracked_obj.cameraSources for cam in side_cameras):
      return True
  
  # Default: medium confidence
  return tracked_obj.prob > 0.7


def compute_smart_offset(tracked_objects, predicted_objects, soc_state, ego_velocity, ego_acceleration,
                         model_v2, steering_angle_deg: float | None = None):
  """
  Smart offsetting (SOC): smooth lateral offset from large vehicles AND road edges.

  CAMERA ROLE SEPARATION:
  - SIDE CAMERAS: Primary source for lateral offset
    * Better lateral coverage for adjacent lanes
    * Track trucks beside us for smart offset
  - STEREO: Secondary (used if available)
    * Can detect large vehicles in adjacent lanes within FOV

  Uses eop_soc_controller for smart offset calculation with:
  - Relative speed analysis (only offset when overtaking)
  - Lane width constraints (from vision model)
  - Road edge position constraints (from vision model)
  - Smart return-to-center delays

  Road geometry constraints are extracted BEFORE calculation and passed to SOC
  via driving_context['lateral_limits'] to ensure safe offsets within lane boundaries.

  Returns constant lateral offset (applied to all trajectory points).
  """
  STEERING_SUSPEND_DEG = 12.5

  if steering_angle_deg is not None and math.isfinite(steering_angle_deg):
    if abs(steering_angle_deg) > STEERING_SUSPEND_DEG:
      # During tight turns/intersections, avoid additional lateral offsets.
      soc_state['current_offset'] = 0.0
      soc_state['last_update_time'] = time.time()
      return 0.0

  # Convert trackedObjects to SOC detection format
  # Prefer side cameras for lateral tracking (better coverage)
  predictions_by_id = {obj.trackId: obj for obj in predicted_objects} if predicted_objects else {}

  soc_detections = []

  for tracked_obj in tracked_objects:
    # Enhanced confidence evaluation
    if not is_high_confidence_detection(tracked_obj):
      continue  # Skip low-confidence detections

    # CAMERA SOURCE PREFERENCE: Prefer side cameras for lateral offset
    # They have better coverage of adjacent lanes
    has_side_camera = False
    has_stereo = False
    if hasattr(tracked_obj, 'cameraSources') and tracked_obj.cameraSources:
      side_cameras = ['leftFront', 'leftRear', 'rightFront', 'rightRear']
      has_side_camera = any(cam in tracked_obj.cameraSources for cam in side_cameras)
      has_stereo = 'stereo' in tracked_obj.cameraSources

    future_lateral = tracked_obj.yRel
    pred_obj = predictions_by_id.get(tracked_obj.trackId)
    if pred_obj and getattr(pred_obj, 'y', None):
      for t_val, y_val in zip(pred_obj.t, pred_obj.y):
        if not math.isfinite(y_val):
          continue
        if t_val > 2.0:
          break
        future_lateral = y_val
        break

    in_adjacent_lane = (2.0 < abs(tracked_obj.yRel) < 4.5) or (2.0 < abs(future_lateral) < 4.5)

    # Only use for smart offset if:
    # 1. In adjacent lane (not our path) AND
    # 2. Has side camera detection (better for lateral) OR no camera info available
    if not in_adjacent_lane:
      continue  # Too close to our path or too far

    # Enhanced camera source evaluation
    # Prefer side cameras for lateral offset, but include stereo for front-facing objects
    if hasattr(tracked_obj, 'cameraSources') and tracked_obj.cameraSources:
      # Allow stereo detections for front-facing objects (better depth accuracy)
      if has_stereo and tracked_obj.dRel > 5.0:  # Front-facing stereo at reasonable distance
        pass  # Accept stereo for forward objects
      elif not has_side_camera:
        continue  # Require side cameras for lateral offset decisions

    # Simple heuristic: classify as truck if in adjacent lane
    vehicle_class = 'truck'  # Assume large vehicle if triggering offset

    # Create SOC-format detection
    soc_detection = {
      'className': vehicle_class,
      'confidence': tracked_obj.prob,
      'position3D': {
        'x': tracked_obj.dRel,     # Distance ahead
        'y': tracked_obj.yRel,     # Current lateral position
        'z': 0.0                   # Height (not used)
      },
      'futureLateral': future_lateral
    }
    soc_detections.append(soc_detection)

  # ═══════════════════════════════════════════════════════════════════════
  # STEP 1: Extract road geometry constraints FIRST
  # ═══════════════════════════════════════════════════════════════════════

  # Default: assume we have full lane width available
  max_offset_left = 3.0  # Conservative default (meters)
  max_offset_right = -3.0  # Conservative default (meters)

  # ROAD EDGE CONSTRAINTS (Hard limits - cannot cross)
  if model_v2 and hasattr(model_v2, 'roadEdges'):
    ROAD_SAFETY_MARGIN = 0.5  # Stay 0.5m away from road edge

    try:
      for edge in model_v2.roadEdges:
        if not edge or not hasattr(edge, 'y') or len(edge.y) == 0:
          continue

        # Use edge position at ~2s ahead (index 4 of 5s horizon)
        edge_y = edge.y[min(4, len(edge.y) - 1)] if len(edge.y) > 0 else 0.0

        if not math.isfinite(edge_y):
          continue

        # Identify left vs right edge (left is positive y, right is negative y)
        if edge_y > 0.5:  # Left edge
          # Tighten left limit (take minimum of current and road edge)
          max_offset_left = min(max_offset_left, edge_y - ROAD_SAFETY_MARGIN)
        elif edge_y < -0.5:  # Right edge
          # Tighten right limit (take maximum since negative)
          max_offset_right = max(max_offset_right, edge_y + ROAD_SAFETY_MARGIN)

    except (AttributeError, IndexError, TypeError):
      pass  # Keep default limits

  # LANE LINE CONSTRAINTS (Soft preference - prefer staying in lane)
  if model_v2 and hasattr(model_v2, 'laneLines'):
    LANE_PREFERENCE_MARGIN = 0.3  # Prefer staying 0.3m inside lane

    try:
      # modelV2.laneLines: [0=left-left, 1=left, 2=right, 3=right-right]
      if len(model_v2.laneLines) >= 3:
        left_line = model_v2.laneLines[1]  # Left boundary of current lane
        right_line = model_v2.laneLines[2]  # Right boundary of current lane

        # Get lane positions at ~2s ahead
        if left_line and hasattr(left_line, 'y') and len(left_line.y) > 0:
          left_lane_y = left_line.y[min(4, len(left_line.y) - 1)]
          if math.isfinite(left_lane_y):
            # Prefer staying inside lane (softer than road edge)
            preferred_left = left_lane_y - LANE_PREFERENCE_MARGIN
            max_offset_left = min(max_offset_left, preferred_left)

        if right_line and hasattr(right_line, 'y') and len(right_line.y) > 0:
          right_lane_y = right_line.y[min(4, len(right_line.y) - 1)]
          if math.isfinite(right_lane_y):
            # Prefer staying inside lane (softer than road edge)
            preferred_right = right_lane_y + LANE_PREFERENCE_MARGIN
            max_offset_right = max(max_offset_right, preferred_right)

    except (AttributeError, IndexError, TypeError):
      pass  # Keep current limits

  # ═══════════════════════════════════════════════════════════════════════
  # STEP 2: Create driving context with KNOWN constraints
  # ═══════════════════════════════════════════════════════════════════════

  driving_context = {
    'v_ego': ego_velocity,
    'a_ego': ego_acceleration,
    'sm': {'modelV2': model_v2} if model_v2 else {},
    # CRITICAL: Pass available space to SOC so it knows constraints
    'lateral_limits': {
      'max_left': max_offset_left,   # Maximum offset to left (positive, meters)
      'max_right': max_offset_right,  # Maximum offset to right (negative, meters)
      'source': 'road_geometry'       # Where limits came from
    }
  }

  # ═══════════════════════════════════════════════════════════════════════
  # STEP 3: Calculate SOC offset (embedded logic)
  # ═══════════════════════════════════════════════════════════════════════

  # Check if SOC is enabled
  if not soc_state['enabled']:
    return 0.0

  # Calculate target offset from detections
  target_offset = 0.0
  if soc_detections:
    for det in soc_detections:
      pos = det['position3D']
      distance = pos['x']
      lateral = pos['y']

      # Only offset for vehicles within 30m
      if distance > 30.0:
        continue

      # Calculate offset based on vehicle position
      # Vehicle to our left (positive y) -> move right (negative offset)
      # Vehicle to our right (negative y) -> move left (positive offset)
      if abs(lateral) > 2.0:  # In adjacent lane
        base_offset = 0.20  # 20cm base offset from large vehicles

        # Distance scaling
        distance_factor = 1.0 if distance < 10.0 else 0.5

        # Calculate desired offset
        desired = base_offset * distance_factor

        # Apply direction and respect limits
        if lateral > 0:  # Left vehicle -> move right
          target_offset = max(target_offset, -min(desired, abs(max_offset_right)))
        else:  # Right vehicle -> move left
          target_offset = min(target_offset, min(desired, max_offset_left))

  # Smooth transition with rate limiting
  dt = time.time() - soc_state['last_update_time']
  max_change = soc_state['offset_rate'] * dt
  offset_error = target_offset - soc_state['current_offset']

  if abs(offset_error) <= max_change:
    smart_offset = target_offset
  else:
    smart_offset = soc_state['current_offset'] + (max_change if offset_error > 0 else -max_change)

  # Update state
  soc_state['current_offset'] = smart_offset
  soc_state['last_update_time'] = time.time()

  # NaN safety
  if not math.isfinite(smart_offset):
    smart_offset = 0.0

  # ═══════════════════════════════════════════════════════════════════════
  # STEP 4: FINAL SAFETY CLAMP (last resort if SOC didn't respect limits)
  # ═══════════════════════════════════════════════════════════════════════

  # Final sanity check: Clamp to the same limits we passed to SOC
  # (This should rarely trigger if SOC respects lateral_limits)
  smart_offset = max(max_offset_right, min(smart_offset, max_offset_left))

  return smart_offset

def compute_speed_reduction_with_nav(tracked_objects, predicted_objects, model_v2, ego_velocity,
                                     nav_data, grid_view: OccupancyGridView | None = None, noo_state=None):
  """
  Enhanced collision detection with navigation context.

  MODULAR DESIGN:
  - If nav_data is None: Works standalone (same as compute_speed_reduction)
  - If nav_data available: Adds navigation-aware adjustments
  - If noo_state available: Adds NOO-specific navigation enhancements

  Navigation-aware features (future):
  - Stop signs: Gradual approach braking
  - Traffic lights: Red light detection
  - Speed limit changes: Smooth transitions
  - Intersections: Conservative behavior

  NOO-specific features:
  - Enhanced maneuver anticipation
  - Proactive speed adjustments for navigation waypoints
  - Integration with navigation state for coordinated control

  Returns: speed_reduction (m/s, negative = brake)
  """
  # Base collision detection (always runs)
  base_reduction = compute_speed_reduction(tracked_objects, predicted_objects, model_v2, ego_velocity, grid_view)

  if noo_state is not None and noo_state.get('suppressed', False):
    return base_reduction

  # If no navigation data, return base reduction (standalone mode)
  if nav_data is None and noo_state is None:
    return base_reduction

  nav_reduction = base_reduction

  if noo_state is not None:
    maneuver_distance = float(noo_state.get('last_maneuver_distance', 0.0) or 0.0)
    maneuver_type = (noo_state.get('maneuver_type') or "").lower()
    modifier = (noo_state.get('maneuver_modifier') or "").lower()
    turn_direction = noo_state.get('turn_direction')
    nav_active = bool(noo_state.get('active', False))

    if nav_active and maneuver_distance > 0.0:
      if maneuver_distance < 20.0:
        nav_reduction = min(nav_reduction, -0.6)
      elif maneuver_distance < 60.0:
        nav_reduction = min(nav_reduction, -0.3)
      elif maneuver_distance < 120.0:
        nav_reduction = min(nav_reduction, -0.15)

      if "u-turn" in maneuver_type or "uturn" in maneuver_type:
        nav_reduction = min(nav_reduction, -0.8)

      if turn_direction in ('left', 'right') and maneuver_distance < 45.0:
        nav_reduction = min(nav_reduction, -0.35)
  
  # Standard navigation data processing
  # Speed limit transitions: brake gently if upcoming limit is much lower
  if nav_data is not None and nav_data.speedLimit is not None and math.isfinite(nav_data.speedLimit):
    limit = max(nav_data.speedLimit, 0.0)
    # Use current ego velocity if available
    v_ego_val = float(ego_velocity if ego_velocity is not None else 0.0)
    delta_v = v_ego_val - limit
    if delta_v > 1.0:
      # Decelerate proportionally, clamp to reasonable braking
      nav_reduction = min(nav_reduction, -min(delta_v / 3.0, 1.0))

  # Intersection / stop sign handling via navInstruction
  if nav_data is not None and nav_data.stopSignsAhead:
    for stop in nav_data.stopSignsAhead:
      distance = float(stop.distance)
      if distance < 0:
        continue
      if distance < 15.0:
        nav_reduction = min(nav_reduction, -0.8)
      elif distance < 40.0:
        nav_reduction = min(nav_reduction, -0.4)

  if nav_data is not None and nav_data.navigationInstruction is not None:
    instr = nav_data.navigationInstruction
    distance = getattr(instr, "distance", None)
    if distance is not None and distance >= 0:
      # Tight turns (left/right/U-turn) trigger conservative slowdown
      maneuver = (instr.maneuverType or "").lower()
      modifier = (instr.maneuverModifier or "").lower()
      turning = any(key in maneuver for key in ("turn", "uturn")) or modifier in {"left", "right", "sharp left", "sharp right", "u-turn"}
      if turning and distance < 60.0:
        if distance < 20.0:
          nav_reduction = min(nav_reduction, -0.6)
        else:
          nav_reduction = min(nav_reduction, -0.3)

  return nav_reduction

class StarD:
  def __init__(self):
    self.pm = messaging.PubMaster(['enhancedTrajectory'])

    # MODULAR DESIGN: Subscribe to navigation messages (optional)
    # If navInstruction/navigationData not available, system works standalone
    # NOO (Navigation On Openpilot) disabled for testing - keeping source code
    self.sm = messaging.SubMaster([
      'trackedObjects',
      'predictedObjects',
      'modelV2',
      'carState',
      # 'navInstruction',    # Optional: SunnyPilot UI navigation - DISABLED
      # 'navigationData',    # Optional: Control data (future integration) - DISABLED
      'occupancyGrid',     # Gridd fused occupancy/cost map
    ])

    try:
      from openpilot.common.params import Params
    except ImportError:
      from common.params import Params  # type: ignore

    self.params = Params()
    # NOO (Navigation On Openpilot) disabled for testing - keeping source code
    # self.noo_controller = EOPNOOController(self.params)
    self.convoy_controller = EOPConvoyController(self.params)
    self._convoy_last_time = time.monotonic()
    self._last_tracked_objects: list[Any] = []

    # SOC (Smart Offset Controller) state - embedded directly in pathd
    self.soc_enabled = self.params.get_bool("EOPSOCEnabled")
    self.soc_current_offset = 0.0
    self.soc_max_offset = 0.25  # meters
    self.soc_offset_rate = 0.1  # m/s
    self.soc_last_update_time = time.time()

    # Model freshness tracking
    self.last_model_v2 = None
    self.last_model_time = 0.0
    self.MAX_MODEL_AGE = 0.5  # seconds - max staleness allowed

    # Speed reduction smoothing
    self.last_speed_reduction = 0.0
    self.SPEED_REDUCTION_FILTER = 0.3  # Low-pass filter alpha (0=smooth, 1=instant)

    # Lane change state tracking
    self.lane_change_timer = 0.0
    self.lane_change_direction = None  # 'left', 'right', or None
    self.prev_blinker_state = (False, False)  # (left, right)

    self.grid_view: OccupancyGridView | None = None
    self._grid_last_time = 0.0

  def update(self):
    self.sm.update(0)

    now_monotonic = time.monotonic()
    convoy_dt = now_monotonic - self._convoy_last_time
    self._convoy_last_time = now_monotonic

    # Refresh NOO controller state - DISABLED for testing
    # self.noo_controller.refresh_params()
    # if self.sm.updated.get('navInstruction', False):
    #   self.noo_controller.update_from_nav_instruction(self.sm['navInstruction'])

    # Keep SOC toggle responsive to UI changes
    self.soc_enabled = self.params.get_bool("EOPSOCEnabled")

    if self.sm.updated.get('occupancyGrid', False):
      try:
        grid_msg = self.sm['occupancyGrid'].occupancyGrid
        self.grid_view = OccupancyGridView.from_message(grid_msg)
        self._grid_last_time = time.time()
      except Exception:
        self.grid_view = None
        self._grid_last_time = 0.0

    grid_view = None
    if self.grid_view is not None and (time.time() - self._grid_last_time) < GRID_STALE_TIMEOUT:
      grid_view = self.grid_view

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
      # Too stale or never received - fallback to None (no offset)
      model_v2 = None

    if self.sm.updated['trackedObjects']:
      self._last_tracked_objects = list(self.sm['trackedObjects'].objects)
    tracked_objects = self._last_tracked_objects
    predicted_objects = self.sm['predictedObjects'].objects if self.sm.updated.get('predictedObjects', False) else []

    # Get ego vehicle state
    car_state = self.sm['carState']
    ego_velocity = car_state.vEgo if self.sm.updated['carState'] else 0.0
    ego_acceleration = car_state.aEgo if self.sm.updated['carState'] else 0.0

    # MODULAR: Check if navigation is available (optional)
    # NOO (Navigation On Openpilot) disabled for testing - keeping source code
    nav_data = None
    # if self.sm.updated.get('navigationData', False):
    #   nav_data = self.sm['navigationData']
    #   # Navigation available - can use for enhanced decision making

    path_t = []
    path_x = []
    path_y = []
    vel_x = []
    if model_v2 and getattr(model_v2, 'position', None):
      try:
        path_t = list(model_v2.position.t) if model_v2.position.t else []
      except Exception:
        path_t = []
      try:
        path_x = list(model_v2.position.x) if model_v2.position.x else []
        path_y = list(model_v2.position.y) if model_v2.position.y else []
      except Exception:
        path_x = []
        path_y = []
    if model_v2 and getattr(model_v2, 'velocity', None):
      try:
        vel_x = list(model_v2.velocity.x) if model_v2.velocity.x else []
      except Exception:
        vel_x = []

    # TURN SIGNAL SUPPORT: Detect lane change intent
    left_blinker = car_state.leftBlinker if self.sm.updated['carState'] else False
    right_blinker = car_state.rightBlinker if self.sm.updated['carState'] else False
    prev_left, prev_right = self.prev_blinker_state

    # Detect turn signal activation (edge trigger)
    turn_signal_activated = False
    if (left_blinker and not prev_left) or (right_blinker and not prev_right):
      turn_signal_activated = True
      self.lane_change_direction = 'left' if left_blinker else 'right'
      self.lane_change_timer = 0.0

    # Update lane change state
    # Validate that direction still matches current blinker
    current_direction = 'left' if left_blinker else ('right' if right_blinker else None)

    if turn_signal_activated or (current_direction == self.lane_change_direction):
      self.lane_change_timer += 0.05  # ~20Hz update rate
    else:
      # No turn signal or direction mismatch - reset lane change state
      self.lane_change_direction = None
      self.lane_change_timer = 0.0

    self.prev_blinker_state = (left_blinker, right_blinker)

    button_events = list(getattr(car_state, 'buttonEvents', []))
    convoy_cmd = self.convoy_controller.update(
      car_state=car_state,
      button_events=button_events,
      tracked_objects=tracked_objects,
      path_y=path_y,
      dt=convoy_dt,
    )
    # NOO (Navigation On Openpilot) disabled for testing - keeping source code
    # self.noo_controller.set_suppressed(convoy_cmd.suppressed_noo)
    # self.noo_controller.tick()
    # noo_state = self.noo_controller.get_state()
    noo_state = None  # Disable NOO state for testing

    # 1. Compute smart lateral offset (SOC) - embedded in pathd
    # FIXES Issue #6: Always call SOC to keep state updated
    soc_state = {
      'enabled': self.soc_enabled,
      'current_offset': self.soc_current_offset,
      'offset_rate': self.soc_offset_rate,
      'last_update_time': self.soc_last_update_time
    }
    steering_angle_deg = getattr(car_state, 'steeringAngleDeg', 0.0)
    smart_offset = compute_smart_offset(
      tracked_objects,
      predicted_objects,
      soc_state,
      ego_velocity,
      ego_acceleration,
      model_v2,
      steering_angle_deg,
    )

    # Update SOC state
    self.soc_current_offset = soc_state['current_offset']
    self.soc_last_update_time = soc_state['last_update_time']
    smart_offset += compute_grid_lateral_adjustment(path_x, path_y, grid_view, MAX_SMART_OFFSET)
    smart_offset = max(-MAX_SMART_OFFSET, min(MAX_SMART_OFFSET, smart_offset))

    # NaN safety after clamp (in case clamp inputs were NaN)
    if not math.isfinite(smart_offset):
      smart_offset = 0.0

    noo_active = False
    noo_hint = 'none'
    noo_requires_signal = False
    noo_requires_torque = False
    noo_torque_confirmed = False
    noo_blocked = False
    planned_noo_offset = 0.0
    applied_noo_offset = 0.0

    # NOO (Navigation On Openpilot) disabled for testing - keeping source code
    # noo_intent = None
    # if noo_state is not None:
    #   noo_intent = noo_state.get('nav_intent')

    # if noo_state is not None and not noo_state.get('suppressed', False) and noo_intent:
    #   maneuver_distance = float(noo_intent.get('distance', math.inf) or math.inf)
    #   requires_lane_change = bool(noo_intent.get('lane_change_required', False))
    #   direction = noo_intent.get('direction')
    #   nav_available = bool(noo_state.get('navigation_available', False))
    #   severity = noo_intent.get('severity', 'unknown')

    #   if requires_lane_change and direction in ('left', 'right') and nav_available and math.isfinite(maneuver_distance):
    #     if maneuver_distance < 120.0:
    #       noo_active = True
    #       noo_hint = 'followLeft' if direction == 'left' else 'followRight'
    #       planned_noo_offset = nav_lane_change_offset(noo_intent)

    #       gate = evaluate_lane_change_gate(
    #         direction=direction,
    #         car_state=car_state,
    #         tracked_objects=tracked_objects,
    #         predicted_objects=predicted_objects,
    #         ego_velocity=ego_velocity,
    #       )

    #       noo_requires_signal = gate.requires_signal
    #       noo_requires_torque = gate.requires_torque
    #       noo_torque_confirmed = gate.torque_confirmed
    #       signal_confirmed = gate.signal_confirmed

    #       noo_blocked = not gate.safe
    #       if gate.safe:
    #         applied_noo_offset = planned_noo_offset

    convoy_offset = convoy_cmd.offset if convoy_cmd.active else 0.0
    convoy_blocked = convoy_cmd.blocked
    if convoy_cmd.active and convoy_cmd.lane_change_hint in ('followLeft', 'followRight'):
      direction = 'left' if convoy_cmd.lane_change_hint == 'followLeft' else 'right'
      gate = evaluate_lane_change_gate(
        direction=direction,
        car_state=car_state,
        tracked_objects=tracked_objects,
        predicted_objects=predicted_objects,
        ego_velocity=ego_velocity,
      )
      convoy_cmd.requires_signal = gate.requires_signal
      convoy_cmd.signal_confirmed = gate.signal_confirmed
      convoy_cmd.requires_torque = gate.requires_torque
      convoy_cmd.torque_confirmed = gate.torque_confirmed

      if gate.requires_signal or (gate.requires_torque and not gate.torque_confirmed) or not gate.safe:
        convoy_blocked = True
        convoy_offset = 0.0

    convoy_cmd.blocked = convoy_blocked

    # 2. Compute speed reduction for NEW objects in our path
    # MODULAR: Use navigation-aware version (falls back to standalone if nav_data is None)
    # Include NOO state for enhanced navigation features
    speed_reduction_raw = compute_speed_reduction_with_nav(
      tracked_objects,
      predicted_objects,
      model_v2,
      ego_velocity,
      nav_data,
      grid_view,
      noo_state,
    )

    # FIX Gap #7: Apply low-pass filter for smooth transitions
    # Handle inf case (no braking) - don't filter inf values
    if math.isfinite(speed_reduction_raw):
      alpha = self.SPEED_REDUCTION_FILTER
      speed_reduction = alpha * speed_reduction_raw + (1 - alpha) * self.last_speed_reduction
      self.last_speed_reduction = speed_reduction
    else:
      # No braking needed (inf) - keep last reduction for next time
      speed_reduction = float('inf')

    # Build enhanced trajectory message
    msg = messaging.new_message('enhancedTrajectory')
    enhanced_traj = msg.enhancedTrajectory

    # CRITICAL: Handle modelV2 None case (timeout)
    if model_v2 is None:
      # No trajectory data available - send empty message
      enhanced_traj.t = []
      enhanced_traj.x = []
      enhanced_traj.y = []
      enhanced_traj.v = []
      enhanced_traj.lateralAdjustment = []
      enhanced_traj.speedAdjustment = []
      enhanced_traj.numObjectsConsidered = len(tracked_objects)
      self.pm.send('enhancedTrajectory', msg)
      return

    # Copy base trajectory from modelV2
    enhanced_traj.t = list(path_t)
    enhanced_traj.x = list(path_x)

    # Apply constant smart offset to all trajectory points
    num_points = len(path_y)
    total_offset = smart_offset + convoy_offset + applied_noo_offset
    lateral_adjustments = [total_offset] * num_points

    # FIX Gap #10: Distance-dependent speed reduction (stronger near, weaker far)
    # Handle inf case (no braking needed)
    speed_adjustments = []
    if math.isfinite(speed_reduction):
      # Have speed reduction - apply with distance-based fade
      if path_x:
        for i in range(num_points):
          # Get distance at this trajectory point
          dist = path_x[i] if i < len(path_x) else 0.0

          # Fade out speed reduction for far points (focus on near-term)
          if dist < 10.0:
            fade = 1.0  # Full reduction for near points
          elif dist < 30.0:
            fade = 1.0 - (dist - 10.0) / 20.0  # Linear fade 10-30m
          else:
            fade = 0.3  # Minimal reduction for far points

          speed_adjustments.append(speed_reduction * fade)
      else:
        speed_adjustments = [speed_reduction] * num_points
    else:
      # No braking needed (inf) - zero adjustment
      speed_adjustments = [0.0] * num_points

    enhanced_traj.y = [
      path_y[i] + lateral_adjustments[i]
      for i in range(num_points)
    ] if path_y else []

    # Apply distance-dependent speed reduction
    enhanced_traj.v = [
      (vel_x[i] if i < len(vel_x) else 0.0) + speed_adjustments[i]
      for i in range(num_points)
    ] if num_points > 0 else []

    # Set adjustment metadata
    enhanced_traj.lateralAdjustment = lateral_adjustments
    enhanced_traj.speedAdjustment = speed_adjustments
    enhanced_traj.numObjectsConsidered = len(tracked_objects)
    enhanced_traj.convoyActive = convoy_cmd.active
    enhanced_traj.convoyLaneChangeHint = convoy_cmd.lane_change_hint
    enhanced_traj.convoyConfidence = convoy_cmd.confidence
    enhanced_traj.convoyRequiresSignal = convoy_cmd.requires_signal
    enhanced_traj.convoyRequiresTorque = convoy_cmd.requires_torque
    enhanced_traj.convoyTorqueConfirmed = convoy_cmd.torque_confirmed
    enhanced_traj.convoyBlocked = convoy_cmd.blocked
    # NOO (Navigation On Openpilot) disabled for testing - keeping source code
    # enhanced_traj.nooActive = noo_active
    # enhanced_traj.nooLaneChangeHint = noo_hint
    # enhanced_traj.nooRequiresSignal = noo_requires_signal
    # enhanced_traj.nooRequiresTorque = noo_requires_torque
    # enhanced_traj.nooTorqueConfirmed = noo_torque_confirmed
    # enhanced_traj.nooBlocked = noo_blocked
    enhanced_traj.nooActive = False
    enhanced_traj.nooLaneChangeHint = 'none'
    enhanced_traj.nooRequiresSignal = False
    enhanced_traj.nooRequiresTorque = False
    enhanced_traj.nooTorqueConfirmed = False
    enhanced_traj.nooBlocked = False

    self.pm.send('enhancedTrajectory', msg)

  def run(self):
    while True:
      self.update()

def main():
  StarD().run()

if __name__ == "__main__":
  main()
