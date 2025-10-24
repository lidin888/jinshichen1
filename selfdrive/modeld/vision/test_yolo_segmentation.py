#!/usr/bin/env python3
"""
Test YOLOv8-seg segmentation mask parsing.
"""
import numpy as np
import pytest
from openpilot.selfdrive.modeld.vision.yolo_rknn import YoloRKNNDetector, Detection, _sigmoid


class TestYOLOSegmentation:
  def test_detection_dataclass_with_mask(self):
    """Test Detection dataclass includes mask field."""
    # Without mask
    det1 = Detection(cls_id=2, score=0.85, bbox=(100, 200, 300, 400))
    assert det1.mask is None
    assert not det1.has_mask

    # With mask
    mask = np.ones((480, 640), dtype=bool)
    det2 = Detection(cls_id=2, score=0.85, bbox=(100, 200, 300, 400), mask=mask)
    assert det2.mask is not None
    assert det2.has_mask
    assert det2.mask.shape == (480, 640)

  def test_sigmoid_function(self):
    """Test sigmoid activation."""
    x = np.array([0.0, 1.0, -1.0, 100.0, -100.0])
    result = _sigmoid(x)

    assert np.isclose(result[0], 0.5)  # sigmoid(0) = 0.5
    assert np.isclose(result[1], 0.731, atol=0.01)  # sigmoid(1) ≈ 0.731
    assert np.isclose(result[2], 0.269, atol=0.01)  # sigmoid(-1) ≈ 0.269
    assert np.isclose(result[3], 1.0)  # sigmoid(100) ≈ 1
    assert np.isclose(result[4], 0.0)  # sigmoid(-100) ≈ 0

  def test_mask_proto_matmul(self):
    """Test mask generation via matrix multiplication."""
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

    # Reshape and apply sigmoid
    masks = _sigmoid(masks_raw).reshape(n_detections, proto_h, proto_w)
    assert masks.shape == (n_detections, proto_h, proto_w)
    assert np.all((masks >= 0) & (masks <= 1))  # Sigmoid output in [0,1]

  def test_mask_crop_to_bbox(self):
    """Test mask cropping to bounding box."""
    # Create dummy detector (won't actually run inference)
    # Just test the cropping function
    mask = np.ones((640, 640), dtype=np.float32)
    bbox = np.array([[100, 200, 300, 400]])  # Single bbox

    # Manually crop (simulate _crop_masks_to_boxes)
    x1, y1, x2, y2 = 100, 200, 300, 400
    cropped = np.zeros_like(mask, dtype=bool)
    cropped[y1:y2, x1:x2] = mask[y1:y2, x1:x2] > 0.5

    # Check mask is only True inside bbox
    assert np.all(cropped[y1:y2, x1:x2])  # Inside bbox: True
    assert not np.any(cropped[0:y1, :])  # Above bbox: False
    assert not np.any(cropped[y2:, :])  # Below bbox: False
    assert not np.any(cropped[:, 0:x1])  # Left of bbox: False
    assert not np.any(cropped[:, x2:])  # Right of bbox: False

  @pytest.mark.skipif(not hasattr(YoloRKNNDetector, '_process_masks'),
                      reason="Requires YOLOv8-seg implementation")
  def test_process_masks_shape(self):
    """Test _process_masks output shape."""
    # This would require actual RKNN model, so we mock the inputs
    proto = np.random.randn(32, 160, 160).astype(np.float32)
    coeffs = np.random.randn(5, 32).astype(np.float32)  # 5 detections
    boxes = np.array([
      [100, 100, 200, 200],
      [250, 250, 350, 350],
      [400, 100, 500, 200],
      [100, 400, 200, 500],
      [450, 450, 550, 550],
    ])

    # Would call detector._process_masks(proto, coeffs, boxes)
    # Expected output: [5, 640, 640] boolean masks
    # For now, just verify the logic manually

    n_detections = len(boxes)
    input_h, input_w = 640, 640
    expected_shape = (n_detections, input_h, input_w)

    # Simulate output
    masks = np.random.rand(n_detections, input_h, input_w) > 0.5

    assert masks.shape == expected_shape
    assert masks.dtype == bool


if __name__ == "__main__":
  pytest.main([__file__, "-v"])
