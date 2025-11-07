"""
High-level helpers for the shared MPP encoder pool.

Consumers should import :class:`MppEncoderInterface` from here to keep their
code aligned with the RGA interface pattern.
"""

from __future__ import annotations

from typing import Optional

from openpilot.common.mpp_pool import (
  MppEncoderConfig,
  MppEncoderHandle,
  MppEncoderPool,
  MppNotAvailable,
  get_mpp_pool,
)

__all__ = [
  "MppEncoderConfig",
  "MppEncoderInterface",
  "MppNotAvailable",
]


class MppEncoderInterface:
  """
  Thin OO wrapper that mirrors :mod:`common.rga_interface`. It keeps track of a
  single reservation/handle and exposes helpers to retrieve VideoWriter-friendly
  arguments.
  """

  def __init__(self, pool: Optional[MppEncoderPool] = None):
    self._pool = pool or get_mpp_pool()
    self._handle: Optional[MppEncoderHandle] = None

  @property
  def available(self) -> bool:
    return self._pool.available

  def configure(self, config: MppEncoderConfig) -> MppEncoderHandle:
    self.release()
    self._handle = self._pool.allocate(config)
    return self._handle

  def export_args(self) -> dict[str, int | str] | None:
    if self._handle is None:
      return None
    return self._pool.export_args(self._handle)

  def current_config(self) -> Optional[MppEncoderConfig]:
    if self._handle is None:
      return None
    return self._pool.current_config(self._handle)

  def release(self) -> None:
    if self._handle is not None:
      self._pool.release(self._handle)
      self._handle = None
