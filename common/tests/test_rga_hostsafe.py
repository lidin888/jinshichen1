import numpy as np
import pytest

cv2 = pytest.importorskip("cv2")


def test_rga_interface_resize_region():
  from openpilot.common import rga_interface

  src = np.random.randint(0, 255, (4, 4, 3), dtype=np.uint8)
  out = rga_interface.rga_resize_region(src, (1, 1, 3, 3), (2, 2), input_format="BGR")
  assert out.shape == (2, 2, 3)
  assert out.dtype == np.uint8


def test_rga_resize_helpers():
  from openpilot.common.hardware.rk3588 import rga

  src = np.random.randint(0, 255, (4, 6, 3), dtype=np.uint8)
  out_plain = rga.resize(src, 3, 2)
  assert out_plain.shape == (2, 3, 3)
  assert out_plain.dtype == np.uint8

  out_letterbox = rga.resize_letterbox(src, 8, 4)
  assert out_letterbox.shape == (4, 8, 3)
  assert out_letterbox.dtype == np.uint8
