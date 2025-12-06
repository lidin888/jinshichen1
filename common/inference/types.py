#!/usr/bin/env python3
"""Core data structures shared across the inference manager."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


class Backend(Enum):
  """Available accelerator backends."""
  RKNN = "rknn"
  AXCL = "axcl"
  HAILO = "hailo"
  CPU = "cpu"


class TaskType(Enum):
  """High-level model tasks supported by the manager."""
  DETECTION = "detection"
  SEGMENTATION = "segmentation"
  DEPTH = "depth"
  CUSTOM = "custom"


@dataclass
class Detection:
  """Unified detection record returned to daemons."""
  class_id: int
  class_name: str
  confidence: float
  bbox: Tuple[int, int, int, int]
  mask: Optional[Any] = None
  depth: Optional[float] = None


@dataclass
class InferenceResult:
  """Results emitted by the inference manager."""
  model_id: str
  backend_used: Backend
  detections: List[Detection] = field(default_factory=list)
  processing_time_ms: float = 0.0
  raw_output: Any | None = None
  metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class ModelSpec:
  """Static configuration for a model registered with the manager."""
  model_id: str
  task: TaskType
  backend: Backend
  model_path: Path
  input_size: Tuple[int, int]
  priority: int = 5
  cores: str = "all"
  batch_size: int = 1
  metadata: Dict[str, Any] = field(default_factory=dict)
  fallback_path: Optional[Path] = None
