"""Navigation and situational awareness processes."""

from .navd import main as navd_main  # noqa: F401
from selfdrive.pathd import main as pathd_main  # noqa: F401

stard_main = pathd_main
