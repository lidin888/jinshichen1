#!/usr/bin/env python3
"""
Unit tests for road geometry extraction (Phase 2 Road Segmentation Integration).

Tests the extraction of road edges and lane lines from PP-LiteSeg segmentation
masks combined with stereo depth maps.
"""

import numpy as np
import pytest
import sys
sys.path.insert(0, '/home/vcar/EnhancedOpenpilot')

from selfdrive.groundd.ground_geometry import (
    extract_road_edges,
    edge_to_xyzdata,
    compute_edge_confidence,
    get_road_mask,
    _pixel_to_lateral,
    _pixel_to_vertical,
    ROAD_ID,
    SIDEWALK_ID,
    X_IDXS,
)


def test_pixel_to_lateral_conversion():
    """Test pixel → lateral offset conversion (pinhole camera model)."""
    # Camera parameters (typical stereo left)
    fx = 910.0
    cx = 640.0  # Image center

    # Test 1: Center pixel → 0.0m offset
    offset = _pixel_to_lateral(pixel_x=640.0, depth=10.0, fx=fx, cx=cx)
    assert abs(offset) < 0.01, f"Center pixel should be ~0m, got {offset:.3f}m"

    # Test 2: Left pixel → positive offset
    offset_left = _pixel_to_lateral(pixel_x=400.0, depth=10.0, fx=fx, cx=cx)
    assert offset_left < 0, f"Left pixel should be negative offset, got {offset_left:.3f}m"

    # Test 3: Right pixel → negative offset
    offset_right = _pixel_to_lateral(pixel_x=880.0, depth=10.0, fx=fx, cx=cx)
    assert offset_right > 0, f"Right pixel should be positive offset, got {offset_right:.3f}m"

    # Test 4: Offset scales linearly with depth
    offset_10m = _pixel_to_lateral(pixel_x=400.0, depth=10.0, fx=fx, cx=cx)
    offset_20m = _pixel_to_lateral(pixel_x=400.0, depth=20.0, fx=fx, cx=cx)
    assert abs(offset_20m / offset_10m - 2.0) < 0.01, "Offset should scale linearly with depth"


def test_pixel_to_vertical_conversion():
    """Test pixel → vertical offset conversion."""
    fy = 910.0
    cy = 360.0  # Image center (vertical)

    # Test 1: Center pixel → 0.0m offset
    offset = _pixel_to_vertical(pixel_y=360.0, depth=10.0, fy=fy, cy=cy)
    assert abs(offset) < 0.01, f"Center pixel should be ~0m, got {offset:.3f}m"

    # Test 2: Top pixel → positive offset (above camera)
    offset_top = _pixel_to_vertical(pixel_y=100.0, depth=10.0, fy=fy, cy=cy)
    assert offset_top > 0, f"Top pixel should be positive offset, got {offset_top:.3f}m"

    # Test 3: Bottom pixel → negative offset (below camera)
    offset_bottom = _pixel_to_vertical(pixel_y=600.0, depth=10.0, fy=fy, cy=cy)
    assert offset_bottom < 0, f"Bottom pixel should be negative offset, got {offset_bottom:.3f}m"


def test_extract_road_edges_basic():
    """Test basic road edge extraction from synthetic data."""
    # Create synthetic segmentation mask: road in center 300 pixels
    H, W = 720, 1280
    seg_mask = np.zeros((H, W), dtype=np.uint8)
    seg_mask[:, 490:790] = ROAD_ID  # 300 pixel wide road (centered)

    # Create flat depth map (10m everywhere)
    depth_map = np.full((H, W), 10.0, dtype=np.float32)

    # Extract edges
    left_edge, right_edge = extract_road_edges(seg_mask, depth_map)

    # Validate shape
    assert left_edge.shape == (33, 3), f"Left edge should be 33×3, got {left_edge.shape}"
    assert right_edge.shape == (33, 3), f"Right edge should be 33×3, got {right_edge.shape}"

    # Validate X coordinates match standard distances
    assert np.allclose(left_edge[:, 0], X_IDXS), "Left edge X should match X_IDXS"
    assert np.allclose(right_edge[:, 0], X_IDXS), "Right edge X should match X_IDXS"

    # Validate left > right (left edge should be more positive in lateral offset)
    # Due to camera projection, left pixels (smaller X) map to negative lateral offset
    # So we expect left_edge[:, 1] < right_edge[:, 1] in vehicle frame
    # Actually, let's check the first valid point
    assert left_edge[4, 1] < right_edge[4, 1], \
        f"Left edge should be < right edge in vehicle frame: left={left_edge[4, 1]:.2f}, right={right_edge[4, 1]:.2f}"


def test_extract_road_edges_with_sidewalk():
    """Test road edge extraction including sidewalk."""
    H, W = 720, 1280
    seg_mask = np.zeros((H, W), dtype=np.uint8)
    seg_mask[:, 400:600] = ROAD_ID  # 200 pixel road
    seg_mask[:, 350:400] = SIDEWALK_ID  # 50 pixel left sidewalk
    seg_mask[:, 600:650] = SIDEWALK_ID  # 50 pixel right sidewalk

    depth_map = np.full((H, W), 15.0, dtype=np.float32)

    # Test 1: Road only (exclude sidewalk)
    left_road, right_road = extract_road_edges(seg_mask, depth_map, include_sidewalk=False)

    # Test 2: Road + sidewalk
    left_both, right_both = extract_road_edges(seg_mask, depth_map, include_sidewalk=True)

    # With sidewalk, edges should be wider apart
    road_width = abs(left_road[10, 1] - right_road[10, 1])
    both_width = abs(left_both[10, 1] - right_both[10, 1])

    assert both_width > road_width, \
        f"Including sidewalk should increase width: road={road_width:.2f}m, both={both_width:.2f}m"


def test_extract_road_edges_insufficient_data():
    """Test handling of insufficient road pixels at distance."""
    H, W = 720, 1280
    # Very narrow road (only 10 pixels)
    seg_mask = np.zeros((H, W), dtype=np.uint8)
    seg_mask[:, 635:645] = ROAD_ID

    depth_map = np.full((H, W), 50.0, dtype=np.float32)

    left_edge, right_edge = extract_road_edges(seg_mask, depth_map)

    # Should still return 33 points, but many will be zero (insufficient data)
    assert left_edge.shape == (33, 3)
    assert right_edge.shape == (33, 3)

    # Check that some points have zero lateral offset (no data)
    zero_count_left = np.sum(left_edge[:, 1] == 0.0)
    zero_count_right = np.sum(right_edge[:, 1] == 0.0)

    # With very narrow road, expect many points to have insufficient data
    assert zero_count_left > 10, f"Expected many zero points, got {zero_count_left}"


def test_extract_road_edges_varying_depth():
    """Test edge extraction with realistic depth variation."""
    H, W = 720, 1280
    seg_mask = np.zeros((H, W), dtype=np.uint8)
    seg_mask[:, 490:790] = ROAD_ID

    # Create depth map with distance gradient (closer at bottom, farther at top)
    depth_map = np.zeros((H, W), dtype=np.float32)
    for row in range(H):
        # Linear depth gradient: 5m at bottom → 50m at top
        depth = 5.0 + (50.0 - 5.0) * (1.0 - row / H)
        depth_map[row, :] = depth

    left_edge, right_edge = extract_road_edges(seg_mask, depth_map)

    # Edges should be extracted at various distances
    # Check that we have detections across the distance range
    valid_left = np.sum(left_edge[:, 1] != 0.0)
    assert valid_left > 20, f"Expected >20 valid left edge points, got {valid_left}"

    # Lane width should vary (closer = narrower in pixels, but similar in meters)
    # Due to perspective, this is complex - just check we got reasonable data
    widths = abs(left_edge[:, 1] - right_edge[:, 1])
    valid_widths = widths[widths > 0.5]
    assert len(valid_widths) > 15, "Expected multiple valid width measurements"


def test_edge_to_xyzdata_conversion():
    """Test conversion of 3D edge points to XYZTData format."""
    # Create synthetic edge points (33 points along road edge)
    edge_points = np.zeros((33, 3), dtype=np.float32)
    edge_points[:, 0] = X_IDXS  # X: standard distances
    edge_points[:, 1] = 2.0  # Y: constant 2m lateral offset
    edge_points[:, 2] = 0.0  # Z: ground level

    xyzdata = edge_to_xyzdata(edge_points)

    # Validate structure
    assert len(xyzdata.x) == 33, f"Expected 33 X points, got {len(xyzdata.x)}"
    assert len(xyzdata.y) == 33, f"Expected 33 Y points, got {len(xyzdata.y)}"
    assert len(xyzdata.z) == 33, f"Expected 33 Z points, got {len(xyzdata.z)}"
    assert len(xyzdata.t) == 0, "Time array should be empty for static geometry"

    # Validate values
    assert np.allclose(xyzdata.x, X_IDXS), "X values should match X_IDXS"
    assert np.allclose(xyzdata.y, 2.0), "Y values should be constant 2.0m"
    assert np.allclose(xyzdata.z, 0.0), "Z values should be 0.0m"

    # Validate uncertainty estimates
    assert len(xyzdata.xStd) == 33
    assert len(xyzdata.yStd) == 33
    assert len(xyzdata.zStd) == 33
    assert all(s > 0 for s in xyzdata.xStd), "xStd should be positive"
    assert all(s > 0 for s in xyzdata.yStd), "yStd should be positive"


def test_compute_edge_confidence_high():
    """Test confidence computation with high-quality edge data."""
    # Create perfect edge data: all 33 points valid, consistent lane width
    left_edge = np.zeros((33, 3), dtype=np.float32)
    right_edge = np.zeros((33, 3), dtype=np.float32)

    left_edge[:, 0] = X_IDXS
    left_edge[:, 1] = 1.75  # Constant 1.75m left of center

    right_edge[:, 0] = X_IDXS
    right_edge[:, 1] = -1.75  # Constant 1.75m right of center

    confidence = compute_edge_confidence(left_edge, right_edge)

    # Should have high confidence (all data valid, consistent width of 3.5m)
    assert confidence > 0.8, f"Expected high confidence, got {confidence:.2f}"


def test_compute_edge_confidence_low():
    """Test confidence computation with poor-quality edge data."""
    # Create poor edge data: many zeros (missing data)
    left_edge = np.zeros((33, 3), dtype=np.float32)
    right_edge = np.zeros((33, 3), dtype=np.float32)

    left_edge[:, 0] = X_IDXS
    right_edge[:, 0] = X_IDXS

    # Only first 5 points have valid data
    left_edge[:5, 1] = 1.75
    right_edge[:5, 1] = -1.75

    confidence = compute_edge_confidence(left_edge, right_edge)

    # Should have low confidence (only 15% valid data)
    assert confidence < 0.3, f"Expected low confidence, got {confidence:.2f}"


def test_compute_edge_confidence_inconsistent_width():
    """Test confidence penalty for inconsistent lane width."""
    left_edge = np.zeros((33, 3), dtype=np.float32)
    right_edge = np.zeros((33, 3), dtype=np.float32)

    left_edge[:, 0] = X_IDXS
    right_edge[:, 0] = X_IDXS

    # Create varying lane width (1m to 5m) - very inconsistent
    for i in range(33):
        left_edge[i, 1] = 0.5 + 2.5 * (i / 33)  # 0.5m to 3.0m
        right_edge[i, 1] = -0.5 - 2.0 * (i / 33)  # -0.5m to -2.5m

    confidence = compute_edge_confidence(left_edge, right_edge)

    # Should have reduced confidence due to high width variance
    assert confidence < 0.7, f"Expected reduced confidence for inconsistent width, got {confidence:.2f}"


def test_get_road_mask():
    """Test road mask extraction utility."""
    # Create seg mask with road and sidewalk
    seg_mask = np.zeros((480, 640), dtype=np.uint8)
    seg_mask[200:400, 200:300] = ROAD_ID
    seg_mask[200:400, 150:200] = SIDEWALK_ID
    seg_mask[200:400, 300:350] = SIDEWALK_ID

    # Test 1: Road only
    road_only = get_road_mask(seg_mask, include_sidewalk=False)
    assert road_only[300, 250], "Road pixels should be True"
    assert not road_only[300, 175], "Sidewalk should be False (road only)"

    # Test 2: Road + sidewalk
    road_and_sidewalk = get_road_mask(seg_mask, include_sidewalk=True)
    assert road_and_sidewalk[300, 250], "Road pixels should be True"
    assert road_and_sidewalk[300, 175], "Sidewalk should be True (when included)"


def test_x_idxs_standard_distances():
    """Validate that X_IDXS matches expected standard distances."""
    # Should have 33 points
    assert len(X_IDXS) == 33, f"Expected 33 distance points, got {len(X_IDXS)}"

    # Should start at 0
    assert X_IDXS[0] == 0.0, f"First distance should be 0m, got {X_IDXS[0]}"

    # Should end near 192m
    assert 190 < X_IDXS[-1] < 195, f"Last distance should be ~192m, got {X_IDXS[-1]}"

    # Should be monotonically increasing
    assert np.all(np.diff(X_IDXS) > 0), "Distances should be monotonically increasing"

    # Should use quadratic spacing (denser near vehicle)
    spacing_near = X_IDXS[1] - X_IDXS[0]
    spacing_far = X_IDXS[-1] - X_IDXS[-2]
    assert spacing_far > spacing_near * 5, \
        f"Spacing should be denser near vehicle: near={spacing_near:.1f}m, far={spacing_far:.1f}m"


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s"])
