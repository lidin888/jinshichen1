"""Right blind-spot daemon."""

from __future__ import annotations

from .rightd import RightD  # noqa: F401


def main() -> None:
  RightD().run()


__all__ = ["main", "RightD"]
