#!/usr/bin/env python3
"""Right camera object detection daemon - publishes rightCameraObjects."""
import cereal.messaging as messaging
from cereal import log

class RightD:
  def __init__(self):
    self.pm = messaging.PubMaster(['rightCameraObjects'])
    self.sm = messaging.SubMaster(['carState'])  # TODO: Replace with actual right camera input

  def update(self):
    self.sm.update(0)

    # TODO: Get objects from right camera hardware/driver
    # TODO: Implement actual object detection from right camera
    msg = messaging.new_message('rightCameraObjects')

    # Determine view direction based on turn signal
    view_direction = log.RightCameraObjects.ViewDirection.rearward  # Default
    if self.sm.updated['carState']:
      left_blinker = self.sm['carState'].leftBlinker
      right_blinker = self.sm['carState'].rightBlinker
      hazard_mode = left_blinker and right_blinker

      # Only switch to forward if right blinker active and NOT hazard mode
      if right_blinker and not hazard_mode:
        view_direction = log.RightCameraObjects.ViewDirection.forward
      # Hazard mode or no signal: keep rearward (blind spot monitoring)

    msg.rightCameraObjects.viewDirection = view_direction
    msg.rightCameraObjects.objects = []  # TODO: Add detected objects

    self.pm.send('rightCameraObjects', msg)

  def run(self):
    while True:
      self.update()

def main():
  RightD().run()

if __name__ == "__main__":
  main()
