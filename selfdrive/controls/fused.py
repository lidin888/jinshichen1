#!/usr/bin/env python3
"""Multi-camera object fusion - minimal implementation reusing radard."""
import math
from collections import defaultdict, deque

import cereal.messaging as messaging
from cereal import log, car
from openpilot.common.params import Params
from openpilot.common.realtime import DT_MDL, Priority, config_realtime_process
from openpilot.selfdrive.controls.radard import Track, KalmanParams, laplacian_pdf

ASSOCIATION_THRESHOLD = 0.01  # Laplacian PDF threshold

class FusedD:
  def __init__(self):
    self.tracks = {}
    self.next_id = 0
    self.kp = KalmanParams(DT_MDL)
    self.v_ego = 0.0
    self.v_ego_hist = deque([0.0], maxlen=2)
    self.last_v_ego_frame = -1
    self.track_sources = defaultdict(set)

  def find_match(self, camera_obj, v_ego):
    """Find best matching track using Laplacian PDF (same as radard)."""
    if not self.tracks:
      return None, 0.0

    def calculate_match_probability(track):
      """Calculate how well this track matches the camera detection."""
      prob_distance = laplacian_pdf(track.dRel, camera_obj.dRel, max(abs(camera_obj.dRel) * 0.1, 1.0))
      prob_lateral = laplacian_pdf(track.yRel, camera_obj.yRel, 0.5)
      prob_velocity = laplacian_pdf(track.vRel + v_ego, camera_obj.vRel + v_ego, 2.0)
      return prob_distance * prob_lateral * prob_velocity

    best_track = max(self.tracks.values(), key=calculate_match_probability)
    match_probability = calculate_match_probability(best_track)

    if match_probability > ASSOCIATION_THRESHOLD:
      return best_track, match_probability
    else:
      return None, 0.0

  def update(self, sm):
    # Update ego vehicle velocity
    if sm.recv_frame['carState'] != self.last_v_ego_frame:
      self.v_ego = sm['carState'].vEgo
      self.v_ego_hist.append(self.v_ego)
      self.last_v_ego_frame = sm.recv_frame['carState']

    # Collect detections from all camera sources
    camera_detections = []
    for camera_source in ['stereo', 'left', 'right', 'front']:
      camera_msg = sm.get(f'{camera_source}CameraObjects')
      if camera_msg and hasattr(camera_msg, 'objects') and camera_msg.objects:
        # Tag each detection with its camera source
        for camera_obj in camera_msg.objects:
          camera_detections.append((camera_source, camera_obj))

    # Associate detections with existing tracks and update
    matched_track_ids = set()

    for camera_source, camera_obj in camera_detections:
      # Find best matching existing track
      matched_track, _ = self.find_match(camera_obj, self.v_ego)
      lead_velocity = camera_obj.vRel + self.v_ego_hist[0]

      if matched_track:
        # Update existing track with new measurement
        matched_track.update(camera_obj.dRel, camera_obj.yRel, camera_obj.vRel, lead_velocity, True)
        matched_track_ids.add(matched_track.identifier)
        self.track_sources[matched_track.identifier].add(camera_source)
      else:
        # Create new track for unmatched detection
        new_track_id = self.next_id
        self.next_id += 1
        new_track = Track(new_track_id, lead_velocity, self.kp)
        new_track.update(camera_obj.dRel, camera_obj.yRel, camera_obj.vRel, lead_velocity, True)
        self.tracks[new_track_id] = new_track
        matched_track_ids.add(new_track_id)
        self.track_sources[new_track_id].add(camera_source)

    # Remove tracks that were not matched (lost detections)
    for track_id in list(self.tracks.keys()):
      if track_id not in matched_track_ids:
        del self.tracks[track_id]
        del self.track_sources[track_id]

  def publish(self, pm, sm):
    msg = messaging.new_message('fusedObjects')
    msg.valid = sm.all_checks()

    fused_objects = []
    for track in self.tracks.values():
      # Create fused object from track
      fused_obj = log.FusedObjects.FusedObject.new_message()
      fused_obj.trackId = track.identifier
      fused_obj.dRel = track.dRel          # Distance (meters)
      fused_obj.yRel = track.yRel          # Lateral position (meters)
      fused_obj.vRel = track.vRel          # Relative velocity (m/s)
      fused_obj.aRel = track.aLeadK        # Relative acceleration (m/s²)

      # Set probability based on track maturity
      fused_obj.prob = 0.9 if track.cnt > 5 else 0.5

      # Set object characteristics
      fused_obj.measured = track.measured
      fused_obj.stationary = abs(track.vRel) < 1.0     # Nearly stopped
      fused_obj.oncoming = track.vRel < -5.0           # Coming towards us fast
      fused_obj.cameraSources = list(self.track_sources[track.identifier])

      fused_objects.append(fused_obj)

    msg.fusedObjects.objects = fused_objects
    pm.send('fusedObjects', msg)

def main():
  config_realtime_process(5, Priority.CTRL_LOW)
  Params().get("CarParams", block=True)

  sm = messaging.SubMaster([
    'modelV2', 'carState', 'stereoCameraObjects',
    'leftCameraObjects', 'rightCameraObjects', 'frontCameraObjects'
  ], poll='modelV2')
  pm = messaging.PubMaster(['fusedObjects'])

  fd = FusedD()
  while True:
    sm.update()
    fd.update(sm)
    fd.publish(pm, sm)

if __name__ == "__main__":
  main()
