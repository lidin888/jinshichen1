"""
Platform-aware model path resolver.

Provides default model filenames/paths for each platform while allowing
per-env overrides. Keep platform-specific filenames in platform configs.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

from common.platform.registry import get_platform


def resolve_model_path(env_var: str, default_filename: str) -> Path:
  """Resolve a model path using env override or default filename under /data/models."""
  return Path(os.getenv(env_var, f"/data/models/{default_filename}"))


def get_whisper_path() -> Path:
  p = get_platform()
  default = getattr(p.accel, "whisper_model", "whisper_tiny_ax650n.axmodel")
  return resolve_model_path("WHISPER_MODEL", default)


def get_wake_word_path() -> Path:
  p = get_platform()
  default = getattr(p.accel, "wake_model", "hello_pilot.ppn")
  return resolve_model_path("WAKE_WORD_MODEL", default)


def get_adjacent_yolo_path() -> Path:
  p = get_platform()
  default = getattr(p.accel, "adjacent_yolo", "yolov8s_adjacent.axmodel")
  return resolve_model_path("SIDE_YOLO_MODEL", default)


def get_adjacent_depth_path() -> Path:
  p = get_platform()
  default = getattr(p.accel, "adjacent_depth", "depth_anything_ax650n.axmodel")
  return resolve_model_path("SIDE_DEPTH_MODEL", default)


def get_road_seg_rknn_path() -> Path:
  p = get_platform()
  default = getattr(p.accel, "road_seg_rknn", "pp_liteseg_rk3588.rknn")
  return resolve_model_path("ROAD_SEG_RKNN_MODEL", default)


def get_road_seg_axcl_path() -> Path:
  p = get_platform()
  default = getattr(p.accel, "road_seg_axcl", "pp_liteseg_ax650n.axmodel")
  return resolve_model_path("ROAD_SEG_AXCL_MODEL", default)
