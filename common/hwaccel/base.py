#!/usr/bin/env python3
"""Shared dataclasses and interfaces for hardware accelerators."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, Optional


class BufferFormat(Enum):
  NV12 = "nv12"
  RGB = "rgb"
  BGR = "bgr"
  YUV420 = "yuv420"


@dataclass
class SessionHandle:
  """Opaque reference to an accelerator session."""
  name: str
  metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class AccelerationTask:
  """Generic task description consumed by backends."""
  name: str
  priority: int = 5
  metadata: Dict[str, Any] = field(default_factory=dict)


class HardwareBackend:
  """Interface implemented by concrete accelerator helpers."""

  backend_name: str = "generic"

  def open(self, **kwargs: Any) -> SessionHandle:  # pragma: no cover - interface
    raise NotImplementedError

  def close(self, handle: SessionHandle) -> None:  # pragma: no cover - interface
    raise NotImplementedError

  def process(self,
              handle: SessionHandle,
              task: AccelerationTask,
              **kwargs: Any) -> Any:  # pragma: no cover - interface
    raise NotImplementedError
