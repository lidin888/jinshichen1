"""
Centralized MPP encoder pool mirroring the existing RGA toolchain.

This module only tracks encoder reservations/config metadata; the actual
hardware encoding still happens inside native components (e.g. encoderd).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from threading import Lock
from typing import Dict, Optional

__all__ = [
  "MppEncoderConfig",
  "MppEncoderHandle",
  "MppEncoderPool",
  "MppNotAvailable",
  "get_mpp_pool",
]


class MppNotAvailable(RuntimeError):
  """Raised when the RK3588 MPP device nodes are missing on the host."""


def _device_present() -> bool:
  for candidate in ("/dev/mpp_service", "/dev/mpp_service_0", "/dev/mpp_srv"):
    if Path(candidate).exists():
      return True
  return False


@dataclass(slots=True)
class MppEncoderConfig:
  width: int
  height: int
  framerate: int = 30
  bitrate: int = 8_000_000
  codec: str = "h264"
  gop: int = 60


@dataclass(slots=True)
class MppEncoderHandle:
  encoder_id: int
  config: MppEncoderConfig


class MppEncoderPool:
  """
  Simple thread-safe registry of encoder reservations. Each consumer receives a
  unique handle that can be passed down to encoderd/VideoWriter to describe the
  stream they intend to record.
  """

  def __init__(self):
    self._available = _device_present()
    self._lock = Lock()
    self._next_id = 1
    self._encoders: Dict[int, MppEncoderConfig] = {}

  @property
  def available(self) -> bool:
    return self._available

  def allocate(self, config: MppEncoderConfig) -> MppEncoderHandle:
    if not self._available:
      raise MppNotAvailable("MPP encoder service not available on this platform")
    with self._lock:
      encoder_id = self._next_id
      self._next_id += 1
      self._encoders[encoder_id] = config
    return MppEncoderHandle(encoder_id=encoder_id, config=config)

  def release(self, handle: MppEncoderHandle) -> None:
    with self._lock:
      self._encoders.pop(handle.encoder_id, None)

  def current_config(self, handle: MppEncoderHandle) -> Optional[MppEncoderConfig]:
    with self._lock:
      return self._encoders.get(handle.encoder_id)

  def export_args(self, handle: MppEncoderHandle) -> dict[str, int | str] | None:
    cfg = self.current_config(handle)
    if cfg is None:
      return None
    return {
      "width": cfg.width,
      "height": cfg.height,
      "fps": cfg.framerate,
      "bitrate": cfg.bitrate,
      "codec": cfg.codec,
      "gop": cfg.gop,
    }


_MGR: Optional[MppEncoderPool] = None


def get_mpp_pool() -> MppEncoderPool:
  global _MGR
  if _MGR is None:
    _MGR = MppEncoderPool()
  return _MGR
