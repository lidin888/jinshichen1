"""Unified side camera daemon for adjacent lane and intersection monitoring.

Monitors BOTH left and right side cameras in a single process.
Run as: python -m openpilot.selfdrive.sided
"""

from openpilot.selfdrive.sided.sided import SideD, main

__all__ = ["SideD", "main"]
