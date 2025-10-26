"""Left blind-spot daemon."""

from __future__ import annotations

from .leftd import LeftD  # noqa: F401


def main() -> None:
  LeftD().run()


__all__ = ["main", "LeftD"]
