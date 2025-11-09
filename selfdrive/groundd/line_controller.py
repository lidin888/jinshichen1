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
  Line detection controller for groundd daemon.

  Provides:
  - Stop lines: Hough straight lines (for TLSC)
  - Lane lines: ALL lanes detected (polynomial curves compatible with modelV2.laneLines)

  Multi-lane detection (like modelV2):
  - Detects ALL lanes visible in road area (not just 2)
  - Sorted left-to-right: [far_left, ego_left, ego_right, far_right, ...]
  - Compatible with modelV2 format for cross-checking
  """

  # Polynomial fitting parameters
  POLY_DEGREE = 2              # 2nd order polynomial (parabola)
  NUM_POINTS = 33              # Same as modelV2.laneLines
  MAX_FORWARD_DISTANCE = 50.0  # Meters (same as vision model)

  # Lane clustering parameters
  LANE_CLUSTER_THRESHOLD = 150  # Pixels - max lateral distance to cluster lines as same lane
  MIN_LANE_POINTS = 10          # Minimum points needed for stable polynomial fit

  def __init__(self):
    self.detector = UnifiedLineDetector()
    self.all_lanes: List[LaneLineData] = []  # ALL detected lanes, sorted left-to-right

  def detect_lines(self, frame: np.ndarray, depth_map: Optional[np.ndarray] = None,
                   road_mask: Optional[np.ndarray] = None) -> LineDetectionResult:
    """
    Detect all lines in frame and optionally project to 3D.

    For compatibility with openpilot modelV2:
    - Stop lines: Keep as Hough lines (straight)
    - Lane lines: Fit polynomial curves (XYZTData format)

    Args:
      frame: Camera frame (H×W×3 BGR)
      depth_map: Optional depth map (H×W float32, meters)
      road_mask: Optional road segmentation mask (H×W bool) - constrain detection to road area

    Returns:
      LineDetectionResult with classified lines (+ 3D data if depth provided)
    """
    # Run 2D line detection (Hough transform, constrained to road mask if provided)
    result = self.detector.detect_lines(frame, road_mask=road_mask)

    if depth_map is None:
      return result

    try:
      # Project stop lines to 3D (straight lines with distance)
      if result.horizontal_lines:
        self._project_stop_lines_to_3d(result.horizontal_lines, depth_map, frame.shape[1])

      # Fit polynomial lane lines for ALL detected lanes (compatible with modelV2.laneLines)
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
    Fit polynomial curves to ALL detected lane lines for modelV2 compatibility.

    Instead of only detecting left/right (2 lanes), detect ALL lanes in road area:
    - Cluster vertical/diagonal lines by lateral position
    - Fit polynomial to each cluster
    - Sort left-to-right: [far_left, ego_left, ego_right, far_right, ...]

    Output format matches modelV2.laneLines (XYZTData with 33 points).

    Args:
      vertical_lines: Vertical line segments
      diagonal_lines: Diagonal line segments
      frame: Camera frame (for edge detection)
      depth_map: Depth map for 3D projection
    """
    h, w = frame.shape[:2]

    # Combine all lane line candidates
    all_lane_candidates = vertical_lines + diagonal_lines

    if not all_lane_candidates:
      self.all_lanes = []
      return

    # Step 1: Filter by minimum length (at least 50 pixels)
    filtered_candidates = [line for line in all_lane_candidates if line.length >= 50]

    if not filtered_candidates:
      self.all_lanes = []
      return

    # Step 2: Cluster lines by lateral position (center_x)
    lane_clusters = self._cluster_lines_by_position(filtered_candidates, w)

    # Step 3: Fit polynomial to each cluster
    fitted_lanes = []
    for cluster_idx, cluster in enumerate(lane_clusters):
      lane = self._fit_single_lane_polynomial(cluster, frame, depth_map, cluster_idx)
      if lane is not None:
        fitted_lanes.append(lane)

    # Step 4: Sort lanes left-to-right (for modelV2 compatibility)
    # Use the lateral position at the bottom of frame (closest point)
    fitted_lanes.sort(key=lambda lane: lane.x[0])

    self.all_lanes = fitted_lanes

  def _cluster_lines_by_position(self, lines: List[DetectedLine], frame_width: int) -> List[List[DetectedLine]]:
    """
    Cluster lane line segments by lateral position.

    Lines that are close together laterally belong to same lane marking.

    Args:
      lines: All detected lane line candidates
      frame_width: Frame width in pixels

    Returns:
      List of clusters, each containing line segments for one lane
    """
    if not lines:
      return []

    # Sort lines by center_x (lateral position)
    sorted_lines = sorted(lines, key=lambda l: l.center_x)

    # Greedy clustering: start new cluster when gap exceeds threshold
    clusters: List[List[DetectedLine]] = []
    current_cluster = [sorted_lines[0]]

    for line in sorted_lines[1:]:
      # Check if this line belongs to current cluster
      current_center = np.mean([l.center_x for l in current_cluster])
      gap = abs(line.center_x - current_center)

      if gap < self.LANE_CLUSTER_THRESHOLD:
        # Same lane - add to current cluster
        current_cluster.append(line)
      else:
        # New lane - start new cluster
        clusters.append(current_cluster)
        current_cluster = [line]

    # Add last cluster
    if current_cluster:
      clusters.append(current_cluster)

    return clusters

  def _fit_single_lane_polynomial(self, line_segments: List[DetectedLine], frame: np.ndarray,
                                   depth_map: np.ndarray, cluster_idx: int) -> Optional[LaneLineData]:
    """
    Fit a 2nd-order polynomial to lane line segments and project to 3D.

    Uses same approach as modelV2.laneLines for compatibility:
    - x: Lateral offset from camera center (negative = left, positive = right)
    - y: Forward distance calculated from camera geometry
    - z: Ground plane (0)

    Args:
      line_segments: Detected line segments for one lane cluster
      frame: Camera frame
      depth_map: Depth map for stop line distance only (not used for lane lines)
      cluster_idx: Cluster index for logging

    Returns:
      LaneLineData with 33 points or None if fit fails
    """
    try:
      h, w = frame.shape[:2]
      frame_center_x = w / 2.0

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

      if len(pixel_points) < self.MIN_LANE_POINTS:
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

      # Calculate lateral offsets and forward distances
      # Sample the polynomial at regular forward distances
      y_forward_samples = np.linspace(5.0, 50.0, self.NUM_POINTS)  # 5m to 50m

      # Map forward distances to pixel rows (linear approximation)
      y_pixel_samples = h - ((y_forward_samples - 5.0) / (50.0 - 5.0)) * h

      # Evaluate polynomial at these pixel rows to get lateral positions
      x_pixel_samples = poly(y_pixel_samples)

      # Convert pixel lateral positions to meters (lateral offset from center)
      # Rough approximation: assume 3.7m lane width = w/2 pixels
      LANE_WIDTH_M = 3.7
      pixels_per_meter = (w / 2.0) / LANE_WIDTH_M

      x_3d = (x_pixel_samples - frame_center_x) / pixels_per_meter  # Lateral offset in meters
      y_3d = y_forward_samples.astype(np.float32)  # Forward distance in meters
      z_3d = np.zeros(self.NUM_POINTS, dtype=np.float32)  # Ground plane

      return LaneLineData(
        x=x_3d,
        y=y_3d,
        z=z_3d,
        prob=prob
      )

    except Exception as e:
      logger.debug(f"Polynomial fit failed for lane cluster {cluster_idx}: {e}")
      return None
