#!/usr/bin/env python3
"""AXCL AXMODEL backend (pyaxengine)."""

from __future__ import annotations

import logging
from typing import Any

import numpy as np

try:
  from axengine import InferenceSession
  AXENGINE_AVAILABLE = True
except ImportError:
  AXENGINE_AVAILABLE = False

from ..base import AccelerationTask, HardwareBackend, SessionHandle

logger = logging.getLogger(__name__)


class AXModelBackend(HardwareBackend):
  backend_name = "axmodel"

  def __init__(self) -> None:
    self._session = None
    self._input_name = None

  def open(self, model_path: str, **kwargs: Any) -> SessionHandle:
    if not AXENGINE_AVAILABLE:
      raise ImportError("pyaxengine not installed; AXCL axmodel backend unavailable")
    providers = kwargs.get("providers", ["AXCLRTExecutionProvider"])
    provider_options = kwargs.get("provider_options")
    self._session = InferenceSession(model_path, providers=providers, provider_options=provider_options)
    self._input_name = self._session.get_inputs()[0].name
    return SessionHandle(name="axmodel", metadata={"model_path": model_path})

  def close(self, handle: SessionHandle) -> None:
    self._session = None
    handle.metadata["closed"] = True

  def process(self,
              handle: SessionHandle,
              task: AccelerationTask,
              *,
              inputs: dict[str, np.ndarray] | None = None,
              tensor: np.ndarray | None = None,
              **kwargs: Any):
    if self._session is None or self._input_name is None:
      raise RuntimeError("AXModel session not initialized")
    feed = inputs or {self._input_name: tensor}
    return self._session.run(None, feed)
