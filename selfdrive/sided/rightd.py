"""Compatibility wrapper for legacy imports."""

from selfdrive.rightd.rightd import RightD  # noqa: F401


def main() -> None:
  RightD().run()


__all__ = ["main", "RightD"]
