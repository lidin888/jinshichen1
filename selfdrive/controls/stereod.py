#!/usr/bin/env python3
"""Stereo camera object detection daemon - publishes stereoCameraObjects."""
import cereal.messaging as messaging
from cereal import log

class StereoD:
  def __init__(self):
    self.pm = messaging.PubMaster(['stereoCameraObjects'])
    self.sm = messaging.SubMaster(['modelV2'])  # TODO: Replace with actual stereo camera input

  def update(self):
    self.sm.update(0)

    # TODO: Get objects from stereo camera hardware/driver
    # For now, parse from modelV2 leadsV3 as placeholder
    msg = messaging.new_message('stereoCameraObjects')
    detected_objects = []

    if self.sm.updated['modelV2']:
      model_v2 = self.sm['modelV2']

      # Parse lead vehicles as detected objects
      for track_id, lead_vehicle in enumerate(model_v2.leadsV3):
        if lead_vehicle.prob < 0.5:
          continue  # Skip low-confidence detections

        # Create camera object from lead detection
        camera_obj = log.CameraObject.new_message()
        camera_obj.trackId = track_id
        camera_obj.dRel = lead_vehicle.x[0] if len(lead_vehicle.x) > 0 else 0.0
        camera_obj.yRel = -lead_vehicle.y[0] if len(lead_vehicle.y) > 0 else 0.0  # Flip y coordinate
        camera_obj.vRel = lead_vehicle.v[0] if len(lead_vehicle.v) > 0 else 0.0
        camera_obj.prob = lead_vehicle.prob
        detected_objects.append(camera_obj)

    msg.stereoCameraObjects.objects = detected_objects
    self.pm.send('stereoCameraObjects', msg)

  def run(self):
    while True:
      self.update()

def main():
  StereoD().run()

if __name__ == "__main__":
  main()
