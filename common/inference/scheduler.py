#!/usr/bin/env python3
"""Synchronous inference manager implementation."""

from __future__ import annotations

import logging
from threading import Lock
from typing import Dict

import numpy as np

from .adapters import AXModelAdapter, RKNNYoloAdapter
from .adapters.base import InferenceAdapter
from .registry import ModelRegistry
from .types import Backend, InferenceResult, ModelSpec, TaskType

logger = logging.getLogger(__name__)


class InferenceManager:
  """Minimal synchronous manager.

  The async scheduler + batching described in the design doc will layer on top of
  this base class. For now, it centralizes adapter creation and manifest loading.
  """

  def __init__(self, registry: ModelRegistry) -> None:
    self.registry = registry
    self._adapters: Dict[str, InferenceAdapter] = {}
    self._lock = Lock()

  def infer(self, model_id: str, frame: np.ndarray, **kwargs) -> InferenceResult:
    spec = self.registry.get(model_id)
    if spec is None:
      raise KeyError(f"Unknown model '{model_id}' in inference registry")
    adapter = self._ensure_adapter(spec)
    return adapter.infer(frame, **kwargs)

  def _ensure_adapter(self, spec: ModelSpec) -> InferenceAdapter:
    with self._lock:
      if spec.model_id not in self._adapters:
        self._adapters[spec.model_id] = self._build_adapter(spec)
      return self._adapters[spec.model_id]

  def _build_adapter(self, spec: ModelSpec) -> InferenceAdapter:
    if spec.backend == Backend.RKNN:
      if spec.task in (TaskType.DETECTION, TaskType.SEGMENTATION):
        return RKNNYoloAdapter(spec)
      raise ValueError(f"RKNN backend does not support task {spec.task}")
    if spec.backend == Backend.AXCL:
      return AXModelAdapter(spec)
    raise ValueError(f"Unsupported backend {spec.backend} for model '{spec.model_id}'")
