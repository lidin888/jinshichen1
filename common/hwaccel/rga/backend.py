#!/usr/bin/env python3
"""Wrapper around the shared RGA pool using the accelerator interface."""

from __future__ import annotations

from typing import Any, Tuple

import numpy as np

from common.platform.accel import get_rga_pool
from openpilot.common.rga_interface import rga_resize, rga_resize_region, RgaSURF_FORMAT

from ..base import AccelerationTask, HardwareBackend, SessionHandle


class RGABackend(HardwareBackend):
  backend_name = "rga"

  def __init__(self) -> None:
    self._pools: dict[int, Any] = {}

  def open(self, width: int, height: int, stream_type: Any | None = None, **kwargs: Any) -> SessionHandle:
    pool = get_rga_pool(width, height, stream_type) if stream_type is not None else get_rga_pool(width, height)
    handle = SessionHandle(name=f"rga_pool_{len(self._pools)+1}", metadata={"width": width, "height": height, "stream": stream_type})
    self._pools[id(handle)] = pool
    return handle

  def close(self, handle: SessionHandle) -> None:
    pool = self._pools.pop(id(handle), None)
    if pool is not None and hasattr(pool, "clear"):
      try:
        pool.clear()
      except Exception:
        pass
    handle.metadata["closed"] = True

  def process(self,
              handle: SessionHandle,
              task: AccelerationTask,
              *,
              frame: np.ndarray,
              target_size: Tuple[int, int],
              bbox: Tuple[int, int, int, int] | None = None,
              operation: str = "resize",
              output_format: Any | None = None,
              **_: Any) -> np.ndarray:
    pool = self._pools.get(id(handle))
    if pool is None:
      raise RuntimeError("RGA handle not initialized")

    if operation == "nv12":
      pool.set_input_array(frame)
      fmt = output_format or RgaSURF_FORMAT.RK_FORMAT_YCbCr_420_SP
      output = pool.get_output(target_size[0], target_size[1], fmt)
      if output is None or not getattr(output, "valid", False):
        raise RuntimeError("RGA NV12 conversion failed")
      return output.to_numpy()

    if bbox is None:
      return rga_resize(frame, target_size)
    return rga_resize_region(frame, bbox, target_size)
