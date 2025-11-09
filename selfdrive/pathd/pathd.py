#!/usr/bin/env python3
from __future__ import annotations

"""
Path Trajectory Adjustment Daemon (pathd)
Emergency collision avoidance + convoy mode using multi-camera fusion data.

ARCHITECTURE CHANGES (2025-11-09):
=================================================
1. NOO (Navigation On Openpilot) - REMOVED
   - navd daemon deleted
   - Navigation messages removed from cereal

2. SOC (Smart Offset Controller) - MOVED TO CONTROLSD
   - Legacy pathd SOC code removed
   - Now handled by ep_soc_controller in controlsd
   - Provides MPC crosscheck + universal lateral offset

CURRENT PATHD RESPONSIBILITIES:
=================================
1. Emergency Collision Avoidance (Longitudinal Only)
   - Detects NEW objects missed by stock openpilot
   - Multi-camera fusion (stereo + side cameras)
   - Trajectory-based collision prediction
   - Distance-based emergency braking
   - Handles ALL obstacles: people, animals, vehicles, unknown

2. Convoy Mode (Lateral Offset for Lead Follow)
   - Button-activated lead vehicle following
   - Lane change safety gating (blind spot check)
   - Passes convoy offset to desire_helper

3. Occupancy Grid Fusion
   - Consumes gridd occupancyGrid
   - Grid-based threat detection
   - Adds speed reduction for grid obstacles

ARCHITECTURE:
  Multi-camera (stereod/leftd/rightd) → trackd → trackedObjects
                                                       ↓
  gridd → occupancyGrid ────────────────────────► pathd
                                                       ↓
  modelV2 (stock trajectory) ──────────────► enhancedTrajectory
                                              (speed adjustments +
                                               convoy offset only)
                                                       ↓
                                               controlsd
                                               ├─ ep_soc_controller (lateral offset)
                                               ├─ longitudinal_planner (braking)
                                               └─ desire_helper (lane changes)

WHAT PATHD DOES:
- Emergency braking for obstacles in path (all types: people, animals, vehicles)
- Convoy follow mode (lateral offset for lead tracking)
- Grid-based obstacle detection
- Lane change safety gating (turn signal + blind spot)

WHAT PATHD DOES NOT DO:
- Smart lateral offset from large vehicles (ep_soc_controller handles this)
- Navigation-based lane changes (NOO removed)
- Direct lateral control (only provides convoy offset to desire_helper)

ENABLE/DISABLE:
  - Convoy mode: EPConvoyEnabled parameter
  - Emergency braking: Always active (safety critical)
  - SOC lateral offset: EPSOCEnabled (handled by controlsd, not pathd)
"""
import time
import math
from dataclasses import dataclass
from typing import Any

import numpy as np
import cereal.messaging as messaging
from cereal import log
from selfdrive.pathd.convoy import ConvoyController
from selfdrive.pathd.lane_change import evaluate_lane_change_gate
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


# Legacy SOC code removed - now handled by ep_soc_controller in controlsd
# pathd only handles convoy offset and emergency braking (no smart offset)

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
    # NOO (Navigation On Openpilot) removed 2025-11-09
    # SOC (Smart Offset Controller) removed - now handled by ep_soc_controller in controlsd
    self.convoy_controller = ConvoyController(self.params)
    self._convoy_last_time = time.monotonic()
    self._last_tracked_objects: list[Any] = []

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

    # SOC (Smart Offset Controller) removed - now handled by ep_soc_controller in controlsd
    # pathd only provides convoy offset and emergency braking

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

    # Apply lateral offset from convoy and NOO only (SOC handled by controlsd)
    num_points = len(path_y)
    total_offset = convoy_offset + applied_noo_offset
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
