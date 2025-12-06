#!/usr/bin/env python3
"""MPP encoder backend wrapper."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from openpilot.common.mpp_pool import (
  MppEncoderConfig,
  MppEncoderHandle,
)
from common.platform.accel import get_mpp_pool

from ..base import AccelerationTask, HardwareBackend, SessionHandle


@dataclass
class MPPEncodeResult:
  packet: bytes
  is_keyframe: bool
  timestamp_ns: int


class MPPEncoderBackend(HardwareBackend):
  backend_name = "mpp_encoder"

  def __init__(self) -> None:
    self._pool = get_mpp_pool()

  @property
  def available(self) -> bool:
    return self._pool.available

  def open(self,
           *,
           width: int,
           height: int,
           framerate: int = 30,
           bitrate: int = 8_000_000,
           codec: str = "h264",
           gop: int = 60,
           reservation_only: bool = False,
           **encoder_kwargs: Any) -> SessionHandle:
    """
    Reserve an encoder slot and optionally open an RK3588 hardware context.

    When ``reservation_only`` is True the method only allocates a handle from
    :mod:`common.mpp_pool` so higher layers can plan encoder usage without
    touching the hardware driver yet (mirrors the RGA pool workflow).
    """

    cfg = MppEncoderConfig(
      width=width,
      height=height,
      framerate=framerate,
      bitrate=bitrate,
      codec=codec,
      gop=gop,
    )

    reservation: MppEncoderHandle = self._pool.allocate(cfg)
    metadata: dict[str, Any] = {
      "config": cfg,
      "reservation": reservation,
      "reservation_only": reservation_only,
    }

    if not reservation_only:
      from openpilot.system.loggerd.encoder import mpp_encoder  # type: ignore
      ctx = mpp_encoder.open(
        width=width,
        height=height,
        framerate=framerate,
        bitrate=bitrate,
        codec=codec,
        gop=gop,
        **encoder_kwargs,
      )
      metadata["ctx"] = ctx

    return SessionHandle(name="mpp_encoder", metadata=metadata)

  def close(self, handle: SessionHandle) -> None:
    reservation: MppEncoderHandle | None = handle.metadata.pop("reservation", None)
    if reservation is not None:
      self._pool.release(reservation)

    ctx = handle.metadata.get("ctx")
    if ctx is not None:
      from openpilot.system.loggerd.encoder import mpp_encoder  # type: ignore
      mpp_encoder.close(ctx)

    handle.metadata["closed"] = True

  def process(self,
              handle: SessionHandle,
              task: AccelerationTask,
              *,
              vision_buf,
              timestamp_ns: int,
              **kwargs: Any) -> MPPEncodeResult:
    if "ctx" not in handle.metadata:
      raise RuntimeError("MPP encoder context not initialized for processing")

    from openpilot.system.loggerd.encoder import mpp_encoder  # type: ignore
    ctx = handle.metadata["ctx"]
    packet, is_keyframe = mpp_encoder.encode(ctx, vision_buf, timestamp_ns, **kwargs)
    return MPPEncodeResult(packet=packet, is_keyframe=is_keyframe, timestamp_ns=timestamp_ns)
