from __future__ import annotations

import os
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT_DIR = SCRIPT_DIR.parent
EXAMPLES_DIR = ROOT_DIR / "examples"
DATASET_DIR = ROOT_DIR / "dataset"


def resolve_path(env_var: str, default: Path) -> Path:
    return Path(os.getenv(env_var, default))
