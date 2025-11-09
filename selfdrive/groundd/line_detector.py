#!/usr/bin/env python3
"""
Line Detector - Unified Line Detection for groundd

Detects ALL lines ONCE using Hough transform, then classifies by angle:
- HORIZONTAL lines (0-10°) → Stop lines (for TLSC)
- DIAGONAL/VERTICAL lines (45-90°) → Lane lines (for lane keeping)

Benefits:
1. CPU efficiency: Run Hough ONCE instead of multiple times
2. Shared preprocessing: Single grayscale/edge detection pipeline
3. Flexible output: Both stop and lane lines from one detection pass
4. RGA acceleration: Hardware-accelerated ROI extraction

Part of groundd daemon - handles static ground objects including lines.
"""

import cv2
import numpy as np
from typing import Optional, Dict, List, Tuple
from dataclasses import dataclass
from enum import Enum, auto

from openpilot.common.swaglog import cloudlog

# RGA hardware acceleration (RK3588)
try:
  from openpilot.common.rga_interface import rga_resize_region
  RGA_AVAILABLE = True
except ImportError:
  RGA_AVAILABLE = False
  cloudlog.warning("RGA not available for unified line detector - using CPU fallback")


class LineType(Enum):
  """Classification of detected lines by angle"""
  HORIZONTAL = auto()  # 0-10° or 170-180° (stop lines)
  DIAGONAL = auto()    # 30-60° or 120-150° (lane lines at angle)
  VERTICAL = auto()    # 80-100° (lane lines straight)
  UNKNOWN = auto()     # Other angles


@dataclass
class DetectedLine:
  """Represents a single detected line"""
  x1: int          # Start X coordinate
  y1: int          # Start Y coordinate
  x2: int          # End X coordinate
  y2: int          # End Y coordinate
  angle: float     # Angle in degrees (0-180)
  length: float    # Line length in pixels
  line_type: LineType  # Classification

  @property
  def center_x(self) -> float:
    """X-coordinate of line center"""
    return (self.x1 + self.x2) / 2.0

  @property
  def center_y(self) -> float:
    """Y-coordinate of line center"""
    return (self.y1 + self.y2) / 2.0

  @property
  def dx(self) -> int:
    """Horizontal extent"""
    return self.x2 - self.x1

  @property
  def dy(self) -> int:
    """Vertical extent"""
    return self.y2 - self.y1


@dataclass
class LineDetectionResult:
  """Result from unified line detection"""
  horizontal_lines: List[DetectedLine]  # Stop lines (0-10°)
  vertical_lines: List[DetectedLine]    # Lane lines (80-100°)
  diagonal_lines: List[DetectedLine]    # Lane lines (30-60°)
  all_lines: List[DetectedLine]         # All detected lines
  processing_time_ms: float             # Processing time
  roi_used: Tuple[int, int, int, int]   # (x1, y1, x2, y2)


class UnifiedLineDetector:
  """
  Unified line detector for stop lines + lane lines.

  Runs Hough transform ONCE and classifies lines by angle.
  Optimized for RK3588 with RGA hardware acceleration.
  """

  # ROI configuration (process middle portion of frame)
  ROI_TOP = 0.60       # Start at 60% from top (avoids sky/horizon)
  ROI_BOTTOM = 0.80    # End at 80% from top (avoids vehicle hood)

  # Hough transform parameters (optimized for both stop + lane lines)
  HOUGH_THRESHOLD = 60           # Sensitivity (lower = more lines)
  HOUGH_MIN_LINE_LENGTH = 80     # Minimum pixels (detect both short/long lines)
  HOUGH_MAX_LINE_GAP = 40        # Allow gaps in dashed lines

  # Angle classification thresholds
  HORIZONTAL_MAX_ANGLE = 10      # 0-10° = horizontal (stop lines)
  DIAGONAL_MIN_ANGLE = 30        # 30-60° = diagonal (lane lines at angle)
  DIAGONAL_MAX_ANGLE = 60
  VERTICAL_MIN_ANGLE = 80        # 80-100° = vertical (lane lines straight)
  VERTICAL_MAX_ANGLE = 100

  # Preprocessing parameters
  GAUSSIAN_KERNEL = (5, 5)       # Blur kernel size
  CANNY_LOW = 50                 # Canny low threshold
  CANNY_HIGH = 150               # Canny high threshold

  def __init__(self):
    self.last_result: Optional[LineDetectionResult] = None

  def detect_lines(self, frame: np.ndarray, road_mask: Optional[np.ndarray] = None) -> LineDetectionResult:
    """
    Detect ALL lines in frame and classify by angle.

    Args:
      frame: Camera frame (H×W×3 BGR)
      road_mask: Optional road segmentation mask (H×W bool) - only detect lines in road area

    Returns:
      LineDetectionResult with classified lines
    """
    import time
    start_time = time.time()

    if frame is None or frame.size == 0:
      return self._empty_result()

    try:
      h, w = frame.shape[:2]

      # Step 1: Extract ROI (avoids sky and vehicle hood)
      roi_top = int(h * self.ROI_TOP)
      roi_bottom = int(h * self.ROI_BOTTOM)

      # Use RGA hardware acceleration if available (RK3588)
      if RGA_AVAILABLE:
        try:
          bbox = (0, roi_top, w, roi_bottom)
          roi = rga_resize_region(frame, bbox, (w, roi_bottom - roi_top), input_format="BGR")
        except Exception as e:
          cloudlog.debug(f"UnifiedLineDetector: RGA failed, using CPU: {e}")
          roi = frame[roi_top:roi_bottom, :]
      else:
        roi = frame[roi_top:roi_bottom, :]

      # Step 2: Preprocessing pipeline
      gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
      blurred = cv2.GaussianBlur(gray, self.GAUSSIAN_KERNEL, 0)
      edges = cv2.Canny(blurred, self.CANNY_LOW, self.CANNY_HIGH, apertureSize=3)

      # NEW: Constrain edges to road segmentation area
      if road_mask is not None:
        road_mask_roi = road_mask[roi_top:roi_bottom, :]
        edges = edges & road_mask_roi.astype(np.uint8)  # Only edges INSIDE road!

      # Step 3: Hough Line Transform (detect ALL lines ONCE)
      lines = cv2.HoughLinesP(
        edges,
        rho=1,
        theta=np.pi / 180,
        threshold=self.HOUGH_THRESHOLD,
        minLineLength=self.HOUGH_MIN_LINE_LENGTH,
        maxLineGap=self.HOUGH_MAX_LINE_GAP
      )

      if lines is None:
        return self._empty_result()

      # Step 4: Classify lines by angle
      detected_lines = []
      for line in lines:
        x1, y1, x2, y2 = line[0]

        # Adjust coordinates back to full frame
        y1_full = y1 + roi_top
        y2_full = y2 + roi_top

        # Calculate angle and length
        dx = x2 - x1
        dy = y2 - y1
        angle = abs(np.arctan2(dy, dx) * 180 / np.pi)
        length = np.sqrt(dx**2 + dy**2)

        # Classify line by angle
        line_type = self._classify_line_type(angle)

        detected_line = DetectedLine(
          x1=x1,
          y1=y1_full,
          x2=x2,
          y2=y2_full,
          angle=angle,
          length=length,
          line_type=line_type
        )
        detected_lines.append(detected_line)

      # Step 5: Separate by type
      horizontal = [l for l in detected_lines if l.line_type == LineType.HORIZONTAL]
      vertical = [l for l in detected_lines if l.line_type == LineType.VERTICAL]
      diagonal = [l for l in detected_lines if l.line_type == LineType.DIAGONAL]

      processing_time = (time.time() - start_time) * 1000  # ms

      result = LineDetectionResult(
        horizontal_lines=horizontal,
        vertical_lines=vertical,
        diagonal_lines=diagonal,
        all_lines=detected_lines,
        processing_time_ms=processing_time,
        roi_used=(0, roi_top, w, roi_bottom)
      )

      self.last_result = result
      return result

    except Exception as e:
      cloudlog.error(f"UnifiedLineDetector: Detection failed: {e}")
      return self._empty_result()

  def _classify_line_type(self, angle: float) -> LineType:
    """
    Classify line by angle.

    Angle ranges:
    - 0-10° or 170-180°: HORIZONTAL (stop lines)
    - 30-60° or 120-150°: DIAGONAL (lane lines at angle)
    - 80-100°: VERTICAL (lane lines straight)

    Args:
      angle: Line angle in degrees (0-180)

    Returns:
      LineType classification
    """
    # Normalize to 0-180 range
    angle = angle % 180

    # Horizontal: 0-10° or 170-180°
    if angle < self.HORIZONTAL_MAX_ANGLE or angle > (180 - self.HORIZONTAL_MAX_ANGLE):
      return LineType.HORIZONTAL

    # Vertical: 80-100°
    if self.VERTICAL_MIN_ANGLE <= angle <= self.VERTICAL_MAX_ANGLE:
      return LineType.VERTICAL

    # Diagonal: 30-60° or 120-150° (symmetric around vertical)
    if (self.DIAGONAL_MIN_ANGLE <= angle <= self.DIAGONAL_MAX_ANGLE or
        (180 - self.DIAGONAL_MAX_ANGLE) <= angle <= (180 - self.DIAGONAL_MIN_ANGLE)):
      return LineType.DIAGONAL

    return LineType.UNKNOWN

  def _empty_result(self) -> LineDetectionResult:
    """Return empty result when detection fails"""
    return LineDetectionResult(
      horizontal_lines=[],
      vertical_lines=[],
      diagonal_lines=[],
      all_lines=[],
      processing_time_ms=0.0,
      roi_used=(0, 0, 0, 0)
    )

  def filter_stop_lines(self, horizontal_lines: List[DetectedLine], frame_width: int) -> List[DetectedLine]:
    """
    Filter horizontal lines to find stop lines.

    Stop line criteria:
    - Wide (≥40% of frame width)
    - Reasonably centered (within 70% of center)

    Args:
      horizontal_lines: List of horizontal lines (0-10°)
      frame_width: Frame width in pixels

    Returns:
      Filtered list of likely stop lines
    """
    stop_lines = []
    frame_center_x = frame_width / 2.0

    for line in horizontal_lines:
      # Length filter: Stop lines are WIDE
      if line.length < frame_width * 0.4:
        continue

      # Centering filter: Stop lines cross center of lane
      lateral_offset_ratio = abs(line.center_x - frame_center_x) / frame_center_x
      if lateral_offset_ratio > 0.7:
        continue

      stop_lines.append(line)

    return stop_lines

  def filter_lane_lines(self, vertical_lines: List[DetectedLine], diagonal_lines: List[DetectedLine],
                       frame_width: int) -> Tuple[List[DetectedLine], List[DetectedLine]]:
    """
    Filter vertical/diagonal lines to find lane boundaries.

    Lane line criteria:
    - Located on sides (left 30% or right 30% of frame)
    - Long enough (minimum length)

    Args:
      vertical_lines: List of vertical lines (80-100°)
      diagonal_lines: List of diagonal lines (30-60°)
      frame_width: Frame width in pixels

    Returns:
      Tuple of (left_lane_lines, right_lane_lines)
    """
    left_lane_lines = []
    right_lane_lines = []

    all_lane_candidates = vertical_lines + diagonal_lines

    for line in all_lane_candidates:
      # Minimum length filter
      if line.length < 50:  # At least 50 pixels
        continue

      # Side filter: Lane lines should be on left or right side
      if line.center_x < frame_width * 0.3:
        # Left side of frame
        left_lane_lines.append(line)
      elif line.center_x > frame_width * 0.7:
        # Right side of frame
        right_lane_lines.append(line)

    return left_lane_lines, right_lane_lines

  def get_nearest_stop_line(self, stop_lines: List[DetectedLine]) -> Optional[DetectedLine]:
    """
    Get the nearest stop line (closest to bottom of frame = closest to vehicle).

    Args:
      stop_lines: List of stop line candidates

    Returns:
      Nearest stop line or None
    """
    if not stop_lines:
      return None

    # Nearest line has highest Y coordinate (closer to bottom)
    return max(stop_lines, key=lambda l: l.center_y)
