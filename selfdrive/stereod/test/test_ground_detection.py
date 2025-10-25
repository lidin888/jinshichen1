#!/usr/bin/env python3
"""
Unit tests for ground detection in stereod.

Tests:
- Ground plane estimation
- Ground mask computation
- Metadata extraction
- YOLO exclusion mask
- Height deviation filtering
"""

import numpy as np
import pytest
from unittest.mock import Mock, MagicMock
from typing import List

# Import stereod components
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '../../..'))

from selfdrive.stereod.stereod import StereoCameraD
from openpilot.cereal import log


class TestGroundPlaneEstimation:
  """Test ground plane estimation from road surface points."""

  def test_ground_plane_with_valid_road_mask(self):
    """Test ground plane estimation with valid road mask."""
    # Create synthetic xyz_map: flat road at -1.5m height (camera above road)
    H, W = 720, 1280
    xyz_map = np.zeros((H, W, 3), dtype=np.float32)

    # Z (depth): increasing from 5m to 30m as you go down in image
    for y in range(H):
      depth = 5.0 + (y / H) * 25.0  # 5m to 30m
      xyz_map[y, :, 2] = depth

    # Y (height): constant -1.5m (ground below camera)
    xyz_map[:, :, 1] = -1.5

    # Road mask: lower 60% of frame
    road_mask = np.zeros((H, W), dtype=bool)
    road_mask[int(H * 0.4):, :] = True

    # Create mock stereod instance
    stereod = Mock(spec=StereoCameraD)
    stereod.left_cam = Mock()
    stereod.left_cam.H = H
    stereod.left_cam.W = W

    # Call method using mock
    ground_height, ground_plane_map = StereoCameraD._estimate_ground_plane(stereod, xyz_map, road_mask)

    # Verify ground height is close to -1.5m
    assert abs(ground_height - (-1.5)) < 0.1, f"Expected ground height -1.5m, got {ground_height}"

    # Verify ground plane map is filled
    assert ground_plane_map.shape == (H, W)
    assert np.all(np.isfinite(ground_plane_map))

  def test_ground_plane_with_no_valid_points(self):
    """Test ground plane estimation with no valid depth data."""
    H, W = 720, 1280
    xyz_map = np.full((H, W, 3), np.nan, dtype=np.float32)  # All invalid
    road_mask = np.ones((H, W), dtype=bool)

    stereod = Mock(spec=StereoCameraD)
    stereod.left_cam = Mock()
    stereod.left_cam.H = H
    stereod.left_cam.W = W

    ground_height, ground_plane_map = StereoCameraD._estimate_ground_plane(stereod, xyz_map, road_mask)

    # Should return 0 for ground height and zeros for plane map
    assert ground_height == 0.0
    assert np.all(ground_plane_map == 0.0)

  def test_ground_plane_with_slope(self):
    """Test ground plane estimation on sloped road."""
    H, W = 720, 1280
    xyz_map = np.zeros((H, W, 3), dtype=np.float32)

    # Create sloped ground: -1.5m at 10m, -2.0m at 30m (uphill)
    for y in range(H):
      depth = 10.0 + (y / H) * 20.0  # 10m to 30m
      height = -1.5 - (depth - 10.0) * 0.025  # 2.5cm drop per meter (2.5% grade)
      xyz_map[y, :, 2] = depth
      xyz_map[y, :, 1] = height

    road_mask = np.ones((H, W), dtype=bool)

    stereod = Mock(spec=StereoCameraD)
    stereod.left_cam = Mock()
    stereod.left_cam.H = H
    stereod.left_cam.W = W

    ground_height, ground_plane_map = StereoCameraD._estimate_ground_plane(stereod, xyz_map, road_mask)

    # Median height should be around -1.75m (midpoint of -1.5 to -2.0)
    assert -2.0 <= ground_height <= -1.5, f"Expected ground height between -2.0 and -1.5, got {ground_height}"


class TestGroundComputation:
  """Test ground mask computation from 4-way fusion."""

  def test_perfect_ground(self):
    """Test ground detection with perfect inputs."""
    H, W = 720, 1280
    xyz_map = np.zeros((H, W, 3), dtype=np.float32)

    # Perfect flat ground at -1.5m, depth 10m
    xyz_map[:, :, 1] = -1.5
    xyz_map[:, :, 2] = 10.0

    # Perfect ground plane map
    ground_plane_map = np.full((H, W), -1.5, dtype=np.float32)

    # No YOLO detections
    yolo_detections = []

    # Mock stereod
    stereod = Mock(spec=StereoCameraD)
    stereod.left_cam = Mock()
    stereod.left_cam.H = H
    stereod.left_cam.W = W

    ground_mask, metadata = StereoCameraD._compute_ground(
      stereod, xyz_map, None, yolo_detections, ground_plane_map
    )

    # Most of the frame should be ground (lower 60% fallback)
    ground_pixels = np.sum(ground_mask)
    total_pixels = H * W
    assert ground_pixels > total_pixels * 0.4, "Expected at least 40% ground coverage"

  def test_ground_with_bump(self):
    """Test that bumps > 15cm are excluded from ground."""
    H, W = 720, 1280
    xyz_map = np.zeros((H, W, 3), dtype=np.float32)

    # Flat ground except for a bump in center
    xyz_map[:, :, 1] = -1.5
    xyz_map[:, :, 2] = 10.0

    # Add 20cm bump in center (above threshold)
    bump_y = H // 2
    bump_x = W // 2
    xyz_map[bump_y-20:bump_y+20, bump_x-50:bump_x+50, 1] = -1.3  # 20cm higher

    ground_plane_map = np.full((H, W), -1.5, dtype=np.float32)
    yolo_detections = []

    stereod = Mock(spec=StereoCameraD)
    stereod.left_cam = Mock()
    stereod.left_cam.H = H
    stereod.left_cam.W = W

    ground_mask, metadata = StereoCameraD._compute_ground(
      stereod, xyz_map, None, yolo_detections, ground_plane_map
    )

    # Bump area should NOT be ground
    bump_region = ground_mask[bump_y-20:bump_y+20, bump_x-50:bump_x+50]
    assert np.sum(bump_region) < 100, "20cm bump should be excluded from ground"

  def test_ground_with_missing_depth(self):
    """Test that missing depth (potholes) are excluded from ground."""
    H, W = 720, 1280
    xyz_map = np.zeros((H, W, 3), dtype=np.float32)

    # Flat ground with valid depth
    xyz_map[:, :, 1] = -1.5
    xyz_map[:, :, 2] = 10.0

    # Create "pothole" - missing depth in center
    hole_y = H // 2
    hole_x = W // 2
    xyz_map[hole_y-30:hole_y+30, hole_x-30:hole_x+30, 2] = np.nan  # Missing depth

    ground_plane_map = np.full((H, W), -1.5, dtype=np.float32)
    yolo_detections = []

    stereod = Mock(spec=StereoCameraD)
    stereod.left_cam = Mock()
    stereod.left_cam.H = H
    stereod.left_cam.W = W

    ground_mask, metadata = StereoCameraD._compute_ground(
      stereod, xyz_map, None, yolo_detections, ground_plane_map
    )

    # Pothole area should NOT be ground
    hole_region = ground_mask[hole_y-30:hole_y+30, hole_x-30:hole_x+30]
    assert np.sum(hole_region) == 0, "Missing depth area should be excluded from ground"


class TestMetadataExtraction:
  """Test ground metadata extraction (boundaries, distances)."""

  def test_boundary_extraction_flat_road(self):
    """Test lateral boundary extraction on flat straight road."""
    H, W = 720, 1280
    xyz_map = np.zeros((H, W, 3), dtype=np.float32)

    # Create straight road: 3m wide lane
    for y in range(H):
      depth = 5.0 + (y / H) * 25.0  # 5m to 30m
      for x in range(W):
        lateral = -2.0 + (x / W) * 4.0  # -2m to +2m (4m span)

        # Ground is between -1.5m and +1.5m laterally (3m lane)
        if -1.5 <= lateral <= 1.5:
          xyz_map[y, x, 0] = lateral
          xyz_map[y, x, 1] = -1.5  # Height
          xyz_map[y, x, 2] = depth

    # Ground mask: road area only
    ground_mask = np.zeros((H, W), dtype=bool)
    for x in range(W):
      lateral = -2.0 + (x / W) * 4.0
      if -1.5 <= lateral <= 1.5:
        ground_mask[:, x] = True

    stereod = Mock(spec=StereoCameraD)
    metadata = StereoCameraD._extract_ground_metadata(stereod, ground_mask, xyz_map)

    # Check boundaries
    assert len(metadata['left_boundary']) == 7
    assert len(metadata['right_boundary']) == 7

    # Left boundary should be around +1.5m
    assert all(1.3 < lb < 1.7 for lb in metadata['left_boundary'] if lb != 0.0)

    # Right boundary should be around -1.5m
    assert all(-1.7 < rb < -1.3 for rb in metadata['right_boundary'] if rb != 0.0)

    # Width should be around 3m
    assert 2.5 < metadata['ground_width'] < 3.5

  def test_min_max_distance(self):
    """Test min/max ground distance extraction."""
    H, W = 720, 1280
    xyz_map = np.zeros((H, W, 3), dtype=np.float32)

    # Ground from 10m to 25m
    xyz_map[:, :, 2] = 15.0  # Constant depth
    ground_mask = np.zeros((H, W), dtype=bool)
    ground_mask[int(H * 0.3):int(H * 0.8), :] = True

    # Set depths to range
    for y in range(int(H * 0.3), int(H * 0.8)):
      depth = 10.0 + ((y - int(H * 0.3)) / (int(H * 0.5))) * 15.0
      xyz_map[y, :, 2] = depth

    stereod = Mock(spec=StereoCameraD)
    metadata = StereoCameraD._extract_ground_metadata(stereod, ground_mask, xyz_map)

    # Min distance should be close to 10m
    assert 9 < metadata['min_distance'] < 11, f"Expected min ~10m, got {metadata['min_distance']}"

    # Max distance should be close to 25m
    assert 24 < metadata['max_distance'] < 26, f"Expected max ~25m, got {metadata['max_distance']}"


class TestYOLOExclusionMask:
  """Test YOLO detection exclusion from ground."""

  def test_empty_detections(self):
    """Test with no YOLO detections."""
    H, W = 720, 1280
    detections = []

    stereod = Mock(spec=StereoCameraD)
    stereod.left_cam = Mock()
    stereod.left_cam.H = H
    stereod.left_cam.W = W

    mask = StereoCameraD._create_yolo_exclusion_mask(stereod, detections)

    # Should be all False (no exclusions)
    assert mask.shape == (H, W)
    assert not np.any(mask)

  def test_bbox_exclusion(self):
    """Test bounding box-based exclusion."""
    H, W = 720, 1280

    # Create mock detection with bbox
    det = Mock()
    det.cls_id = 2  # Vehicle class
    det.has_mask = False
    det.bbox = [400, 300, 600, 500]  # x1, y1, x2, y2

    detections = [det]

    stereod = Mock(spec=StereoCameraD)
    stereod.left_cam = Mock()
    stereod.left_cam.H = H
    stereod.left_cam.W = W

    mask = StereoCameraD._create_yolo_exclusion_mask(stereod, detections)

    # Region should be excluded
    assert np.any(mask[300:500, 400:600])

    # Outside region should not be excluded
    assert not np.any(mask[0:100, 0:100])


if __name__ == '__main__':
  pytest.main([__file__, '-v'])
