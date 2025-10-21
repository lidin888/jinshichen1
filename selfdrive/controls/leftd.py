#!/usr/bin/env python3
"""Left camera object detection daemon - publishes leftCameraObjects."""
import cereal.messaging as messaging
from cereal import log

class LeftD:
  def __init__(self):
    self.pm = messaging.PubMaster(['leftCameraObjects'])
    self.sm = messaging.SubMaster(['carState'])  # TODO: Replace with actual left camera input

  def update(self):
    self.sm.update(0)

    # TODO: Get objects from left camera hardware/driver
    # TODO: Implement actual object detection from left camera
    msg = messaging.new_message('leftCameraObjects')

    # Determine view direction based on turn signal
    view_direction = log.LeftCameraObjects.ViewDirection.rearward  # Default
    if self.sm.updated['carState']:
      left_blinker = self.sm['carState'].leftBlinker
      right_blinker = self.sm['carState'].rightBlinker
      hazard_mode = left_blinker and right_blinker

      # Only switch to forward if left blinker active and NOT hazard mode
      if left_blinker and not hazard_mode:
        view_direction = log.LeftCameraObjects.ViewDirection.forward
      # Hazard mode or no signal: keep rearward (blind spot monitoring)

    msg.leftCameraObjects.viewDirection = view_direction
    msg.leftCameraObjects.objects = []  # TODO: Add detected objects

    self.pm.send('leftCameraObjects', msg)

  def run(self):
    while True:
      self.update()

def main():
  LeftD().run()

if __name__ == "__main__":
  main()
