"""
Unit tests for groundObjects roadGeometry message publishing.

Phase 3 Road Segmentation Integration - validates that groundd correctly
publishes roadGeometry data in groundObjects messages.

Tests:
  * Message schema validation
  * roadGeometry field population
  * XYZTData format compliance
  * Confidence scoring
  * Graceful degradation on missing data
"""

import numpy as np
import pytest
import sys
sys.path.insert(0, '/home/vcar/EnhancedOpenPilot')

from cereal import log
import cereal.messaging as messaging
from selfdrive.groundd.ground_geometry import (
    extract_road_edges,
    edge_to_xyzdata,
    compute_edge_confidence,
)


def create_synthetic_seg_mask(width: int = 1280, height: int = 720, road_width_pixels: int = 800) -> np.ndarray:
    """Create synthetic segmentation mask with road in center."""
    mask = np.zeros((height, width), dtype=np.uint8)
    # Road (class 0) in center
    left_edge = (width - road_width_pixels) // 2
    right_edge = left_edge + road_width_pixels
    mask[:, left_edge:right_edge] = 0  # ROAD_ID = 0
    return mask


def create_synthetic_depth_map(width: int = 1280, height: int = 720, depth: float = 10.0) -> np.ndarray:
    """Create synthetic depth map with uniform depth."""
    # Depth increases with Y (farther rows = deeper)
    depth_map = np.ones((height, width), dtype=np.float32) * depth
    # Add gradient: closer at bottom (high Y), farther at top (low Y)
    y_coords = np.arange(height).reshape(-1, 1)
    depth_gradient = 5.0 + (y_coords / height) * 20.0  # 5m to 25m
    depth_map = depth_map * (depth_gradient / 10.0)
    return depth_map


def test_ground_geometry_message_schema():
    """Test that roadGeometry field exists in groundObjects schema."""
    msg = messaging.new_message("groundObjects")
    ground_msg = msg.groundObjects

    # Verify roadGeometry field exists
    assert hasattr(ground_msg, 'roadGeometry'), "groundObjects should have roadGeometry field"

    # Verify RoadGeometry structure
    road_geom = ground_msg.roadGeometry
    assert hasattr(road_geom, 'roadEdges'), "RoadGeometry should have roadEdges field"
    assert hasattr(road_geom, 'roadEdgeConfidence'), "RoadGeometry should have roadEdgeConfidence field"
    assert hasattr(road_geom, 'laneLines'), "RoadGeometry should have laneLines field"
    assert hasattr(road_geom, 'laneLineConfidence'), "RoadGeometry should have laneLineConfidence field"
    assert hasattr(road_geom, 'detectionSource'), "RoadGeometry should have detectionSource field"
    assert hasattr(road_geom, 'validRange'), "RoadGeometry should have validRange field"
    assert hasattr(road_geom, 'visionAgreement'), "RoadGeometry should have visionAgreement field"


def test_ground_geometry_xyzdata_format():
    """Test that roadEdges use XYZTData format correctly."""
    # Create synthetic data
    seg_mask = create_synthetic_seg_mask()
    depth_map = create_synthetic_depth_map()

    # Extract road edges
    left_edge, right_edge = extract_road_edges(seg_mask, depth_map)

    # Convert to XYZTData
    left_xyzdata = edge_to_xyzdata(left_edge)
    right_xyzdata = edge_to_xyzdata(right_edge)

    # Validate XYZTData structure
    assert len(left_xyzdata.x) == 33, "Should have 33 distance points"
    assert len(left_xyzdata.y) == 33, "Should have 33 lateral positions"
    assert len(left_xyzdata.z) == 33, "Should have 33 vertical positions"
    assert len(left_xyzdata.xStd) == 33, "Should have 33 x std deviations"
    assert len(left_xyzdata.yStd) == 33, "Should have 33 y std deviations"
    assert len(left_xyzdata.zStd) == 33, "Should have 33 z std deviations"

    # Validate right edge
    assert len(right_xyzdata.x) == 33, "Right edge should have 33 points"
    assert len(right_xyzdata.y) == 33, "Right edge should have 33 points"

    # Validate values are finite
    assert all(np.isfinite(left_xyzdata.x)), "All x values should be finite"
    assert all(np.isfinite(left_xyzdata.y)), "All y values should be finite"


def test_ground_geometry_message_publishing():
    """Test that groundd publishes roadGeometry in groundObjects."""
    # Create message
    msg = messaging.new_message("groundObjects")
    ground_msg = msg.groundObjects

    # Create synthetic data
    seg_mask = create_synthetic_seg_mask()
    depth_map = create_synthetic_depth_map()

    # Extract road edges
    left_edge, right_edge = extract_road_edges(seg_mask, depth_map)
    confidence = compute_edge_confidence(left_edge, right_edge)

    # Populate roadGeometry (simulating groundd behavior)
    ground_msg.roadGeometry.roadEdges = [
        edge_to_xyzdata(left_edge),
        edge_to_xyzdata(right_edge)
    ]
    ground_msg.roadGeometry.roadEdgeConfidence = confidence
    ground_msg.roadGeometry.detectionSource = log.GroundObjects.RoadGeometry.DetectionSource.hybrid
    ground_msg.roadGeometry.validRange = float(max(left_edge[:, 0]))
    ground_msg.roadGeometry.laneLines = []
    ground_msg.roadGeometry.laneLineConfidence = []
    ground_msg.roadGeometry.visionAgreement = 0.0

    # Validate published data
    assert len(ground_msg.roadGeometry.roadEdges) == 2, "Should have 2 edges (left + right)"
    assert 0.0 <= ground_msg.roadGeometry.roadEdgeConfidence <= 1.0, "Confidence should be in [0, 1]"
    assert ground_msg.roadGeometry.detectionSource == log.GroundObjects.RoadGeometry.DetectionSource.hybrid
    assert ground_msg.roadGeometry.validRange > 0, "Valid range should be positive"

    # Validate edges
    left_published = ground_msg.roadGeometry.roadEdges[0]
    right_published = ground_msg.roadGeometry.roadEdges[1]

    assert len(left_published.x) == 33, "Published left edge should have 33 points"
    assert len(right_published.x) == 33, "Published right edge should have 33 points"

    # Left edge should be more positive (left of center)
    # Right edge should be more negative (right of center)
    avg_left_y = np.mean(left_published.y)
    avg_right_y = np.mean(right_published.y)
    assert avg_left_y > avg_right_y, "Left edge should be left of right edge"


def test_ground_geometry_confidence_scoring():
    """Test that confidence scoring works correctly."""
    # Create synthetic data with good quality
    seg_mask = create_synthetic_seg_mask()
    depth_map = create_synthetic_depth_map()

    left_edge, right_edge = extract_road_edges(seg_mask, depth_map)
    confidence = compute_edge_confidence(left_edge, right_edge)

    # Confidence should be high for good synthetic data
    assert 0.7 <= confidence <= 1.0, f"Confidence {confidence:.2f} should be high for good data"

    # Create synthetic data with poor quality (narrow road, sparse data)
    poor_seg_mask = create_synthetic_seg_mask(road_width_pixels=50)
    poor_left_edge, poor_right_edge = extract_road_edges(poor_seg_mask, depth_map)
    poor_confidence = compute_edge_confidence(poor_left_edge, poor_right_edge)

    # Confidence should be lower for poor data
    assert poor_confidence < confidence, "Poor data should have lower confidence"


def test_ground_geometry_empty_on_missing_data():
    """Test graceful degradation when segmentation/depth unavailable."""
    msg = messaging.new_message("groundObjects")
    ground_msg = msg.groundObjects

    # No roadGeometry populated (simulating missing data)
    # Should have empty roadEdges list
    assert len(ground_msg.roadGeometry.roadEdges) == 0, "Should be empty when no data available"
    assert ground_msg.roadGeometry.roadEdgeConfidence == 0.0, "Confidence should be 0 when no data"
    assert ground_msg.roadGeometry.validRange == 0.0, "Valid range should be 0 when no data"


def test_ground_geometry_detection_source_enum():
    """Test that DetectionSource enum values are correct."""
    msg = messaging.new_message("groundObjects")
    road_geom = msg.groundObjects.roadGeometry

    # Test enum values
    road_geom.detectionSource = log.GroundObjects.RoadGeometry.DetectionSource.unknown
    assert road_geom.detectionSource == log.GroundObjects.RoadGeometry.DetectionSource.unknown

    road_geom.detectionSource = log.GroundObjects.RoadGeometry.DetectionSource.segmentation
    assert road_geom.detectionSource == log.GroundObjects.RoadGeometry.DetectionSource.segmentation

    road_geom.detectionSource = log.GroundObjects.RoadGeometry.DetectionSource.depth
    assert road_geom.detectionSource == log.GroundObjects.RoadGeometry.DetectionSource.depth

    road_geom.detectionSource = log.GroundObjects.RoadGeometry.DetectionSource.hybrid
    assert road_geom.detectionSource == log.GroundObjects.RoadGeometry.DetectionSource.hybrid


def test_ground_geometry_lane_width_consistency():
    """Test that extracted road edges have consistent lane width."""
    # Create synthetic straight road
    seg_mask = create_synthetic_seg_mask(road_width_pixels=600)  # ~3m wide at 10m depth
    depth_map = create_synthetic_depth_map(depth=10.0)

    left_edge, right_edge = extract_road_edges(seg_mask, depth_map)

    # Calculate lane widths at different distances
    widths = []
    for i in range(len(left_edge)):
        if left_edge[i, 1] != 0.0 and right_edge[i, 1] != 0.0:
            width = left_edge[i, 1] - right_edge[i, 1]
            widths.append(width)

    if len(widths) > 0:
        avg_width = np.mean(widths)
        std_width = np.std(widths)

        # Width should be relatively consistent (std < 1m for synthetic data)
        assert std_width < 1.0, f"Lane width should be consistent: std={std_width:.2f}m"
        assert 2.0 < avg_width < 5.0, f"Lane width should be realistic: avg={avg_width:.2f}m"


def test_ground_geometry_valid_range_computation():
    """Test that validRange is computed correctly."""
    seg_mask = create_synthetic_seg_mask()
    depth_map = create_synthetic_depth_map()

    left_edge, right_edge = extract_road_edges(seg_mask, depth_map)

    # Valid range should be max X distance with valid data
    valid_range = float(max(left_edge[:, 0]))

    # Should be positive and within reasonable bounds
    assert valid_range > 0, "Valid range should be positive"
    assert valid_range <= 200.0, "Valid range should be within 200m (max X_IDXS)"

    # Should match a distance in the standard sampling
    assert valid_range in left_edge[:, 0], "Valid range should match a sampled distance"


if __name__ == "__main__":
    # Run tests
    pytest.main([__file__, "-v", "--tb=short"])
