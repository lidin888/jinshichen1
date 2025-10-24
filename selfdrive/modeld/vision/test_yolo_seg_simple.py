#!/usr/bin/env python3
"""
Simple test for YOLOv8-seg segmentation (no pytest required).
"""
import numpy as np
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '../../..'))
from selfdrive.modeld.vision.yolo_rknn import Detection, _sigmoid


def test_detection_with_mask():
    print("Test 1: Detection dataclass with mask...")
    # Without mask
    det1 = Detection(cls_id=2, score=0.85, bbox=(100, 200, 300, 400))
    assert det1.mask is None
    assert not det1.has_mask
    print("  ✅ Detection without mask works")

    # With mask
    mask = np.ones((480, 640), dtype=bool)
    det2 = Detection(cls_id=2, score=0.85, bbox=(100, 200, 300, 400), mask=mask)
    assert det2.mask is not None
    assert det2.has_mask
    assert det2.mask.shape == (480, 640)
    print("  ✅ Detection with mask works")


def test_sigmoid():
    print("\nTest 2: Sigmoid activation...")
    x = np.array([0.0, 1.0, -1.0, 100.0, -100.0])
    result = _sigmoid(x)

    assert np.isclose(result[0], 0.5), f"sigmoid(0) = {result[0]}, expected 0.5"
    assert np.isclose(result[1], 0.731, atol=0.01), f"sigmoid(1) = {result[1]}, expected ~0.731"
    assert np.isclose(result[3], 1.0), f"sigmoid(100) = {result[3]}, expected ~1.0"
    assert np.isclose(result[4], 0.0), f"sigmoid(-100) = {result[4]}, expected ~0.0"
    print(f"  ✅ Sigmoid works: sigmoid([0, 1, -1]) = [{result[0]:.3f}, {result[1]:.3f}, {result[2]:.3f}]")


def test_mask_generation():
    print("\nTest 3: Mask generation via matrix multiplication...")
    # Simulate mask prototypes [32, H/4, W/4]
    proto_h, proto_w = 160, 160
    n_proto = 32
    proto = np.random.randn(n_proto, proto_h, proto_w).astype(np.float32)

    # Simulate mask coefficients for 2 detections [N, 32]
    n_detections = 2
    coeffs = np.random.randn(n_detections, n_proto).astype(np.float32)

    # Matrix multiplication
    proto_flat = proto.reshape(n_proto, -1)  # [32, H*W]
    masks_raw = np.matmul(coeffs, proto_flat)  # [2, H*W]

    assert masks_raw.shape == (n_detections, proto_h * proto_w)
    print(f"  ✅ Matmul shape correct: {masks_raw.shape}")

    # Reshape and apply sigmoid
    masks = _sigmoid(masks_raw).reshape(n_detections, proto_h, proto_w)
    assert masks.shape == (n_detections, proto_h, proto_w)
    assert np.all((masks >= 0) & (masks <= 1))  # Sigmoid output in [0,1]
    print(f"  ✅ Mask shape after sigmoid: {masks.shape}, range: [{masks.min():.3f}, {masks.max():.3f}]")


def test_mask_cropping():
    print("\nTest 4: Mask cropping to bbox...")
    mask = np.ones((640, 640), dtype=np.float32)
    x1, y1, x2, y2 = 100, 200, 300, 400

    # Crop mask to bbox
    cropped = np.zeros_like(mask, dtype=bool)
    cropped[y1:y2, x1:x2] = mask[y1:y2, x1:x2] > 0.5

    # Verify
    assert np.all(cropped[y1:y2, x1:x2])  # Inside bbox: True
    assert not np.any(cropped[0:y1, :])  # Above bbox: False
    assert not np.any(cropped[y2:, :])  # Below bbox: False

    pixels_inside = np.sum(cropped)
    expected_pixels = (y2 - y1) * (x2 - x1)
    assert pixels_inside == expected_pixels

    print(f"  ✅ Mask cropped to bbox: {pixels_inside} pixels inside ({y2-y1}×{x2-x1})")


def main():
    print("=" * 60)
    print("YOLOv8-seg Segmentation Tests")
    print("=" * 60)

    try:
        test_detection_with_mask()
        test_sigmoid()
        test_mask_generation()
        test_mask_cropping()

        print("\n" + "=" * 60)
        print("✅ All tests passed!")
        print("=" * 60)
        return 0

    except AssertionError as e:
        print(f"\n❌ Test failed: {e}")
        return 1
    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    exit(main())
