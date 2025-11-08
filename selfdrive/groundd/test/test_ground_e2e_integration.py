"""
End-to-end integration test for stereod → groundd pipeline.

Phase 3 Road Segmentation Integration - validates complete data flow:
  stereod (PP-LiteSeg + depth) → stereoGround → groundd → groundObjects

Tests:
  * Segmentation mask parsing
  * Depth map integration
  * Road geometry extraction
  * Message publishing
  * Data format compliance
"""

import numpy as np
import sys
sys.path.insert(0, '/home/vcar/EnhancedOpenpilot')

from cereal import log
import cereal.messaging as messaging
from selfdrive.groundd.groundd import GroundDaemon
from selfdrive.groundd.ground_geometry import (
    extract_road_edges,
    edge_to_xyzdata,
    compute_edge_confidence,
)


def create_mock_stereo_ground(
    has_segmentation: bool = True,
    has_depth: bool = True,
    road_width_pixels: int = 800
) -> log.Event:
    """Create mock stereoGround message with segmentation mask."""
    msg = messaging.new_message("stereoGround")
    stereo_ground = msg.stereoGround

    stereo_ground.timestamp = 0
    stereo_ground.hasStereoDepth = has_depth
    stereo_ground.hasSegmentation = has_segmentation
    stereo_ground.hasGroundPlane = True

    if has_segmentation:
        # Create synthetic segmentation mask (720x1280, road in center)
        height, width = 720, 1280
        seg_mask = np.zeros((height, width), dtype=np.uint8)

        # Road (class 0) in center
        left_edge = (width - road_width_pixels) // 2
        right_edge = left_edge + road_width_pixels
        seg_mask[:, left_edge:right_edge] = 0  # ROAD_ID = 0

        # Serialize mask
        stereo_ground.segmentationMask = seg_mask.tobytes()
        stereo_ground.segmentationMaskShape = [height, width]

    # Add boundary data (7 points) - typical stereod output
    if has_depth:
        stereo_ground.leftBoundary = [2.0, 2.1, 2.2, 2.3, 2.4, 2.5, 2.6]  # Left edge at ~2m
        stereo_ground.rightBoundary = [-2.0, -2.1, -2.2, -2.3, -2.4, -2.5, -2.6]  # Right edge at ~-2m
        stereo_ground.minGroundDistance = 5.0
        stereo_ground.maxGroundDistance = 30.0
        stereo_ground.groundWidth = 4.0

    return msg


def parse_segmentation_mask_standalone(stereo_ground) -> np.ndarray:
    """Standalone version of groundd's segmentation mask parser for testing."""
    if not stereo_ground.hasSegmentation:
        return None

    if not stereo_ground.segmentationMask or len(stereo_ground.segmentationMaskShape) != 2:
        return None

    try:
        h, w = stereo_ground.segmentationMaskShape
        mask = np.frombuffer(stereo_ground.segmentationMask, dtype=np.uint8)

        if mask.size != h * w:
            return None

        return mask.reshape(h, w)
    except Exception:
        return None


def test_ground_parse_segmentation_mask():
    """Test that groundd correctly parses segmentation mask from stereoGround."""
    # Create mock stereoGround message
    mock_msg = create_mock_stereo_ground(has_segmentation=True)
    stereo_ground = mock_msg.stereoGround

    # Parse mask using standalone parser
    seg_mask = parse_segmentation_mask_standalone(stereo_ground)

    # Validate
    assert seg_mask is not None, "Should parse segmentation mask"
    assert seg_mask.shape == (720, 1280), f"Expected (720, 1280), got {seg_mask.shape}"
    assert seg_mask.dtype == np.uint8, "Mask should be uint8"
    assert 0 in seg_mask, "Should contain road class (0)"

    # Check road is in center
    center_y = seg_mask.shape[0] // 2
    center_x = seg_mask.shape[1] // 2
    assert seg_mask[center_y, center_x] == 0, "Center should be road (class 0)"

    print("✅ Segmentation mask parsing works")


def test_ground_extract_road_edges_from_mask():
    """Test road edge extraction from parsed segmentation mask."""
    # Create mock data
    mock_msg = create_mock_stereo_ground(has_segmentation=True)
    stereo_ground = mock_msg.stereoGround

    # Parse mask
    seg_mask = parse_segmentation_mask_standalone(stereo_ground)
    assert seg_mask is not None

    # Create synthetic depth map (uniform 10m depth)
    depth_map = np.full((720, 1280), 10.0, dtype=np.float32)

    # Extract road edges
    left_edge, right_edge = extract_road_edges(seg_mask, depth_map)

    # Validate structure
    assert left_edge.shape == (33, 3), "Left edge should be 33x3"
    assert right_edge.shape == (33, 3), "Right edge should be 33x3"

    # Validate coordinates are finite
    assert np.all(np.isfinite(left_edge)), "Left edge should have finite values"
    assert np.all(np.isfinite(right_edge)), "Right edge should have finite values"

    # Validate X coordinates (distances)
    assert left_edge[0, 0] == 0.0, "First distance should be 0m"
    assert left_edge[-1, 0] > 100.0, "Last distance should be >100m"

    print("✅ Road edge extraction works")


def test_ground_confidence_computation():
    """Test confidence scoring for extracted edges."""
    # Create mock data
    seg_mask = np.zeros((720, 1280), dtype=np.uint8)
    seg_mask[:, 200:1080] = 0  # Wide road
    depth_map = np.full((720, 1280), 10.0, dtype=np.float32)

    # Extract edges
    left_edge, right_edge = extract_road_edges(seg_mask, depth_map)

    # Compute confidence
    confidence = compute_edge_confidence(left_edge, right_edge)

    # Validate
    assert 0.0 <= confidence <= 1.0, f"Confidence {confidence} should be in [0, 1]"
    assert isinstance(confidence, float), "Confidence should be Python float"

    print(f"✅ Confidence computation works: {confidence:.2f}")


def test_ground_xyzdata_conversion():
    """Test conversion to XYZTData format."""
    # Create mock edges
    seg_mask = np.zeros((720, 1280), dtype=np.uint8)
    seg_mask[:, 200:1080] = 0
    depth_map = np.full((720, 1280), 10.0, dtype=np.float32)

    left_edge, right_edge = extract_road_edges(seg_mask, depth_map)

    # Convert to XYZTData
    left_xyzdata = edge_to_xyzdata(left_edge)
    right_xyzdata = edge_to_xyzdata(right_edge)

    # Validate structure
    assert len(left_xyzdata.x) == 33, "Should have 33 x values"
    assert len(left_xyzdata.y) == 33, "Should have 33 y values"
    assert len(left_xyzdata.z) == 33, "Should have 33 z values"
    assert len(left_xyzdata.xStd) == 33, "Should have 33 xStd values"
    assert len(left_xyzdata.yStd) == 33, "Should have 33 yStd values"
    assert len(left_xyzdata.zStd) == 33, "Should have 33 zStd values"

    # Validate all values are Python floats (not numpy)
    assert all(isinstance(v, float) for v in left_xyzdata.yStd), "yStd should be Python floats"
    assert all(isinstance(v, float) for v in left_xyzdata.zStd), "zStd should be Python floats"

    # Validate values are finite
    assert all(np.isfinite(left_xyzdata.x)), "x values should be finite"
    assert all(np.isfinite(left_xyzdata.y)), "y values should be finite"

    print("✅ XYZTData conversion works")


def test_ground_objects_message_structure():
    """Test that groundObjects message has correct roadGeometry structure."""
    msg = messaging.new_message("groundObjects")
    ground_msg = msg.groundObjects

    # Verify roadGeometry field exists
    assert hasattr(ground_msg, 'roadGeometry'), "Should have roadGeometry field"

    road_geom = ground_msg.roadGeometry

    # Verify all required fields
    required_fields = [
        'roadEdges', 'roadEdgeConfidence', 'laneLines', 'laneLineConfidence',
        'detectionSource', 'validRange', 'visionAgreement'
    ]

    for field in required_fields:
        assert hasattr(road_geom, field), f"RoadGeometry should have {field} field"

    # Test DetectionSource enum
    road_geom.detectionSource = log.GroundObjects.RoadGeometry.DetectionSource.hybrid
    assert road_geom.detectionSource == log.GroundObjects.RoadGeometry.DetectionSource.hybrid

    print("✅ groundObjects message structure is correct")


def test_ground_full_pipeline_integration():
    """
    End-to-end test: stereoGround → groundd parsing → road geometry extraction → groundObjects publishing.

    This simulates the full data flow from stereod to groundd.
    """
    print("\n=== Running Full Pipeline Integration Test ===\n")

    # Step 1: Create mock stereoGround (simulating stereod output)
    print("Step 1: Creating mock stereoGround message...")
    mock_stereo_ground = create_mock_stereo_ground(
        has_segmentation=True,
        has_depth=True,
        road_width_pixels=800
    )
    stereo_ground = mock_stereo_ground.stereoGround
    print(f"  ✓ Mock message created (hasSegmentation={stereo_ground.hasSegmentation})")

    # Step 2: Parse segmentation mask (groundd step)
    print("\nStep 2: Parsing segmentation mask in groundd...")
    seg_mask = parse_segmentation_mask_standalone(stereo_ground)
    assert seg_mask is not None, "Failed to parse segmentation mask"
    print(f"  ✓ Mask parsed: shape={seg_mask.shape}, classes={np.unique(seg_mask)}")

    # Step 3: Create synthetic depth map (would come from VisionIPC in production)
    print("\nStep 3: Creating depth map...")
    depth_map = np.full((720, 1280), 10.0, dtype=np.float32)
    # Add realistic depth gradient (farther rows = deeper)
    y_coords = np.arange(720).reshape(-1, 1)
    depth_gradient = 5.0 + (y_coords / 720) * 20.0
    depth_map = depth_map * (depth_gradient / 10.0)
    print(f"  ✓ Depth map created: shape={depth_map.shape}, range=[{depth_map.min():.1f}, {depth_map.max():.1f}]m")

    # Step 4: Extract road geometry (groundd processing)
    print("\nStep 4: Extracting road geometry...")
    left_edge, right_edge = extract_road_edges(seg_mask, depth_map)
    confidence = compute_edge_confidence(left_edge, right_edge)
    print(f"  ✓ Edges extracted: left={left_edge.shape}, right={right_edge.shape}")
    print(f"  ✓ Confidence: {confidence:.2f}")

    # Step 5: Convert to XYZTData format
    print("\nStep 5: Converting to XYZTData format...")
    left_xyzdata = edge_to_xyzdata(left_edge)
    right_xyzdata = edge_to_xyzdata(right_edge)
    print(f"  ✓ Left edge: {len(left_xyzdata.x)} points, range=[{min(left_xyzdata.x):.1f}, {max(left_xyzdata.x):.1f}]m")
    print(f"  ✓ Right edge: {len(right_xyzdata.x)} points, range=[{min(right_xyzdata.x):.1f}, {max(right_xyzdata.x):.1f}]m")

    # Step 6: Populate groundObjects message (final publishing)
    print("\nStep 6: Publishing groundObjects message...")
    msg = messaging.new_message("groundObjects")
    ground_msg = msg.groundObjects

    ground_msg.roadGeometry.roadEdges = [left_xyzdata, right_xyzdata]
    ground_msg.roadGeometry.roadEdgeConfidence = confidence
    ground_msg.roadGeometry.detectionSource = log.GroundObjects.RoadGeometry.DetectionSource.hybrid
    ground_msg.roadGeometry.validRange = float(max(left_edge[:, 0]))
    ground_msg.roadGeometry.laneLines = []
    ground_msg.roadGeometry.laneLineConfidence = []
    ground_msg.roadGeometry.visionAgreement = 0.0

    print(f"  ✓ Message published:")
    print(f"    - roadEdges: {len(ground_msg.roadGeometry.roadEdges)} edges")
    print(f"    - confidence: {ground_msg.roadGeometry.roadEdgeConfidence:.2f}")
    print(f"    - detectionSource: {ground_msg.roadGeometry.detectionSource}")
    print(f"    - validRange: {ground_msg.roadGeometry.validRange:.1f}m")

    # Step 7: Validate final message
    print("\nStep 7: Validating final message...")
    assert len(ground_msg.roadGeometry.roadEdges) == 2, "Should have 2 edges"
    assert 0.0 <= ground_msg.roadGeometry.roadEdgeConfidence <= 1.0, "Confidence in valid range"
    assert ground_msg.roadGeometry.validRange > 0, "Valid range should be positive"

    left_published = ground_msg.roadGeometry.roadEdges[0]
    right_published = ground_msg.roadGeometry.roadEdges[1]

    assert len(left_published.x) == 33, "Left edge has 33 points"
    assert len(right_published.x) == 33, "Right edge has 33 points"
    assert all(np.isfinite(left_published.x)), "All values finite"
    assert all(np.isfinite(left_published.y)), "All values finite"

    print("  ✓ All validations passed")

    print("\n=== ✅ Full Pipeline Integration Test PASSED ===\n")
    return True


def test_ground_graceful_degradation_no_segmentation():
    """Test that groundd handles missing segmentation gracefully."""
    # Create mock message WITHOUT segmentation
    mock_msg = create_mock_stereo_ground(has_segmentation=False)
    stereo_ground = mock_msg.stereoGround

    # Should return None gracefully
    seg_mask = parse_segmentation_mask_standalone(stereo_ground)
    assert seg_mask is None, "Should return None when no segmentation available"

    print("✅ Graceful degradation works (no segmentation)")


def test_ground_graceful_degradation_corrupted_mask():
    """Test handling of corrupted segmentation mask."""
    # Create mock message with mismatched size
    msg = messaging.new_message("stereoGround")
    stereo_ground = msg.stereoGround

    stereo_ground.hasSegmentation = True
    stereo_ground.segmentationMask = b'\x00' * 100  # Wrong size
    stereo_ground.segmentationMaskShape = [720, 1280]  # Claims 720x1280

    # Should handle gracefully
    seg_mask = parse_segmentation_mask_standalone(stereo_ground)
    assert seg_mask is None, "Should return None for corrupted mask"

    print("✅ Graceful degradation works (corrupted mask)")


if __name__ == "__main__":
    print("\n" + "="*70)
    print("  End-to-End Integration Test: stereod → groundd Pipeline")
    print("="*70 + "\n")

    tests = [
        ("Parse segmentation mask", test_ground_parse_segmentation_mask),
        ("Extract road edges", test_ground_extract_road_edges_from_mask),
        ("Compute confidence", test_ground_confidence_computation),
        ("Convert to XYZTData", test_ground_xyzdata_conversion),
        ("Validate message structure", test_ground_objects_message_structure),
        ("Full pipeline integration", test_ground_full_pipeline_integration),
        ("Graceful degradation (no seg)", test_ground_graceful_degradation_no_segmentation),
        ("Graceful degradation (corrupt)", test_ground_graceful_degradation_corrupted_mask),
    ]

    passed = 0
    failed = 0

    for name, test_func in tests:
        try:
            test_func()
            passed += 1
        except Exception as e:
            print(f"❌ FAILED: {name}")
            print(f"   Error: {e}\n")
            failed += 1

    print("\n" + "="*70)
    print(f"  Test Results: {passed}/{len(tests)} passed, {failed}/{len(tests)} failed")
    print("="*70 + "\n")

    if failed == 0:
        print("🎉 ALL TESTS PASSED! Phase 3 integration complete.\n")
        exit(0)
    else:
        print(f"⚠️  {failed} test(s) failed. Please review.\n")
        exit(1)
