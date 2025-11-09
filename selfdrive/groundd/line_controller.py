#!/usr/bin/env python3
"""
Line Detection Controller for groundd

Wraps LineDetector and provides 3D projection for ground geometry.
Handles frame processing, line classification, and 3D projection.

Compatible with openpilot modelV2.laneLines format (XYZTData):
- Stop lines: Hough straight lines (for TLSC precise stopping)
- Lane lines: Polynomial curves (for cross-checking with vision model)

Part of groundd daemon - handles static ground objects including lines.
"""

import numpy as np
from typing import Optional, List
from dataclasses import dataclass
from openpilot.selfdrive.groundd.line_detector import (
  UnifiedLineDetector,
  LineDetectionResult,
  DetectedLine
)
from openpilot.common.swaglog import cloudlog

logger = cloudlog.getLogger(__name__)


@dataclass
class LaneLineData:
  """Polynomial lane line compatible with modelV2.laneLines (XYZTData)"""
  x: np.ndarray  # 33 points - lateral position (meters)
  y: np.ndarray  # 33 points - longitudinal position (meters, forward)
  z: np.ndarray  # 33 points - vertical position (meters, up)
  prob: float    # Confidence 0.0-1.0


class LinedController:
  """
  Line detection controller for lined daemon.

  Provides:
  - Stop lines: Hough straight lines (for TLSC)
  - Lane lines: Polynomial curves (compatible with modelV2.laneLines)
  """

  # Polynomial fitting parameters
  POLY_DEGREE = 2              # 2nd order polynomial (parabola)
  NUM_POINTS = 33              # Same as modelV2.laneLines
  MAX_FORWARD_DISTANCE = 50.0  # Meters (same as vision model)

  def __init__(self):
    self.detector = UnifiedLineDetector()
    self.left_lane: Optional[LaneLineData] = None
    self.right_lane: Optional[LaneLineData] = None

  def detect_lines(self, frame: np.ndarray, depth_map: Optional[np.ndarray] = None) -> LineDetectionResult:
    """
    Detect all lines in frame and optionally project to 3D.

    For compatibility with openpilot modelV2:
    - Stop lines: Keep as Hough lines (straight)
    - Lane lines: Fit polynomial curves (XYZTData format)

    Args:
      frame: Camera frame (H×W×3 BGR)
      depth_map: Optional depth map (H×W float32, meters)

    Returns:
      LineDetectionResult with classified lines (+ 3D data if depth provided)
    """
    # Run 2D line detection (Hough transform)
    result = self.detector.detect_lines(frame)

    if depth_map is None:
      return result

    try:
      # Project stop lines to 3D (straight lines with distance)
      if result.horizontal_lines:
        self._project_stop_lines_to_3d(result.horizontal_lines, depth_map, frame.shape[1])

      # Fit polynomial lane lines (compatible with modelV2.laneLines)
      if result.vertical_lines or result.diagonal_lines:
        self._fit_polynomial_lane_lines(
          result.vertical_lines,
          result.diagonal_lines,
          frame,
          depth_map
        )

    except Exception as e:
      logger.error(f"Failed to process 3D lines: {e}")

    return result

  def _project_stop_lines_to_3d(self, stop_lines: List[DetectedLine], depth_map: np.ndarray, frame_width: int) -> None:
    """
    Project stop lines to 3D using depth map.

    Adds distance and lateral offset attributes to DetectedLine objects in-place.

    Args:
      stop_lines: List of horizontal lines (stop line candidates)
      depth_map: Depth map (H×W float32, meters)
      frame_width: Frame width in pixels
    """
    h_depth, w_depth = depth_map.shape
    frame_center_x = frame_width / 2.0

    for line in stop_lines:
      # Sample depth along line center
      # Convert line coordinates to depth map coordinates (may be different resolution)
      center_x = int((line.center_x / frame_width) * w_depth)
      center_y = int((line.center_y / h_depth) * h_depth)  # Assuming similar aspect ratio

      # Clamp to valid range
      center_x = np.clip(center_x, 0, w_depth - 1)
      center_y = np.clip(center_y, 0, h_depth - 1)

      # Get depth at line center (forward distance)
      distance = float(depth_map[center_y, center_x])

      # Calculate lateral offset (positive = right of center)
      # Simple pinhole model: lateral_offset ≈ (pixel_offset / focal_length) * distance
      # For now, use normalized pixel offset as proxy
      lateral_offset = (line.center_x - frame_center_x) / frame_center_x

      # Add 3D attributes to line object (monkey-patch for now)
      # TODO: Extend DetectedLine dataclass to include these fields
      line.distance = distance  # type: ignore
      line.lateral_offset = lateral_offset  # type: ignore

  def _fit_polynomial_lane_lines(self, vertical_lines: List[DetectedLine], diagonal_lines: List[DetectedLine],
                                  frame: np.ndarray, depth_map: np.ndarray) -> None:
    """
    Fit polynomial curves to detected lane lines for modelV2 compatibility.

    Uses edge detection + polynomial fitting instead of straight Hough lines.
    Output format matches modelV2.laneLines (XYZTData with 33 points).

    Args:
      vertical_lines: Vertical line segments
      diagonal_lines: Diagonal line segments
      frame: Camera frame (for edge detection)
      depth_map: Depth map for 3D projection
    """
    h, w = frame.shape[:2]
    h_depth, w_depth = depth_map.shape

    # Extract left and right lane candidates using detector's filter
    left_candidates, right_candidates = self.detector.filter_lane_lines(
      vertical_lines, diagonal_lines, w
    )

    # Fit polynomial to left lane
    if left_candidates:
      self.left_lane = self._fit_single_lane_polynomial(
        left_candidates, frame, depth_map, side='left'
      )

    # Fit polynomial to right lane
    if right_candidates:
      self.right_lane = self._fit_single_lane_polynomial(
        right_candidates, frame, depth_map, side='right'
      )

  def _fit_single_lane_polynomial(self, line_segments: List[DetectedLine], frame: np.ndarray,
                                   depth_map: np.ndarray, side: str) -> Optional[LaneLineData]:
    """
    Fit a 2nd-order polynomial to lane line segments and project to 3D.

    Uses same approach as modelV2.laneLines for compatibility:
    - x: Fixed lateral positions (ModelConstants.X_IDXS)
    - y: Forward distance calculated from camera geometry
    - z: Ground plane (0)

    Args:
      line_segments: Detected line segments on one side
      frame: Camera frame
      depth_map: Depth map for stop line distance only (not used for lane lines)
      side: 'left' or 'right' for logging

    Returns:
      LaneLineData with 33 points or None if fit fails
    """
    try:
      h, w = frame.shape[:2]

      # Collect all points from line segments
      pixel_points = []
      for line in line_segments:
        # Sample points along line segment
        num_samples = max(2, int(line.length / 10))  # Every 10 pixels
        for i in range(num_samples):
          t = i / (num_samples - 1)
          x = int(line.x1 + t * (line.x2 - line.x1))
          y = int(line.y1 + t * (line.y2 - line.y1))
          pixel_points.append((x, y))

      if len(pixel_points) < 10:  # Need minimum points for stable fit
        return None

      # Convert to numpy arrays
      xs = np.array([p[0] for p in pixel_points])  # Lateral (pixels)
      ys = np.array([p[1] for p in pixel_points])  # Longitudinal (pixels, increasing DOWN)

      # Fit polynomial in pixel space: x = a*y^2 + b*y + c
      # (y is independent variable because lane lines are mostly vertical)
      coeffs = np.polyfit(ys, xs, self.POLY_DEGREE)
      poly = np.poly1d(coeffs)

      # Calculate confidence based on fit quality (R² score)
      y_pred = poly(ys)
      ss_res = np.sum((xs - y_pred) ** 2)
      ss_tot = np.sum((xs - np.mean(xs)) ** 2)
      r_squared = 1 - (ss_res / ss_tot) if ss_tot > 0 else 0.0
      prob = float(np.clip(r_squared, 0.0, 1.0))

      # Import ModelConstants for X_IDXS (same as modelV2)
      from openpilot.selfdrive.modeld.constants import ModelConstants

      # Use fixed lateral positions (same as modelV2.laneLines)
      x_3d = np.array(ModelConstants.X_IDXS, dtype=np.float32)  # 33 points: [0, 1.5, ..., 192m]

      # Calculate forward distances from camera geometry
      # Simple pinhole projection: y_forward = (y_pixel - cy) * focal_length_y / pixel_height
      # For now, use approximate linear mapping from pixel row to meters
      # TODO: Use proper camera calibration matrix

      # Map pixel rows to forward distance (0-50m range)
      # Bottom of frame (y=h) = 0m (closest), top (y=0) = 50m (farthest)
      y_forward_min = 5.0   # Nearest visible lane point (~5m ahead)
      y_forward_max = 50.0  # Farthest visible lane point (~50m ahead)

      # Calculate y positions for each of the 33 lateral positions (X_IDXS)
      y_3d = np.zeros(self.NUM_POINTS, dtype=np.float32)
      z_3d = np.zeros(self.NUM_POINTS, dtype=np.float32)  # Ground plane

      for i in range(self.NUM_POINTS):
        # For each lateral position x_3d[i], calculate corresponding y pixel from polynomial
        # We need to invert: x_pixel = poly(y_pixel), find y_pixel for given x_pixel
        # Approximate by finding nearest fitted point

        # Target lateral position in meters
        lateral_target_m = x_3d[i]

        # Convert to pixel space (assume symmetric, centered at w/2)
        # Rough approximation: lateral_m / max_lateral_m * w/2
        lateral_pixel = (lateral_target_m / 192.0) * (w / 2.0)
        if side == 'left':
          lateral_pixel = (w / 2.0) - lateral_pixel  # Left side
        else:
          lateral_pixel = (w / 2.0) + lateral_pixel  # Right side

        # Find closest detected point to this lateral position
        closest_idx = np.argmin(np.abs(xs - lateral_pixel))
        y_pixel = ys[closest_idx]

        # Map pixel y to forward distance (linear approximation)
        # y_pixel: h (bottom) → 0 (top)
        # y_forward: 0m (close) → 50m (far)
        forward_dist = y_forward_max - ((y_pixel / h) * (y_forward_max - y_forward_min))
        y_3d[i] = forward_dist

      return LaneLineData(
        x=x_3d,
        y=y_3d,
        z=z_3d,
        prob=prob
      )

    except Exception as e:
      logger.debug(f"Polynomial fit failed for {side} lane: {e}")
      return None
