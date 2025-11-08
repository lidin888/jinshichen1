#!/usr/bin/env python3
"""Shared inference infrastructure entrypoints."""

from __future__ import annotations

from .types import (
  Backend,
  TaskType,
  Detection,
  InferenceResult,
  ModelSpec,
)
from .registry import ModelRegistry
from .scheduler import InferenceManager
from .client import InferenceClient, get_inference_client

__all__ = [
  "Backend",
  "TaskType",
  "Detection",
  "InferenceResult",
  "ModelSpec",
  "ModelRegistry",
  "InferenceManager",
  "InferenceClient",
  "get_inference_client",
]
