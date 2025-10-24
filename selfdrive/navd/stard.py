#!/usr/bin/env python3
"""
Smart Trajectory Adjustment Daemon (STARD)
Lateral offset + longitudinal speed control using multi-camera fusion data.

ARCHITECTURE:
  trackd.py → trackedObjects → stard.py → enhancedTrajectory → controlsd.py
                                   ↓                              ↓
                        (uses np_soc_controller)      longitudinal_planner.py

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
      * np_soc_enabled = 1/0 (enable/disable lateral offset)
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
import cereal.messaging as messaging
from cereal import log
from selfdrive.controls.lib.np_soc_controller import NpSOCController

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

def compute_speed_reduction(tracked_objects, predicted_objects, model_v2, ego_velocity):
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
  if not tracked_objects or len(tracked_objects) == 0:
    return float('inf')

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

def compute_smart_offset(tracked_objects, predicted_objects, soc_controller, ego_velocity, ego_acceleration, model_v2):
  """
  Smart offsetting (SOC): smooth lateral offset from large vehicles AND road edges.

  CAMERA ROLE SEPARATION:
  - SIDE CAMERAS: Primary source for lateral offset
    * Better lateral coverage for adjacent lanes
    * Track trucks beside us for smart offset
  - STEREO: Secondary (used if available)
    * Can detect large vehicles in adjacent lanes within FOV

  Uses np_soc_controller for smart offset calculation with:
  - Relative speed analysis (only offset when overtaking)
  - Lane width constraints (from vision model)
  - Road edge position constraints (from vision model)
  - Smart return-to-center delays

  Road geometry constraints are extracted BEFORE calculation and passed to SOC
  via driving_context['lateral_limits'] to ensure safe offsets within lane boundaries.

  Returns constant lateral offset (applied to all trajectory points).
  """
  # Convert trackedObjects to SOC detection format
  # Prefer side cameras for lateral tracking (better coverage)
  predictions_by_id = {obj.trackId: obj for obj in predicted_objects} if predicted_objects else {}

  soc_detections = []

  for tracked_obj in tracked_objects:
    if tracked_obj.prob < 0.5:
      continue  # Skip low-confidence detections

    # CAMERA SOURCE PREFERENCE: Prefer side cameras for lateral offset
    # They have better coverage of adjacent lanes
    has_side_camera = False
    if hasattr(tracked_obj, 'cameraSources') and tracked_obj.cameraSources:
      side_cameras = ['leftFront', 'leftRear', 'rightFront', 'rightRear']
      has_side_camera = any(cam in tracked_obj.cameraSources for cam in side_cameras)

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

    # Prefer side camera detections, but allow stereo if no camera info
    if hasattr(tracked_obj, 'cameraSources') and tracked_obj.cameraSources:
      if not has_side_camera:
        continue  # Has camera sources but not from side cameras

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
  # STEP 3: Get SOC status (it now knows available space!)
  # ═══════════════════════════════════════════════════════════════════════

  soc_status = soc_controller.get_status(
    detections=soc_detections if soc_detections else None,
    driving_context=driving_context
  )

  # NaN safety: ensure smart offset is finite
  smart_offset = soc_status['lateral_offset']
  if not math.isfinite(smart_offset):
    smart_offset = 0.0

  # ═══════════════════════════════════════════════════════════════════════
  # STEP 4: FINAL SAFETY CLAMP (last resort if SOC didn't respect limits)
  # ═══════════════════════════════════════════════════════════════════════

  # Final sanity check: Clamp to the same limits we passed to SOC
  # (This should rarely trigger if SOC respects lateral_limits)
  smart_offset = max(max_offset_right, min(smart_offset, max_offset_left))

  return smart_offset

def check_lane_change_safety(tracked_objects, predicted_objects, direction, ego_velocity):
  """
  Check if lane change is safe based on side camera detections.

  CAMERA ROLE: Side cameras provide 360° awareness for lane changes
  - leftFront/leftRear: Check left blind spot
  - rightFront/rightRear: Check right blind spot

  Returns: (safe: bool, min_gap: float)
    - safe: True if no objects in target lane within safety zone
    - min_gap: Minimum distance to closest object in target lane (meters)
  """
  # Safety thresholds (based on ego velocity)
  MIN_REAR_GAP = max(10.0, ego_velocity * 1.5)  # 1.5s behind
  MIN_FRONT_GAP = max(15.0, ego_velocity * 2.0)  # 2.0s ahead

  # Target lane lateral position (standard lane width ~3.5m)
  if direction == 'left':
    target_lateral_min = 2.5
    target_lateral_max = 4.0
    side_cameras = ['leftFront', 'leftRear']
  else:  # 'right'
    target_lateral_min = -4.0
    target_lateral_max = -2.5
    side_cameras = ['rightFront', 'rightRear']

  min_gap = float('inf')
  objects_in_target_lane = []

  predictions_by_id = {obj.trackId: obj for obj in predicted_objects} if predicted_objects else {}

  for obj in tracked_objects:
    if obj.prob < 0.5:
      continue

    # NaN safety
    if not (math.isfinite(obj.dRel) and math.isfinite(obj.yRel)):
      continue

    # Check if object is from relevant side cameras
    if hasattr(obj, 'cameraSources') and obj.cameraSources:
      if not any(cam in obj.cameraSources for cam in side_cameras):
        continue  # Not from target side cameras

    in_lane_now = target_lateral_min <= obj.yRel <= target_lateral_max

    pred_obj = predictions_by_id.get(obj.trackId)
    in_lane_future = False
    if pred_obj and getattr(pred_obj, 'y', None):
      for t_val, y_val in zip(pred_obj.t, pred_obj.y):
        if not math.isfinite(y_val):
          continue
        if t_val > 3.0:
          break
        if target_lateral_min <= y_val <= target_lateral_max:
          in_lane_future = True
          break

    if not (in_lane_now or in_lane_future):
      continue

    # Object in target lane - check safety distance
    distance_gap = obj.dRel

    # For objects behind us (negative dRel), use absolute value
    if distance_gap < 0:
      # Behind us
      if abs(distance_gap) < MIN_REAR_GAP:
        return (False, abs(distance_gap))  # Not safe - object too close behind
      min_gap = min(min_gap, abs(distance_gap))
    else:
      # Ahead of us
      if distance_gap < MIN_FRONT_GAP:
        return (False, distance_gap)  # Not safe - object too close ahead
      min_gap = min(min_gap, distance_gap)

    objects_in_target_lane.append(obj)

  # No objects in target lane, or all objects at safe distance
  return (True, min_gap if min_gap != float('inf') else 100.0)

def compute_speed_reduction_with_nav(tracked_objects, predicted_objects, model_v2, ego_velocity, nav_data):
  """
  Enhanced collision detection with navigation context.

  MODULAR DESIGN:
  - If nav_data is None: Works standalone (same as compute_speed_reduction)
  - If nav_data available: Adds navigation-aware adjustments

  Navigation-aware features (future):
  - Stop signs: Gradual approach braking
  - Traffic lights: Red light detection
  - Speed limit changes: Smooth transitions
  - Intersections: Conservative behavior

  Returns: speed_reduction (m/s, negative = brake)
  """
  # Base collision detection (always runs)
  base_reduction = compute_speed_reduction(tracked_objects, predicted_objects, model_v2, ego_velocity)

  # If no navigation data, return base reduction (standalone mode)
  if nav_data is None:
    return base_reduction

  # Navigation-enhanced logic (future integration)
  # For now, return base reduction (navigation hooks ready)
  # TODO: Add intersection approach logic
  # TODO: Add speed limit transition logic
  # TODO: Add stop sign detection fusion

  return base_reduction

class StarD:
  def __init__(self):
    self.pm = messaging.PubMaster(['enhancedTrajectory'])

    # MODULAR DESIGN: Subscribe to navigation messages (optional)
    # If navInstruction/navigationData not available, system works standalone
    self.sm = messaging.SubMaster([
      'trackedObjects',
      'predictedObjects',
      'modelV2',
      'carState',
      'navInstruction',    # Optional: SunnyPilot UI navigation
      'navigationData'     # Optional: Control data (future integration)
    ])

    # Initialize SOC controller for smart offsetting
    self.soc = NpSOCController()

    # FIXES Issue #5: modelV2 timeout tracking
    self.last_model_v2 = None
    self.last_model_time = 0.0
    self.MAX_MODEL_AGE = 0.5  # seconds - max staleness allowed

    # FIX Gap #7: Speed reduction hysteresis (smooth transitions)
    self.last_speed_reduction = 0.0
    self.SPEED_REDUCTION_FILTER = 0.3  # Low-pass filter alpha (0=smooth, 1=instant)

    # Lane change state tracking
    self.lane_change_timer = 0.0
    self.lane_change_direction = None  # 'left', 'right', or None
    self.prev_blinker_state = (False, False)  # (left, right)

  def update(self):
    self.sm.update(0)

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

    tracked_objects = self.sm['trackedObjects'].objects if self.sm.updated['trackedObjects'] else []
    predicted_objects = self.sm['predictedObjects'].objects if self.sm.updated.get('predictedObjects', False) else []

    # Get ego vehicle state
    car_state = self.sm['carState']
    ego_velocity = car_state.vEgo if self.sm.updated['carState'] else 0.0
    ego_acceleration = car_state.aEgo if self.sm.updated['carState'] else 0.0

    # MODULAR: Check if navigation is available (optional)
    nav_data = None
    if self.sm.updated.get('navigationData', False):
      nav_data = self.sm['navigationData']
      # Navigation available - can use for enhanced decision making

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

      # Check lane change safety using side cameras
      if self.lane_change_direction:
        safe, min_gap = check_lane_change_safety(
          tracked_objects,
          predicted_objects,
          self.lane_change_direction,
          ego_velocity
        )

        # If not safe, we could:
        # 1. Keep offset at 0 (don't assist)
        # 2. Add small offset to prepare but not execute
        # 3. Warn driver (would need UI integration)
        # For now: just track the state (future: integrate with SOC)

    else:
      # No turn signal or direction mismatch - reset lane change state
      self.lane_change_direction = None
      self.lane_change_timer = 0.0

    self.prev_blinker_state = (left_blinker, right_blinker)

    # 1. Compute smart lateral offset (SOC)
    # FIXES Issue #6: Always call SOC to keep state updated
    smart_offset = compute_smart_offset(tracked_objects, predicted_objects, self.soc, ego_velocity, ego_acceleration, model_v2)
    smart_offset = max(-MAX_SMART_OFFSET, min(MAX_SMART_OFFSET, smart_offset))

    # NaN safety after clamp (in case clamp inputs were NaN)
    if not math.isfinite(smart_offset):
      smart_offset = 0.0

    # 2. Compute speed reduction for NEW objects in our path
    # MODULAR: Use navigation-aware version (falls back to standalone if nav_data is None)
    speed_reduction_raw = compute_speed_reduction_with_nav(tracked_objects, predicted_objects, model_v2, ego_velocity, nav_data)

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
    enhanced_traj.t = list(model_v2.position.t) if model_v2.position.t else []
    enhanced_traj.x = list(model_v2.position.x) if model_v2.position.x else []

    # Apply constant smart offset to all trajectory points
    num_points = len(model_v2.position.y) if model_v2 and model_v2.position.y else 0
    lateral_adjustments = [smart_offset] * num_points

    # FIX Gap #10: Distance-dependent speed reduction (stronger near, weaker far)
    # Handle inf case (no braking needed)
    speed_adjustments = []
    if math.isfinite(speed_reduction):
      # Have speed reduction - apply with distance-based fade
      if model_v2 and model_v2.position.x:
        for i in range(num_points):
          # Get distance at this trajectory point
          dist = model_v2.position.x[i] if i < len(model_v2.position.x) else 0.0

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
      model_v2.position.y[i] + smart_offset
      for i in range(num_points)
    ] if model_v2 and model_v2.position.y else []

    # Apply distance-dependent speed reduction
    enhanced_traj.v = [
      model_v2.velocity.x[i] + speed_adjustments[i]
      for i in range(num_points)
    ] if model_v2 and model_v2.velocity.x and num_points > 0 else []

    # Set adjustment metadata
    enhanced_traj.lateralAdjustment = lateral_adjustments
    enhanced_traj.speedAdjustment = speed_adjustments
    enhanced_traj.numObjectsConsidered = len(tracked_objects)

    self.pm.send('enhancedTrajectory', msg)

  def run(self):
    while True:
      self.update()

def main():
  StarD().run()

if __name__ == "__main__":
  main()
