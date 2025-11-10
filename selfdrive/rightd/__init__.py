"""Right blind-spot daemon."""

from __future__ import annotations

from .rightd import RightDFinal as RightD  # noqa: F401


def main() -> None:
  RightD().run()


__all__ = ["main", "RightD"]
