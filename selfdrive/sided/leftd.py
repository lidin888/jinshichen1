"""Compatibility wrapper for legacy imports."""

from selfdrive.leftd.leftd import LeftD  # noqa: F401


def main() -> None:
  LeftD().run()


__all__ = ["main", "LeftD"]
