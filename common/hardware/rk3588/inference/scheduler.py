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
from openpilot.common.hardware.allocation import HardwareAllocator

logger = logging.getLogger(__name__)


class InferenceManager:
  """Minimal synchronous manager.

  The async scheduler + batching described in the design doc will layer on top of
  this base class. For now, it centralizes adapter creation and manifest loading.

  Platform-specific inference allocation is applied before adapter creation,
  allowing the same registry to work across different hardware platforms.
  """

  def __init__(self, registry: ModelRegistry) -> None:
    self.registry = registry
    self._adapters: Dict[str, InferenceAdapter] = {}
    self._lock = Lock()

    # Use unified hardware allocator
    self.allocator = HardwareAllocator
    logger.info(f"InferenceManager initialized with unified HardwareAllocator")

  def infer(self, model_id: str, frame: np.ndarray, **kwargs) -> InferenceResult:
    spec = self.registry.get(model_id)
    if spec is None:
      raise KeyError(f"Unknown model '{model_id}' in inference registry")
    adapter = self._ensure_adapter(spec)
    return adapter.infer(frame, **kwargs)

  def _ensure_adapter(self, spec: ModelSpec) -> InferenceAdapter:
    with self._lock:
      if spec.model_id not in self._adapters:
        # Apply platform-specific allocation before building adapter
        strategy = self.allocator.get(spec.model_id)
        if strategy:
          spec.backend = strategy.backend
          spec.cores = strategy.cores or spec.cores
          spec.priority = strategy.priority
          spec.metadata['device'] = strategy.device
        self._adapters[spec.model_id] = self._build_adapter(spec)
      return self._adapters[spec.model_id]

  def _build_adapter(self, spec: ModelSpec) -> InferenceAdapter:
    if spec.backend == Backend.RKNN:
      if spec.task in (TaskType.DETECTION, TaskType.SEGMENTATION):
        return RKNNYoloAdapter(spec)
      raise ValueError(f"RKNN backend does not support task {spec.task}")
    if spec.backend == Backend.AXCL:
      return AXModelAdapter(spec)
    if spec.backend == Backend.HAILO:
      from openpilot.common.hardware.pcie.hailo import HailoAdapter

      adapter = HailoAdapter()
      adapter.load(spec)
      return adapter
    if spec.backend == Backend.CPU:
      raise NotImplementedError("CPU backend not yet implemented")
    raise ValueError(f"Unsupported backend {spec.backend} for model '{spec.model_id}'")
