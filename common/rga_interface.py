"""High-level RGA interface wrapping the shared RK3588 pool.

All consumers should import helpers from this module rather than
reaching into :mod:`rga_pool` directly. The pool remains the single
point that touches the underlying hardware (librga), while this file
provides ergonomic helpers for resize/crop operations.
"""

from __future__ import annotations

from typing import Tuple, Optional, Any

import numpy as np

from openpilot.common.rga_pool import (
  rga_resize as _pool_resize,
  rga_resize_region as _pool_resize_region,
  rga_resize_for_yolo as _pool_resize_yolo,
  rga_resize_for_depth as _pool_resize_depth,
  get_rga_pool as _pool_get_pool,
  RgaSURF_FORMAT as _pool_format,
)

__all__ = [
  "rga_resize",
  "rga_resize_region",
  "rga_resize_for_yolo",
  "rga_resize_for_depth",
  "get_rga_pool",
  "RgaSURF_FORMAT",
]

RgaSURF_FORMAT = _pool_format


def rga_resize(image: np.ndarray,
               target_size: Tuple[int, int],
               input_format: Optional[str] = None) -> np.ndarray:
  return _pool_resize(image, target_size, input_format=input_format)


def rga_resize_region(image: np.ndarray,
                      bbox: Tuple[int, int, int, int],
                      target_size: Tuple[int, int],
                      input_format: str = "BGR") -> np.ndarray:
  return _pool_resize_region(image, bbox, target_size, input_format)


def rga_resize_for_yolo(image: np.ndarray) -> np.ndarray:
  return _pool_resize_yolo(image)


def rga_resize_for_depth(image: np.ndarray) -> np.ndarray:
  return _pool_resize_depth(image)


def get_rga_pool(*args: Any, **kwargs: Any):
  """Expose the shared pool for advanced use-cases (e.g. NV12 conversion)."""
  return _pool_get_pool(*args, **kwargs)
