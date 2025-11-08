#!/usr/bin/env python3
"""AXCL/AXMODEL inference adapter (bridges HW backend to inference manager)."""

from __future__ import annotations

import logging
from typing import Any

import numpy as np

from openpilot.common.hwaccel.axmodel.backend import AXModelBackend
from openpilot.common.hwaccel.base import AccelerationTask

from ...inference.types import Backend, InferenceResult, ModelSpec
from ...inference.types import Detection as ManagerDetection
from ...inference.adapters.base import InferenceAdapter

logger = logging.getLogger(__name__)


class AXModelAdapter(InferenceAdapter):
  """Adapter stub for AX-M1 accelerators (pyaxengine path).

  The actual AXCL runtime integration will be added in a follow-up step.
  """

  def __init__(self, spec: ModelSpec) -> None:
    super().__init__(spec)
    self._backend = AXModelBackend()
    self._session = None
    self._task = AccelerationTask(name=f"axcl:{spec.model_id}", priority=spec.priority)

  def infer(self, _: np.ndarray, **__: Any) -> InferenceResult:
    raise RuntimeError("AX model adapter not implemented yet – tracked by inference manager TODO")
