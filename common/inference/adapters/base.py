#!/usr/bin/env python3
"""Base adapter class for accelerator backends."""

from __future__ import annotations

from typing import Any

import numpy as np

from ..types import InferenceResult, ModelSpec


class InferenceAdapter:
  """Interface implemented by backend-specific adapters."""

  def __init__(self, spec: ModelSpec) -> None:
    self.spec = spec

  def infer(self, frame: np.ndarray, **kwargs: Any) -> InferenceResult:  # pragma: no cover - interface
    raise NotImplementedError
