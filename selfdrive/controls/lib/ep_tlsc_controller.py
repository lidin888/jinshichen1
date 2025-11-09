#!/usr/bin/env python3
"""
EnhancedPilot Traffic Light Speed Controller (TLSC)

Automatically reduces speed when approaching yellow or red traffic lights,
only when no lead vehicle is present (avoids rear-ending lead car).

Safety strategy:
- RED light: Stop at safe distance using conservative deceleration
- YELLOW light: Prepare to stop OR continue based on stopping distance
- GREEN light: No speed reduction (normal operation)
- UNKNOWN light: No speed reduction (insufficient confidence)

STOP LINE DETECTION:
- Uses Hough line transform to detect stop lines (horizontal white lines)
- Provides precise stopping point instead of relying on traffic light distance
- Falls back to traffic light distance if stop line not detected

Integration: Called from longitudinal_planner.py to limit speed approaching traffic lights
"""

import math
import cv2
import numpy as np
from typing import Optional, Dict, Tuple
from enum import Enum, auto

from cereal import log
from openpilot.common.params import Params
from openpilot.common.swaglog import cloudlog

# Unified line detector (shared stop + lane line detection)
from openpilot.selfdrive.controls.lib.unified_line_detector import (
  UnifiedLineDetector,
  LineType,
  DetectedLine
)


class TrafficLightAction(Enum):
  """Action to take based on traffic light state and distance"""
  NONE = auto()          # No action (green/unknown or too far)
  WARNING = auto()       # Early warning (250m) - driver awareness
  SLOWDOWN = auto()      # Gradual slowdown (150m) - comfort deceleration
  PREPARE_STOP = auto()  # Yellow - prepare to stop (50m)
  STOP = auto()          # Red - must stop (aggressive deceleration)


class EpTlscController:
  """
  Traffic Light Speed Controller - Reduces speed for yellow/red lights

  Safety-first approach:
  1. Only intervenes when NO lead vehicle present (avoids rear-ending)
  2. Uses conservative deceleration limits (comfortable stopping)
  3. Yellow light: intelligent decision based on stopping distance
  4. Red light: always stops at safe distance
  """

  # Physics constants (conservative for passenger comfort)
  COMFORTABLE_DECEL = -2.0    # m/s² comfortable deceleration
  MAX_DECEL = -3.5            # m/s² maximum emergency deceleration
  MIN_SPEED = 0.5             # m/s minimum target speed (near-stop)
  REACTION_TIME = 1.0         # seconds driver reaction time buffer

  # Distance thresholds (safety-critical) - tiered approach
  WARNING_DISTANCE = 250.0       # m early warning zone (driver awareness)
  SLOWDOWN_DISTANCE = 150.0      # m begin gradual slowdown
  STOP_DISTANCE = 50.0           # m aggressive deceleration for stopping
  MIN_DETECTION_DISTANCE = 5.0   # m minimum distance to start braking
  MAX_DETECTION_DISTANCE = 250.0 # m maximum distance to consider traffic light
  STOP_LINE_OFFSET = 5.0         # m distance to stop before stop line (if detected)
  TRAFFIC_LIGHT_OFFSET = 3.0     # m distance to stop before traffic light (if no stop line)

  # Yellow light decision threshold (based on stopping physics)
  YELLOW_DECISION_MARGIN = 1.2   # safety factor for yellow light decision

  # Confidence thresholds
  MIN_CONFIDENCE = 0.3           # minimum classification confidence to act

  # Stop line detection parameters (Hough line)
  # ROI: Process middle portion of frame (avoids sky AND vehicle hood)
  STOP_LINE_ROI_BOTTOM = 0.80    # Bottom 80% from top (avoids vehicle hood at bottom 20%)
  STOP_LINE_ROI_TOP = 0.60       # Top 60% from top (avoids sky/horizon)
  # Effective ROI: 60%-80% of frame = middle 20% band where stop lines appear

  # Horizontal line filtering (stop lines are HORIZONTAL, lane lines are VERTICAL/diagonal)
  STOP_LINE_MIN_LENGTH = 0.4     # Minimum line length (40% of frame width - stop lines are WIDE)
  STOP_LINE_ANGLE_TOLERANCE = 10 # degrees tolerance for horizontal (strict: 0-10° or 170-180°)
  # Lane lines are typically 45-90° (vertical), so 10° tolerance avoids them

  # Hough transform parameters
  HOUGH_THRESHOLD = 80           # Higher threshold = fewer false positives
  HOUGH_MIN_LINE_LENGTH = 150    # Longer minimum length = only detect wide stop lines
  HOUGH_MAX_LINE_GAP = 30        # Allow some gaps in dashed stop lines

  def __init__(self, params: Params = None):
    self.params = params or Params()

    # Feature toggle
    self.enabled = False
    self.use_stop_line_detection = True  # Enable unified line detection

    # Unified line detector (shared with future lane keeping)
    self.line_detector = UnifiedLineDetector()

    # State tracking
    self.last_param_refresh = 0.0
    self.PARAM_REFRESH_S = 5.0

    # Controller state
    self.current_action = TrafficLightAction.NONE
    self.target_stop_distance = None
    self.active_traffic_light = None
    self.detected_stop_line = None  # Detected stop line info

    cloudlog.info("EP TLSC Controller initialized with unified line detection")

  def update(self,
             v_ego: float,
             a_ego: float,
             v_cruise: float,
             has_lead: bool,
             ground_objects: Optional[log.GroundObjects],
             t_since_boot: float,
             camera_frame: Optional[np.ndarray] = None) -> Optional[float]:
    """
    Calculate speed limit for approaching traffic lights.

    Args:
      v_ego: Current vehicle speed (m/s)
      a_ego: Current vehicle acceleration (m/s²)
      v_cruise: Current cruise target (m/s)
      has_lead: True if following a lead vehicle
      ground_objects: Ground objects from groundd (contains traffic lights)
      t_since_boot: Time since boot for parameter refresh
      camera_frame: Optional camera frame (H×W×3 BGR) for stop line detection

    Returns:
      Speed limit (m/s) or None if no intervention needed
    """
    # Refresh parameters periodically
    if t_since_boot - self.last_param_refresh > self.PARAM_REFRESH_S:
      self._refresh_params()
      self.last_param_refresh = t_since_boot

    # Check if enabled
    if not self.enabled:
      self.current_action = TrafficLightAction.NONE
      return None

    # SAFETY: Never intervene when following a lead vehicle
    # (let ACC handle spacing to lead car - avoid rear-ending)
    if has_lead:
      self.current_action = TrafficLightAction.NONE
      return None

    # Minimum speed to engage (stopped or very slow - no intervention needed)
    if v_ego < 1.0:
      self.current_action = TrafficLightAction.NONE
      return None

    # Find nearest relevant traffic light
    traffic_light = self._find_nearest_traffic_light(ground_objects)
    if traffic_light is None:
      self.current_action = TrafficLightAction.NONE
      self.active_traffic_light = None
      return None

    # Store active traffic light for debugging
    self.active_traffic_light = traffic_light

    # Detect stop line using unified line detector (if camera frame available)
    stop_line_distance = None
    if self.use_stop_line_detection and camera_frame is not None:
      stop_line_distance = self._detect_stop_line_unified(camera_frame, traffic_light['lateral_offset'])

    # Use stop line distance if detected, otherwise use traffic light distance
    effective_distance = traffic_light['distance']
    if stop_line_distance is not None:
      # Stop line detected - use it for more precise stopping
      # Stop 5m before stop line (STOP_LINE_OFFSET = 5.0m)
      effective_distance = max(stop_line_distance - self.STOP_LINE_OFFSET, self.MIN_DETECTION_DISTANCE)
      cloudlog.debug(f"TLSC: Using stop line distance: {effective_distance:.1f}m "
                    f"(stop line at {stop_line_distance:.1f}m, TL at {traffic_light['distance']:.1f}m)")
    else:
      # No stop line detected - fall back to traffic light distance with offset
      effective_distance = max(traffic_light['distance'] - self.TRAFFIC_LIGHT_OFFSET, self.MIN_DETECTION_DISTANCE)
      cloudlog.debug(f"TLSC: Using traffic light distance: {effective_distance:.1f}m (no stop line detected)")

    # Determine action based on light state and distance
    action, stop_distance = self._determine_action(
      traffic_light['state'],
      effective_distance,
      traffic_light['confidence'],
      v_ego
    )

    self.current_action = action
    self.target_stop_distance = stop_distance

    # Calculate target speed based on action (tiered approach)
    if action == TrafficLightAction.WARNING:
      # WARNING zone (250m) - no speed change, just awareness
      return None  # No intervention yet

    elif action == TrafficLightAction.SLOWDOWN:
      # SLOWDOWN zone (150m) - gradual comfortable deceleration
      return self._calculate_slowdown_speed(v_ego, stop_distance)

    elif action == TrafficLightAction.PREPARE_STOP:
      # PREPARE_STOP zone (50m) - moderate deceleration
      return self._calculate_prepare_speed(v_ego, stop_distance)

    elif action == TrafficLightAction.STOP:
      # STOP zone (<50m) - aggressive deceleration to full stop
      return self._calculate_stop_speed(v_ego, stop_distance)

    else:
      return None

  def _find_nearest_traffic_light(self, ground_objects: Optional[log.GroundObjects]) -> Optional[Dict]:
    """
    Find the nearest traffic light in front of vehicle.

    Args:
      ground_objects: Ground objects message from groundd

    Returns:
      Dict with traffic light info or None if no relevant lights
    """
    if ground_objects is None:
      return None

    if not hasattr(ground_objects, 'objects') or not ground_objects.objects:
      return None

    nearest_light = None
    min_distance = float('inf')

    for obj in ground_objects.objects:
      # Only process traffic lights
      if obj.groundType != log.GroundObjects.GroundType.unknown:
        # Traffic lights don't have a dedicated GroundType, check for trafficLight marker
        # (groundd sets groundType=unknown for traffic lights as per architecture)
        pass

      # Check if object has traffic light classification
      if not hasattr(obj, 'trafficLightState'):
        continue

      # Get traffic light state
      state = self._parse_traffic_light_state(obj.trafficLightState)
      if state == 'unknown':
        continue

      # Get distance (forward distance from ego)
      distance = obj.dRel  # meters
      confidence = obj.trafficLightConfidence

      # Filter by distance range
      if distance < self.MIN_DETECTION_DISTANCE or distance > self.MAX_DETECTION_DISTANCE:
        continue

      # Filter by confidence
      if confidence < self.MIN_CONFIDENCE:
        continue

      # Track nearest traffic light
      if distance < min_distance:
        min_distance = distance
        nearest_light = {
          'state': state,
          'distance': distance,
          'confidence': confidence,
          'track_id': obj.trackId,
          'lateral_offset': obj.yRel  # meters (should be near 0 if in lane)
        }

    return nearest_light

  def _parse_traffic_light_state(self, state_enum) -> str:
    """
    Parse traffic light state enum to string.

    Args:
      state_enum: TrafficLightState enum from cereal

    Returns:
      State string: "red", "yellow", "green", "unknown"
    """
    try:
      # Map enum to string
      state_map = {
        log.GroundObjects.GroundObject.TrafficLightState.red: 'red',
        log.GroundObjects.GroundObject.TrafficLightState.yellow: 'yellow',
        log.GroundObjects.GroundObject.TrafficLightState.green: 'green',
        log.GroundObjects.GroundObject.TrafficLightState.unknown: 'unknown',
      }
      return state_map.get(state_enum, 'unknown')
    except (AttributeError, KeyError):
      return 'unknown'

  def _determine_action(self, state: str, distance: float, confidence: float, v_ego: float) -> Tuple[TrafficLightAction, Optional[float]]:
    """
    Determine action based on traffic light state and distance using tiered approach.

    Tiered safety zones:
    - 250m: WARNING (driver awareness, no speed change)
    - 150m: SLOWDOWN (gradual comfortable deceleration)
    - 50m:  STOP (aggressive deceleration to full stop)
    - With stop line: Stop 5m before stop line

    Args:
      state: Traffic light state ("red", "yellow", "green", "unknown")
      distance: Distance to stop point (m) - already adjusted for stop line/TL offset
      confidence: Classification confidence (0.0-1.0)
      v_ego: Current speed (m/s)

    Returns:
      Tuple of (action, stop_distance)
    """
    # Calculate stopping distance required at current speed
    stopping_distance = self._calculate_stopping_distance(v_ego, self.COMFORTABLE_DECEL)

    # Decision logic based on state and distance
    if state == 'red':
      # RED LIGHT - tiered approach based on distance
      if distance > self.WARNING_DISTANCE:
        # Far away - just warn driver (no speed change)
        return TrafficLightAction.WARNING, distance
      elif distance > self.SLOWDOWN_DISTANCE:
        # Medium distance - begin gentle slowdown
        return TrafficLightAction.SLOWDOWN, distance
      elif distance > self.STOP_DISTANCE:
        # Getting close - prepare to stop
        return TrafficLightAction.PREPARE_STOP, distance
      else:
        # Close range - must stop
        return TrafficLightAction.STOP, distance

    elif state == 'yellow':
      # YELLOW LIGHT - decision based on stopping safety
      # Can we stop safely without hard braking?
      if stopping_distance * self.YELLOW_DECISION_MARGIN < distance:
        # Yes - treat like red light (tiered approach)
        if distance > self.SLOWDOWN_DISTANCE:
          return TrafficLightAction.SLOWDOWN, distance
        elif distance > self.STOP_DISTANCE:
          return TrafficLightAction.PREPARE_STOP, distance
        else:
          return TrafficLightAction.STOP, distance
      else:
        # Too close to stop safely - continue through (avoid running red)
        return TrafficLightAction.NONE, None

    elif state == 'green':
      # Green light - no intervention
      return TrafficLightAction.NONE, None

    else:
      # Unknown state - no intervention (conservative approach)
      return TrafficLightAction.NONE, None

  def _calculate_stopping_distance(self, v_ego: float, decel: float) -> float:
    """
    Calculate distance required to stop from current speed.

    Physics: d = v²/(2*|a|) + v*reaction_time

    Args:
      v_ego: Current speed (m/s)
      decel: Deceleration (m/s², negative value)

    Returns:
      Stopping distance (m)
    """
    if v_ego <= 0:
      return 0.0

    if decel >= 0:
      decel = self.COMFORTABLE_DECEL

    # Reaction time buffer
    reaction_distance = v_ego * self.REACTION_TIME

    # Braking distance: d = v² / (2 * |a|)
    braking_distance = (v_ego * v_ego) / (2.0 * abs(decel))

    return reaction_distance + braking_distance

  def _calculate_slowdown_speed(self, v_ego: float, stop_distance: float) -> float:
    """
    Calculate target speed for gradual slowdown (150m zone).

    Uses very gentle deceleration for maximum comfort.

    Args:
      v_ego: Current speed (m/s)
      stop_distance: Distance to stop point (m)

    Returns:
      Target speed (m/s)
    """
    # Use half of comfortable deceleration for very gentle slowdown
    gentle_decel = self.COMFORTABLE_DECEL / 2.0  # -1.0 m/s² (very comfortable)

    # Calculate speed needed to stop in distance with gentle decel
    effective_distance = max(stop_distance - (v_ego * self.REACTION_TIME), 1.0)

    # v = sqrt(2 * |a| * d)
    target_speed = math.sqrt(2.0 * abs(gentle_decel) * effective_distance)

    # Clamp to reasonable range (don't speed up, only slow down)
    target_speed = max(self.MIN_SPEED, min(target_speed, v_ego))

    return target_speed

  def _calculate_stop_speed(self, v_ego: float, stop_distance: float) -> float:
    """
    Calculate target speed to stop at target distance (50m zone).

    Uses comfortable deceleration for passenger comfort.

    Args:
      v_ego: Current speed (m/s)
      stop_distance: Distance to stop point (m)

    Returns:
      Target speed (m/s)
    """
    if stop_distance <= self.MIN_DETECTION_DISTANCE:
      # Very close - emergency stop
      return self.MIN_SPEED

    # Calculate speed needed to stop in distance with comfortable decel
    # v² = 2*a*d (solve for v)
    # Account for reaction time buffer
    effective_distance = max(stop_distance - (v_ego * self.REACTION_TIME), 1.0)

    # v = sqrt(2 * |a| * d)
    target_speed = math.sqrt(2.0 * abs(self.COMFORTABLE_DECEL) * effective_distance)

    # Clamp to reasonable range
    target_speed = max(self.MIN_SPEED, min(target_speed, v_ego))

    return target_speed

  def _calculate_prepare_speed(self, v_ego: float, stop_distance: float) -> float:
    """
    Calculate target speed for yellow light (prepare to stop).

    Slightly more conservative than stop speed to give driver awareness.

    Args:
      v_ego: Current speed (m/s)
      stop_distance: Distance to stop point (m)

    Returns:
      Target speed (m/s)
    """
    # Use same logic as stop but with slightly higher decel tolerance
    stop_speed = self._calculate_stop_speed(v_ego, stop_distance)

    # Apply 80% factor for yellow (less aggressive than red)
    prepare_speed = stop_speed * 0.8

    return max(self.MIN_SPEED, prepare_speed)

  def _detect_stop_line_unified(self, frame: np.ndarray, traffic_light_y_rel: float) -> Optional[float]:
    """
    Detect stop line using Hough line transform.

    Strategy to avoid false positives:
    1. ROI: Process only MIDDLE 20% of frame (avoids sky AND vehicle hood)
       ┌─────────────────────────────┐
       │         SKY (ignored)       │ 0%
       │                             │
       │      HORIZON (ignored)      │ 60% ← ROI_TOP
       ├─────────────────────────────┤
       │   ROAD SURFACE (processed)  │ ← Stop lines appear here
       │      ✅ 60%-80% ONLY ✅     │    (middle 20% band)
       ├─────────────────────────────┤ 80% ← ROI_BOTTOM
       │    VEHICLE HOOD (ignored)   │      (avoids hood/bumper)
       │                             │
       └─────────────────────────────┘ 100%

    2. Angle filtering: Only HORIZONTAL lines (0-10° or 170-180°)
       - Stop lines: HORIZONTAL across lanes (─────)
       - Lane lines: VERTICAL/diagonal (│ or ╱) → REJECTED

    3. Length filtering: Stop lines must span ≥40% of frame width
       - Stops rejection of short horizontal markings

    4. Centering check: Line must be reasonably centered (not edge marking)

    Uses RK3588 RGA hardware acceleration for ROI extraction when available,
    then CPU OpenCV for Canny edge detection + Hough line transform.

    Args:
      frame: Camera frame (H×W×3 BGR)
      traffic_light_y_rel: Lateral position of traffic light (m) for lane filtering

    Returns:
      Distance to stop line (m) or None if not detected
    """
    if frame is None or frame.size == 0:
      return None

    try:
      h, w = frame.shape[:2]

      # Define ROI (Region of Interest) - lower half of frame where stop lines appear
      roi_top = int(h * self.STOP_LINE_ROI_TOP)
      roi_bottom = int(h * self.STOP_LINE_ROI_BOTTOM)

      # Extract ROI - use RGA hardware acceleration if available (RK3588)
      if RGA_AVAILABLE:
        try:
          # Use RGA for hardware-accelerated ROI extraction
          bbox = (0, roi_top, w, roi_bottom)
          roi = rga_resize_region(frame, bbox, (w, roi_bottom - roi_top), input_format="BGR")
        except Exception as e:
          cloudlog.debug(f"TLSC: RGA ROI extraction failed, using CPU: {e}")
          roi = frame[roi_top:roi_bottom, :]
      else:
        # CPU fallback
        roi = frame[roi_top:roi_bottom, :]

      # Convert to grayscale (CPU - no RGA support for single-channel conversion)
      gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)

      # Apply Gaussian blur to reduce noise
      blurred = cv2.GaussianBlur(gray, (5, 5), 0)

      # Edge detection (Canny)
      edges = cv2.Canny(blurred, 50, 150, apertureSize=3)

      # Hough Line Transform (Probabilistic)
      lines = cv2.HoughLinesP(
        edges,
        rho=1,  # Distance resolution in pixels
        theta=np.pi / 180,  # Angle resolution in radians
        threshold=self.HOUGH_THRESHOLD,
        minLineLength=self.HOUGH_MIN_LINE_LENGTH,
        maxLineGap=self.HOUGH_MAX_LINE_GAP
      )

      if lines is None:
        return None

      # Filter for HORIZONTAL lines (stop lines) and REJECT VERTICAL lines (lane lines)
      horizontal_lines = []
      for line in lines:
        x1, y1, x2, y2 = line[0]

        # Calculate angle of line (relative to horizontal axis)
        # Horizontal line = 0° or 180° (dx >> dy)
        # Vertical line = 90° or 270° (dy >> dx)
        dx = x2 - x1
        dy = y2 - y1
        angle = abs(np.arctan2(dy, dx) * 180 / np.pi)

        # CRITICAL: Only accept HORIZONTAL lines (reject lane lines which are 45-90°)
        # Stop lines: 0-10° or 170-180° (nearly horizontal)
        # Lane lines: 45-90° (diagonal/vertical) - REJECTED
        is_horizontal = (angle < self.STOP_LINE_ANGLE_TOLERANCE or
                        angle > (180 - self.STOP_LINE_ANGLE_TOLERANCE))

        if not is_horizontal:
          continue  # Skip lane lines and diagonal lines

        # Calculate line length (horizontal extent)
        length = np.sqrt(dx**2 + dy**2)

        # CRITICAL: Stop lines must span significant width (reject short lines)
        # Lane lines are long but vertical, already rejected above
        # Stop lines are WIDE and HORIZONTAL
        if length < w * self.STOP_LINE_MIN_LENGTH:
          continue  # Too short to be a stop line

        # Additional check: Stop lines should be relatively centered or span across lanes
        # (not just on one edge - that's likely a lane marking)
        line_center_x = (x1 + x2) / 2.0
        frame_center_x = w / 2.0
        lateral_offset_ratio = abs(line_center_x - frame_center_x) / frame_center_x

        # Accept lines that are reasonably centered (within 70% of frame width)
        if lateral_offset_ratio > 0.7:
          continue  # Too far to the side - likely not a stop line

        # Adjust y-coordinate back to full frame
        y_full = y1 + roi_top
        horizontal_lines.append({
          'y': y_full,  # Y-coordinate in full frame
          'length': length,
          'x1': x1,
          'x2': x2,
          'angle': angle,
        })

      if not horizontal_lines:
        return None

      # Find the nearest horizontal line (closest to bottom of frame = closest to vehicle)
      nearest_line = max(horizontal_lines, key=lambda l: l['y'])

      # Convert pixel y-coordinate to distance (approximate using camera calibration)
      # ROI spans 60%-80% of frame (middle 20% band)
      # Simple heuristic: y-position in ROI correlates with distance
      # Top of ROI (60%) = far (~40m), Bottom of ROI (80%) = near (~10m)
      normalized_y = (nearest_line['y'] - roi_top) / (roi_bottom - roi_top)
      # Linear interpolation: top (y=0.0) = 40m, bottom (y=1.0) = 10m
      stop_line_distance = 40.0 - (normalized_y * 30.0)  # Range: 10-40m

      # Store detected stop line for debugging
      self.detected_stop_line = {
        'distance': stop_line_distance,
        'y_pixel': nearest_line['y'],
        'length': nearest_line['length']
      }

      cloudlog.debug(f"TLSC: Stop line detected at {stop_line_distance:.1f}m (y={nearest_line['y']}px)")
      return stop_line_distance

    except Exception as e:
      cloudlog.debug(f"TLSC: Stop line detection failed: {e}")
      return None

  def _refresh_params(self) -> None:
    """Refresh parameters from persistent storage"""
    self.enabled = self.params.get_bool("EPTLSCEnabled")

  def get_state(self) -> Dict:
    """Get current controller state for debugging/UI"""
    return {
      'enabled': self.enabled,
      'action': self.current_action.name if self.current_action else 'NONE',
      'target_stop_distance': self.target_stop_distance,
      'active_light': self.active_traffic_light,
      'detected_stop_line': self.detected_stop_line,
    }
