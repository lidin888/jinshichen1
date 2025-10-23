"""
Stereo camera pipeline package.

Expose `StereoD` and `main()` so other modules and the process manager can
import `selfdrive.stereod` cleanly.
"""

from .stereod import StereoD, main  # noqa: F401
