#!/usr/bin/env python3
"""Perception replay audit helper.

Loads one or more openpilot logs and verifies that key perception
messages (stereoObjects, rearLeftObjects, rearRightObjects, trackedObjects)
are present, reporting basic statistics. This does not run the full replay,
but it gives quick feedback that recorded logs contain the data required for
further analysis.
"""

import argparse
import pathlib
from collections import Counter

from tools.lib.logreader import LogReader


PERCEPTION_STREAMS = [
    "stereoObjects",
    "rearLeftObjects",
    "rearRightObjects",
    "trackedObjects",
]


def summarize_log(log_path: pathlib.Path) -> Counter:
  cnt = Counter()
  for msg in LogReader(str(log_path)):
    which = msg.which()
    if which in PERCEPTION_STREAMS:
      cnt[which] += 1
  return cnt


def main() -> None:
  parser = argparse.ArgumentParser(description="Audit perception message presence in logs")
  parser.add_argument("logs", nargs="+", help="Path(s) to .log/.rlog/.rlog.bz2 etc")
  args = parser.parse_args()

  overall = Counter()
  for log_arg in args.logs:
    path = pathlib.Path(log_arg)
    if not path.exists():
      print(f"⚠️ Skipping missing log: {path}")
      continue
    cnt = summarize_log(path)
    overall += cnt
    print(f"Log: {path}")
    for stream in PERCEPTION_STREAMS:
      print(f"  {stream}: {cnt.get(stream, 0)}")
    print()

  if overall:
    print("=== Totals ===")
    for stream in PERCEPTION_STREAMS:
      print(f"{stream}: {overall.get(stream, 0)}")

    missing = [s for s in PERCEPTION_STREAMS if overall.get(s, 0) == 0]
    if missing:
      print("⚠️ Missing streams:", ", ".join(missing))
    else:
      print("✅ All perception streams present")
  else:
    print("No perception streams found. Check input paths.")


if __name__ == "__main__":
  main()
