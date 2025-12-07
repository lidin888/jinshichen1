#!/usr/bin/env python3
"""
Zoomd: Long Range Stereo Camera Daemon
Hardware: CSI1 Split (Lanes 0-1 and 2-3)
Sensors: OX03C10 with 25mm lens
Role: Long range object detection
"""

import os
import time


# Import unified hardware layer
# from openpilot.common.hardware.rk3588.camera.v4l2 import V4L2Camera
# from msgq.visionipc import VisionIpcServer, VisionStreamType


class Zoomd:
  def __init__(self):
    self.running = False
    # Device paths should be configured based on kernel enumeration
    # Likely /dev/video4 and /dev/video5 if 0-3 are taken
    self.left_dev = os.getenv("ZOOM_LEFT_DEV", "/dev/video4")
    self.right_dev = os.getenv("ZOOM_RIGHT_DEV", "/dev/video5")

    print(f"🔭 Zoomd Reserved Design")
    print(f"   Left: {self.left_dev} (CSI1 Lane 0-1)")
    print(f"   Right: {self.right_dev} (CSI1 Lane 2-3)")

  def start(self):
    print("🚧 Zoomd is currently a reserved placeholder.")
    # Implementation will follow stereod pattern
    while True:
      time.sleep(1)


if __name__ == "__main__":
  Zoomd().start()
