"""Legacy compatibility shims for left/right blind-spot daemons."""

from __future__ import annotations

from selfdrive.leftd import LeftD, main as main_leftd  # noqa: F401
from selfdrive.rightd import RightD, main as main_rightd  # noqa: F401


__all__ = [
  "LeftD",
  "RightD",
  "main_leftd",
  "main_rightd",
]
