"""
Road geometry extraction from PP-LiteSeg segmentation + stereo depth.

Phase 2 Road Segmentation Integration - extracts lane lines and road edges.

This module processes semantic segmentation masks (from PP-LiteSeg) combined with
stereo depth maps to produce accurate 3D road geometry in the vehicle frame.

Key responsibilities:
  * Extract road edges from segmentation mask (class 0 = road)
  * Project 2D pixel coordinates to 3D using stereo depth
  * Sample at 33 standard distances (matching modeld X_IDXS)
  * Convert to XYZTData format for downstream consumers
  * Compute confidence scores based on data quality
"""

from __future__ import annotations

import numpy as np
from typing import Tuple, Optional
from cereal import log
from openpilot.common.swaglog import cloudlog

# Import standard distance sampling from modeld constants
try:
    from openpilot.selfdrive.modeld.constants import ModelConstants
    X_IDXS = np.array(ModelConstants.X_IDXS, dtype=np.float32)  # 33 points: 0-192m
except ImportError:
    # Fallback: quadratic spacing 0-192m (matches modeld pattern)
    def index_function(idx, max_val=192.0, max_idx=32):
        return max_val * ((idx / max_idx) ** 2)
    X_IDXS = np.array([index_function(i) for i in range(33)], dtype=np.float32)

# Cityscapes class IDs (PP-LiteSeg output)
ROAD_ID = 0
SIDEWALK_ID = 1

# Road edge detection parameters
MIN_ROAD_PIXELS_PER_DISTANCE = 10  # Minimum pixels needed for valid edge detection
ROAD_EDGE_SAFETY_MARGIN = 0.0  # No margin (report actual edge position)


def extract_road_edges(
    seg_mask: np.ndarray,
    depth_map: np.ndarray,
    camera_matrix: Optional[np.ndarray] = None,
    include_sidewalk: bool = False,
    x_distances: np.ndarray = X_IDXS
) -> Tuple[np.ndarray, np.ndarray]:
    """
    Extract left/right road edges from segmentation mask + stereo depth.

    This function:
    1. Identifies road/sidewalk pixels in segmentation mask
    2. For each of 33 standard distances, finds leftmost and rightmost road pixels
    3. Projects pixel coordinates to 3D vehicle frame using depth map
    4. Returns left/right edge trajectories

    Args:
        seg_mask: H×W uint8 segmentation mask (Cityscapes classes 0-18)
        depth_map: H×W float32 depth in meters (stereo output)
        camera_matrix: 3×3 camera intrinsics (if None, uses default calibration)
        include_sidewalk: If True, treats sidewalk (class 1) as drivable
        x_distances: Distance samples to extract edges at (default: 33 points, 0-192m)

    Returns:
        left_edge: 33×3 array [x, y, z] (left boundary at each distance)
        right_edge: 33×3 array [x, y, z] (right boundary at each distance)

    Example:
        >>> seg_mask = pp_liteseg.infer(frame_bgr)
        >>> left, right = extract_road_edges(seg_mask, depth_map)
        >>> print(f"Left edge at 10m: {left[4]}")  # X_IDXS[4] ≈ 10m
    """
    H, W = seg_mask.shape

    # 1. Extract drivable area mask
    road_mask = (seg_mask == ROAD_ID)
    if include_sidewalk:
        road_mask |= (seg_mask == SIDEWALK_ID)

    # 2. Validate depth map
    if depth_map.shape != seg_mask.shape:
        cloudlog.error(f"Depth map shape {depth_map.shape} != seg mask shape {seg_mask.shape}")
        return _empty_edges(x_distances)

    # 3. Get camera parameters for projection
    if camera_matrix is None:
        # Default stereo left camera parameters (placeholder - should load from calibration)
        fx = 910.0  # Focal length X (pixels)
        cx = W / 2.0  # Principal point X (pixels)
        cy = H / 2.0  # Principal point Y (pixels)
    else:
        fx = camera_matrix[0, 0]
        cx = camera_matrix[0, 2]
        cy = camera_matrix[1, 2]

    # 4. Sample edges at each distance
    left_edge = []
    right_edge = []

    for target_distance in x_distances:
        # Find all road pixels at this distance (±1m tolerance)
        distance_tolerance = 1.0  # meters
        dist_mask = (
            (depth_map >= target_distance - distance_tolerance) &
            (depth_map <= target_distance + distance_tolerance) &
            road_mask &
            np.isfinite(depth_map)
        )

        if np.sum(dist_mask) < MIN_ROAD_PIXELS_PER_DISTANCE:
            # Insufficient data at this distance
            left_edge.append([target_distance, 0.0, 0.0])
            right_edge.append([target_distance, 0.0, 0.0])
            continue

        # Get pixel coordinates of road at this distance
        ys, xs = np.where(dist_mask)

        # Find leftmost and rightmost pixels (in image coordinates)
        left_idx = np.argmin(xs)  # Leftmost pixel (minimum X)
        right_idx = np.argmax(xs)  # Rightmost pixel (maximum X)

        # Project to 3D vehicle frame
        # Left edge
        pixel_x_left = xs[left_idx]
        pixel_y_left = ys[left_idx]
        depth_left = depth_map[pixel_y_left, pixel_x_left]
        lateral_left = _pixel_to_lateral(pixel_x_left, depth_left, fx, cx)
        vertical_left = _pixel_to_vertical(pixel_y_left, depth_left, fx, cy)  # Approximate

        left_edge.append([
            target_distance,  # x (longitudinal)
            lateral_left,     # y (lateral, positive = left)
            vertical_left     # z (vertical, positive = up)
        ])

        # Right edge
        pixel_x_right = xs[right_idx]
        pixel_y_right = ys[right_idx]
        depth_right = depth_map[pixel_y_right, pixel_x_right]
        lateral_right = _pixel_to_lateral(pixel_x_right, depth_right, fx, cx)
        vertical_right = _pixel_to_vertical(pixel_y_right, depth_right, fx, cy)

        right_edge.append([
            target_distance,
            lateral_right,
            vertical_right
        ])

    return np.array(left_edge), np.array(right_edge)


def _pixel_to_lateral(pixel_x: float, depth: float, fx: float, cx: float) -> float:
    """
    Convert pixel X coordinate to lateral offset in meters.

    Uses pinhole camera model:
        lateral_offset = (pixel_x - cx) * depth / fx

    Args:
        pixel_x: Horizontal pixel coordinate
        depth: Depth in meters (from stereo)
        fx: Focal length X (pixels)
        cx: Principal point X (pixels)

    Returns:
        Lateral offset in meters (positive = left of camera center)
    """
    return (pixel_x - cx) * depth / fx


def _pixel_to_vertical(pixel_y: float, depth: float, fy: float, cy: float) -> float:
    """
    Convert pixel Y coordinate to vertical offset in meters.

    Uses pinhole camera model:
        vertical_offset = (cy - pixel_y) * depth / fy

    Note: Image Y increases downward, but vehicle Z increases upward,
    hence (cy - pixel_y) not (pixel_y - cy).

    Args:
        pixel_y: Vertical pixel coordinate
        depth: Depth in meters (from stereo)
        fy: Focal length Y (pixels, usually ≈ fx)
        cy: Principal point Y (pixels)

    Returns:
        Vertical offset in meters (positive = above camera center)
    """
    return (cy - pixel_y) * depth / fy


def _empty_edges(x_distances: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """Return empty edge arrays when no data available."""
    n = len(x_distances)
    left_edge = np.zeros((n, 3), dtype=np.float32)
    right_edge = np.zeros((n, 3), dtype=np.float32)
    left_edge[:, 0] = x_distances  # Preserve X distances
    right_edge[:, 0] = x_distances
    return left_edge, right_edge


def edge_to_xyzdata(edge_points: np.ndarray) -> log.XYZTData:
    """
    Convert 3D edge points to XYZTData format (compatible with modelV2).

    This format is consumed by pathd, controlsd, and other planning/control modules.

    Args:
        edge_points: 33×3 array [x, y, z] coordinates

    Returns:
        XYZTData message with:
          - x: 33 longitudinal positions (meters)
          - y: 33 lateral positions (meters)
          - z: 33 vertical positions (meters)
          - t: empty (static geometry has no time dimension)
          - xStd/yStd/zStd: uncertainty estimates
    """
    msg = log.XYZTData.new_message()

    # Extract coordinates
    msg.x = edge_points[:, 0].tolist()
    msg.y = edge_points[:, 1].tolist()
    msg.z = edge_points[:, 2].tolist()
    msg.t = []  # Empty for static geometry

    # Compute uncertainty (standard deviation of positions)
    # For now, use conservative estimates
    # TODO: Compute actual uncertainty from segmentation edge sharpness
    y_std = float(max(0.1, np.std(edge_points[:, 1]))) if len(edge_points) > 1 else 0.5
    z_std = float(max(0.05, np.std(edge_points[:, 2]))) if len(edge_points) > 1 else 0.1

    msg.xStd = [0.5] * 33  # Stereo depth uncertainty (~0.5m typical)
    msg.yStd = [float(y_std)] * 33  # Lateral uncertainty from edge variation
    msg.zStd = [float(z_std)] * 33  # Vertical uncertainty (usually small)

    return msg


def compute_edge_confidence(
    left_edge: np.ndarray,
    right_edge: np.ndarray,
    seg_mask: Optional[np.ndarray] = None
) -> float:
    """
    Compute confidence score for road edge detection.

    Confidence factors:
    1. Valid data ratio: % of 33 points with non-zero measurements
    2. Lane width consistency: Low variance in lane width across distances
    3. (Future) Segmentation edge sharpness: Clean road/non-road transitions

    Args:
        left_edge: 33×3 array [x, y, z]
        right_edge: 33×3 array [x, y, z]
        seg_mask: Optional segmentation mask for edge sharpness analysis

    Returns:
        Confidence score [0.0, 1.0] where:
          - 0.0 = No valid data
          - 0.5 = Partial data or inconsistent geometry
          - 1.0 = Perfect edge detection across all distances
    """
    # Factor 1: Valid data ratio
    left_valid = np.sum(left_edge[:, 1] != 0.0)
    right_valid = np.sum(right_edge[:, 1] != 0.0)
    valid_ratio = (left_valid + right_valid) / (2 * len(left_edge))

    # Factor 2: Lane width consistency
    widths = left_edge[:, 1] - right_edge[:, 1]  # Positive if left > right
    valid_widths = widths[widths > 0.5]  # Filter out invalid measurements

    if len(valid_widths) > 3:
        width_mean = np.mean(valid_widths)
        width_std = np.std(valid_widths)

        # Penalize high variance (inconsistent lane width)
        # Typical lane width: 3.0-3.5m, std should be <0.5m
        width_consistency = np.exp(-width_std / 0.5)  # Exponential decay

        # Sanity check: lane width should be reasonable (2.5m - 4.5m)
        if not (2.5 < width_mean < 4.5):
            width_consistency *= 0.5  # Reduce confidence for implausible width
    else:
        width_consistency = 0.0

    # Combined confidence (weighted average)
    confidence = 0.7 * valid_ratio + 0.3 * width_consistency

    return float(np.clip(confidence, 0.0, 1.0))


def get_road_mask(seg_mask: np.ndarray, include_sidewalk: bool = False) -> np.ndarray:
    """
    Extract binary road mask from segmentation.

    Helper function for visualizations and debugging.

    Args:
        seg_mask: H×W uint8 segmentation mask (Cityscapes classes)
        include_sidewalk: If True, includes sidewalk as drivable

    Returns:
        H×W bool array (True = drivable area)
    """
    road_mask = (seg_mask == ROAD_ID)
    if include_sidewalk:
        road_mask |= (seg_mask == SIDEWALK_ID)
    return road_mask
