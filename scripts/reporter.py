#!/usr/bin/env python3
import os
import pickle
from pathlib import Path

BASEDIR = Path(__file__).resolve().parent.parent
MASTER_PATH = Path(os.getenv("MASTER_PATH", str(BASEDIR)))
MODEL_SUBDIR = Path("selfdrive/modeld/models")


def get_checkpoint(repo_root: Path, metadata_file: str) -> str:
  meta_path = repo_root / MODEL_SUBDIR / metadata_file
  if not meta_path.exists():
    return "missing"

  with open(meta_path, 'rb') as f:
    data = pickle.load(f)

  checkpoint = data.get('model_checkpoint', 'unknown')
  return str(checkpoint).split('/')[0]

if __name__ == "__main__":
  print("| | master | PR branch |")
  print("|-| -----  | --------- |")

  metadata_files = sorted(p.name for p in (BASEDIR / MODEL_SUBDIR).glob("*_metadata.pkl"))

  for metadata_name in metadata_files:
    master = get_checkpoint(MASTER_PATH, metadata_name)
    pr = get_checkpoint(BASEDIR, metadata_name)
    print(
      "|", metadata_name, "|",
      f"[{master}](https://reporter.comma.life/experiment/{master})", "|",
      f"[{pr}](https://reporter.comma.life/experiment/{pr})", "|"
    )
