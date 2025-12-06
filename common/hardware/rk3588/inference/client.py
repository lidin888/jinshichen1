#!/usr/bin/env python3
"""Convenience client for daemons."""

from __future__ import annotations

from threading import Lock
from typing import Optional

import numpy as np

from .registry import ModelRegistry
from .scheduler import InferenceManager
from .types import InferenceResult

_manager: Optional[InferenceManager] = None
_lock = Lock()


def get_inference_manager() -> InferenceManager:
  global _manager
  with _lock:
    if _manager is None:
      registry = ModelRegistry()
      _manager = InferenceManager(registry)
    return _manager


def get_inference_client(manager: Optional[InferenceManager] = None) -> InferenceClient:
  """Get inference client instance."""
  return InferenceClient(manager)


class InferenceClient:
  """Thin wrapper used by daemons."""

  def __init__(self, manager: Optional[InferenceManager] = None) -> None:
    self._manager = manager or get_inference_manager()

  def infer(self, model_id: str, frame: np.ndarray, **kwargs) -> InferenceResult:
    return self._manager.infer(model_id, frame, **kwargs)
