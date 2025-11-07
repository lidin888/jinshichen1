#!/usr/bin/env python3
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from openpilot.system.hardware.hw import Paths


@dataclass(slots=True)
class ExternalStorageStatus:
  path: Path | None
  present: bool
  free_percent: float
  total_bytes: int
  free_bytes: int


def _candidate_paths(user_override: str | None = None) -> Iterable[Path]:
  """
  Generate likely mount points for removable storage that should be used by loopd/crashd.
  Order of precedence:
    1. Explicit override (`user_override` or env record root)
    2. Paths.external_record_root() (defaults to /media/<user>/eop_recorder)
    3. Common mount roots under /media and /run/media
  """
  checked: set[Path] = set()

  if user_override:
    override = Path(user_override)
    if override not in checked:
      checked.add(override)
      yield override

  env_override = os.environ.get("EOP_RECORD_ROOT") or os.environ.get("RECORD_ROOT")
  if env_override:
    env_path = Path(env_override)
    if env_path not in checked:
      checked.add(env_path)
      yield env_path

  default_root = Path(Paths.external_record_root())
  if default_root not in checked:
    checked.add(default_root)
    yield default_root

  username = Path.home().name or "comma"
  fallbacks = [
    Path("/media") / username,
    Path("/run/media") / username,
    Path("/media"),
    Path("/run/media"),
    Path("/sdcard"),
  ]
  for base in fallbacks:
    if base in checked:
      continue
    checked.add(base)
    yield base


def _stat_path(path: Path) -> ExternalStorageStatus:
  try:
    path.mkdir(parents=True, exist_ok=True)
  except PermissionError:
    pass

  try:
    stats = os.statvfs(path)
  except OSError:
    return ExternalStorageStatus(
      path=None,
      present=False,
      free_percent=0.0,
      total_bytes=0,
      free_bytes=0,
    )

  total_bytes = stats.f_frsize * stats.f_blocks
  free_bytes = stats.f_frsize * stats.f_bavail
  free_percent = 0.0
  if total_bytes > 0:
    free_percent = (free_bytes / total_bytes) * 100.0

  return ExternalStorageStatus(
    path=path,
    present=True,
    free_percent=free_percent,
    total_bytes=total_bytes,
    free_bytes=free_bytes,
  )


def get_external_storage_status(preferred_path: str | None = None) -> ExternalStorageStatus:
  """
  Inspect common mount points and return the first writable location.
  """
  for candidate in _candidate_paths(preferred_path):
    status = _stat_path(candidate)
    if status.present:
      return status

  return ExternalStorageStatus(
    path=None,
    present=False,
    free_percent=0.0,
    total_bytes=0,
    free_bytes=0,
  )


def ensure_record_root(preferred_path: str | None = None) -> Path | None:
  """
  Convenience helper that returns a Path object for the active record root,
  creating the directory if possible.
  """
  status = get_external_storage_status(preferred_path)
  if not status.present or status.path is None:
    return None

  record_root = status.path
  record_root.mkdir(parents=True, exist_ok=True)
  return record_root
