"""
Side camera pipelines (left/right blind-spot daemons).

Expose `main_leftd` and `main_rightd` for the process manager.
"""

from .leftd import LeftD  # noqa: F401
from .rightd import RightD  # noqa: F401


def main_leftd() -> None:
  LeftD().run()


def main_rightd() -> None:
  RightD().run()
