#!/usr/bin/env python3
"""Model registry loader for the inference manager."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Dict, Iterable, Optional

import yaml

from .types import Backend, ModelSpec, TaskType


REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_REGISTRY_PATH = REPO_ROOT / "selfdrive" / "modeld" / "models" / "inference_registry.yaml"


def _parse_backend(value: str) -> Backend:
  try:
    return Backend(value.lower())
  except ValueError:
    raise ValueError(f"Unsupported backend '{value}'") from None


def _parse_task(value: str) -> TaskType:
  try:
    return TaskType(value.lower())
  except ValueError:
    raise ValueError(f"Unsupported task '{value}'") from None


class ModelRegistry:
  """Loads model specifications from a manifest file."""

  def __init__(self, manifest_path: Optional[str | Path] = None) -> None:
    fallback = os.getenv("EP_INFERENCE_REGISTRY")
    self.manifest_path = Path(manifest_path or fallback or DEFAULT_REGISTRY_PATH)
    self._specs: Dict[str, ModelSpec] = {}
    if self.manifest_path.exists():
      self.reload()
    else:
      raise FileNotFoundError(f"Inference registry not found: {self.manifest_path}")

  def reload(self) -> None:
    """Reload registry data from disk."""
    with self.manifest_path.open("r", encoding="utf-8") as fp:
      if self.manifest_path.suffix.lower() in (".json", ".jsn"):
        payload = json.load(fp)
      else:
        payload = yaml.safe_load(fp)
    payload = payload or {}
    models = payload.get("models", [])
    self._specs.clear()
    for entry in models:
      spec = self._parse_entry(entry)
      self._specs[spec.model_id] = spec

  def get(self, model_id: str) -> Optional[ModelSpec]:
    return self._specs.get(model_id)

  def list_specs(self) -> Iterable[ModelSpec]:
    return self._specs.values()

  def _parse_entry(self, entry: dict) -> ModelSpec:
    if "id" not in entry:
      raise ValueError("Model entry missing 'id'")
    model_id = entry["id"]
    task = _parse_task(entry.get("task", "detection"))
    backend = _parse_backend(entry.get("backend", "rknn"))
    raw_path = entry.get("path")
    if not raw_path:
      raise ValueError(f"Model '{model_id}' missing 'path'")
    model_path = (REPO_ROOT / raw_path).resolve()

    # Handle fallback path if primary doesn't exist
    fallback_path = None
    if not model_path.exists():
      raw_fallback = entry.get("fallback_path")
      if raw_fallback:
        fallback_path = (REPO_ROOT / raw_fallback).resolve()
        if fallback_path.exists():
          # Use fallback as primary if main is missing
          model_path = fallback_path
          fallback_path = None
        else:
          raise FileNotFoundError(f"Model path and fallback missing for '{model_id}': {model_path}, {fallback_path}")
      else:
        raise FileNotFoundError(f"Model path missing for '{model_id}': {model_path}")
    else:
      # Primary exists, parse fallback if provided
      raw_fallback = entry.get("fallback_path")
      if raw_fallback:
        fallback_path = (REPO_ROOT / raw_fallback).resolve()
        if not fallback_path.exists():
          fallback_path = None  # Ignore missing fallback if primary exists

    input_size = entry.get("input_size", [640, 640])
    if len(input_size) != 2:
      raise ValueError(f"Model '{model_id}' has invalid input_size {input_size}")
    priority = int(entry.get("priority", 5))
    cores = str(entry.get("cores", "all"))
    batch_size = int(entry.get("batch_size", 1))
    metadata = entry.get("metadata", {}) or {}
    return ModelSpec(
      model_id=model_id,
      task=task,
      backend=backend,
      model_path=model_path,
      input_size=(int(input_size[0]), int(input_size[1])),
      priority=priority,
      cores=cores,
      batch_size=batch_size,
      metadata=metadata,
      fallback_path=fallback_path,
    )
