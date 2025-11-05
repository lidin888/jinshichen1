#!/usr/bin/env python3
"""Run perception processes (stereod, leftd/rightd, trackd) with process_replay.

This helper wraps the standard replay harness so contributors don't have to
remember which processes to specify manually. It expects a full openpilot
checkout with all native/Python dependencies (casadi, capnp python plugin, etc.).
"""
from __future__ import annotations

import argparse
import importlib
import sys

PROCESS_NAMES = ["stereod", "leftd", "rightd", "trackd"]


def _import_process_replay():
  try:
    return importlib.import_module("selfdrive.test.process_replay.process_replay")
  except ModuleNotFoundError as exc:
    print(
      "process_replay is unavailable: install the full openpilot build dependencies (capnp python plugin, "
      "casadi, etc.) before running this tool. original error: %s" % exc,
      file=sys.stderr,
    )
    return None


def run(route: str, segment: int | None) -> int:
  pr = _import_process_replay()
  if pr is None:
    return 1

  configs = []
  for name in PROCESS_NAMES:
    try:
      configs.append(pr.get_process_config(name))
    except Exception as exc:  # pragma: no cover
      print(f"Failed to load process config for {name}: {exc}", file=sys.stderr)
      return 1

  try:
    return pr.run_process_replay(route=route, segment=segment, process_configs=configs)
  except Exception as exc:
    print(f"process_replay failed: {exc}", file=sys.stderr)
    return 1


def main() -> None:
  parser = argparse.ArgumentParser(description="Run perception process replay")
  parser.add_argument("route", help="Route (dongle/date/time)")
  parser.add_argument("--segment", type=int, help="Segment index")
  args = parser.parse_args()

  sys.exit(run(args.route, args.segment))


if __name__ == "__main__":
  main()
