#!/usr/bin/env python3
"""
Unit tests for segmentation mask serialization (Phase 1 Road Segmentation Integration).

Tests the round-trip: stereod publishes mask → groundd receives and parses mask.
"""

import numpy as np
import pytest
import cereal.messaging as messaging


def test_segmentation_mask_serialization():
    """Test segmentation mask survives stereod → groundd round-trip."""
    # Create synthetic segmentation mask (Cityscapes format: classes 0-18)
    mask_orig = np.random.randint(0, 19, size=(512, 512), dtype=np.uint8)

    # Simulate stereod publishing (serialize)
    msg = messaging.new_message('stereoGround')
    msg.stereoGround.segmentationMask = mask_orig.tobytes()
    msg.stereoGround.segmentationMaskShape = list(mask_orig.shape)
    msg.stereoGround.hasSegmentation = True

    # Simulate groundd receiving (deserialize)
    h, w = msg.stereoGround.segmentationMaskShape
    mask_decoded = np.frombuffer(msg.stereoGround.segmentationMask, dtype=np.uint8).reshape(h, w)

    # Validate
    assert np.array_equal(mask_orig, mask_decoded), "Mask round-trip failed"
    assert mask_decoded.shape == (512, 512), f"Expected shape (512, 512), got {mask_decoded.shape}"
    assert mask_decoded.dtype == np.uint8, f"Expected dtype uint8, got {mask_decoded.dtype}"


def test_empty_segmentation_mask():
    """Test handling of empty segmentation mask (PP-LiteSeg disabled)."""
    msg = messaging.new_message('stereoGround')
    msg.stereoGround.segmentationMask = b''
    msg.stereoGround.segmentationMaskShape = [0, 0]
    msg.stereoGround.hasSegmentation = False

    # Should indicate no segmentation
    assert not msg.stereoGround.hasSegmentation
    assert len(msg.stereoGround.segmentationMask) == 0
    assert msg.stereoGround.segmentationMaskShape == [0, 0]


def test_road_class_extraction():
    """Test extracting road pixels from segmentation mask."""
    # Create mask with road (class 0) in center region
    mask = np.zeros((512, 512), dtype=np.uint8)
    mask[:, 100:400] = 0  # Road class (class 0 = road in Cityscapes)
    mask[:, :100] = 2      # Building (left)
    mask[:, 400:] = 8      # Vegetation (right)

    # Extract road mask
    road_mask = (mask == 0)

    # Validate
    assert road_mask[:, 100:400].all(), "Center region should be road"
    assert not road_mask[:, :100].any(), "Left region should not be road"
    assert not road_mask[:, 400:].any(), "Right region should not be road"

    # Calculate road percentage
    road_pixels = np.sum(road_mask)
    total_pixels = road_mask.size
    road_percentage = (road_pixels / total_pixels) * 100

    expected_percentage = (300 / 512) * 100  # 300 pixels wide road in 512 width
    assert abs(road_percentage - expected_percentage) < 1.0, \
        f"Road percentage {road_percentage:.1f}% differs from expected {expected_percentage:.1f}%"


def test_mask_size_mismatch_detection():
    """Test detection of corrupted mask data (size mismatch)."""
    # Create mask but claim wrong dimensions
    mask_orig = np.random.randint(0, 19, size=(512, 512), dtype=np.uint8)

    msg = messaging.new_message('stereoGround')
    msg.stereoGround.segmentationMask = mask_orig.tobytes()
    msg.stereoGround.segmentationMaskShape = [256, 256]  # WRONG dimensions
    msg.stereoGround.hasSegmentation = True

    # Try to parse (should detect mismatch)
    h, w = msg.stereoGround.segmentationMaskShape
    mask_bytes = np.frombuffer(msg.stereoGround.segmentationMask, dtype=np.uint8)

    expected_size = h * w
    actual_size = mask_bytes.size

    assert actual_size != expected_size, "Size mismatch should be detected"
    assert actual_size == 512 * 512, f"Actual size should be 512*512, got {actual_size}"
    assert expected_size == 256 * 256, f"Expected size should be 256*256, got {expected_size}"


def test_large_mask_bandwidth():
    """Test realistic mask size matches expected bandwidth."""
    # Typical camera resolution for stereo left: 1280×720 or 640×480
    test_sizes = [
        (512, 512),   # PP-LiteSeg default input
        (640, 480),   # VGA resolution
        (1280, 720),  # HD resolution
    ]

    for h, w in test_sizes:
        mask = np.random.randint(0, 19, size=(h, w), dtype=np.uint8)

        # Serialize
        mask_bytes = mask.tobytes()
        size_kb = len(mask_bytes) / 1024

        # Validate size (uint8: 1 byte per pixel)
        expected_kb = (h * w) / 1024
        assert size_kb == expected_kb, \
            f"Expected {expected_kb:.1f} KB for {h}×{w}, got {size_kb:.1f} KB"

        print(f"✅ {h}×{w} mask: {size_kb:.1f} KB")

    # At 15 Hz publishing rate, max bandwidth:
    # 1280×720 = 900 KB × 15 Hz = 13.5 MB/s (acceptable for msgq)


def test_cityscapes_class_distribution():
    """Test realistic Cityscapes class distribution in mask."""
    # Create realistic mask with typical road scene distribution
    mask = np.zeros((512, 512), dtype=np.uint8)

    # Bottom half: road (class 0)
    mask[256:, :] = 0

    # Middle: vehicles (class 13) and persons (class 11)
    mask[200:256, 100:200] = 13  # Car
    mask[200:256, 300:350] = 11  # Person

    # Top: sky (class 10) and buildings (class 2)
    mask[:150, :] = 10  # Sky
    mask[150:200, :] = 2  # Buildings

    # Validate class distribution
    unique_classes = np.unique(mask)
    assert 0 in unique_classes, "Road class missing"
    assert 10 in unique_classes, "Sky class missing"
    assert 2 in unique_classes, "Building class missing"

    # Road should be largest class
    class_counts = {c: np.sum(mask == c) for c in unique_classes}
    assert class_counts[0] > class_counts[10], "Road should be larger than sky"
    assert class_counts[0] > class_counts[2], "Road should be larger than buildings"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
