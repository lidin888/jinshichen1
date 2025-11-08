#!/usr/bin/env python3
"""MPP encoder backend wrapper."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..base import AccelerationTask, HardwareBackend, SessionHandle


@dataclass
class MPPEncodeResult:
  packet: bytes
  is_keyframe: bool
  timestamp_ns: int


class MPPEncoderBackend(HardwareBackend):
  backend_name = "mpp_encoder"

  def open(self, **kwargs: Any) -> SessionHandle:
    from openpilot.system.loggerd.encoder import mpp_encoder  # type: ignore
    ctx = mpp_encoder.open(**kwargs)
    return SessionHandle(name="mpp_encoder", metadata={"ctx": ctx})

  def close(self, handle: SessionHandle) -> None:
    from openpilot.system.loggerd.encoder import mpp_encoder  # type: ignore
    ctx = handle.metadata.get("ctx")
    if ctx is not None:
      mpp_encoder.close(ctx)
    handle.metadata["closed"] = True

  def process(self,
              handle: SessionHandle,
              task: AccelerationTask,
              *,
              vision_buf,
              timestamp_ns: int,
              **kwargs: Any) -> MPPEncodeResult:
    from openpilot.system.loggerd.encoder import mpp_encoder  # type: ignore
    ctx = handle.metadata["ctx"]
    packet, is_keyframe = mpp_encoder.encode(ctx, vision_buf, timestamp_ns, **kwargs)
    return MPPEncodeResult(packet=packet, is_keyframe=is_keyframe, timestamp_ns=timestamp_ns)
