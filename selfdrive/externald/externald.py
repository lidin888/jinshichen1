#!/usr/bin/env python3
import os
import time
import socket
import numpy as np
import cereal.messaging as messaging
from cereal import log
from openpilot.common.params import Params
from openpilot.common.realtime import Ratekeeper, Priority, config_realtime_process
from openpilot.common.swaglog import cloudlog
from openpilot.selfdrive.modeld.constants import ModelConstants
from openpilot.selfdrive.externald.udp_parser import UDPParser

# UDP Configuration
UDP_IP = "0.0.0.0"
UDP_PORT = 5000  # Default port, configurable via params?
TIMEOUT = 0.1    # Socket timeout

class ExternalD:
  def __init__(self):
    self.params = Params()
    self.pm = messaging.PubMaster(['modelV2', 'gridObjects', 'cameraOdometry', 'modelExt'])

    self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    self.sock.bind((UDP_IP, UDP_PORT))
    self.sock.settimeout(TIMEOUT)

    self.parser = UDPParser()
    self.frame_id = 0

    cloudlog.info(f"externald bound to {UDP_IP}:{UDP_PORT}")

  def run(self):
    # Run at 20Hz (similar to modeld)
    rk = Ratekeeper(20, print_delay_threshold=None)

    while True:
      try:
        data, addr = self.sock.recvfrom(65536) # Buffer size

        # Parse data
        parsed_data = self.parser.parse(data)

        if parsed_data:
          self.publish(parsed_data)

      except socket.timeout:
        # Handle timeout (maybe publish empty/invalid if needed, or just wait)
        pass
      except Exception:
        cloudlog.exception("externald: error receiving/parsing UDP")

      rk.monitor_time()

  def publish(self, data):
    # Implement publishing logic here
    # data is a dict containing 'trajectory', 'grid', 'pose' etc.

    # 1. Publish modelV2
    if 'trajectory' in data:
      msg = messaging.new_message('modelV2')
      msg.valid = True
      modelV2 = msg.modelV2
      modelV2.frameId = self.frame_id
      modelV2.timestampEof = int(time.monotonic() * 1e9)

      traj = data['trajectory']
      # Expected format: {'x': [...], 'y': [...], ...} (33 points)

      if 'x' in traj and len(traj['x']) == 33:
        modelV2.position.x = traj['x']
        modelV2.position.y = traj['y']
        modelV2.position.z = traj.get('z', [0.0]*33)
        modelV2.position.t = ModelConstants.T_IDXS

        modelV2.velocity.x = traj.get('vx', [0.0]*33)
        modelV2.velocity.y = traj.get('vy', [0.0]*33)
        modelV2.velocity.z = traj.get('vz', [0.0]*33)
        modelV2.velocity.t = ModelConstants.T_IDXS

        modelV2.orientation.x = traj.get('roll', [0.0]*33)
        modelV2.orientation.y = traj.get('pitch', [0.0]*33)
        modelV2.orientation.z = traj.get('yaw', [0.0]*33)
        modelV2.orientation.t = ModelConstants.T_IDXS

        # Fill acceleration if available
        if 'ax' in traj:
             modelV2.acceleration.x = traj['ax']
             modelV2.acceleration.y = traj['ay']
             modelV2.acceleration.z = traj.get('az', [0.0]*33)
             modelV2.acceleration.t = ModelConstants.T_IDXS

      self.pm.send('modelV2', msg)

    # 2. Publish gridObjects
    if 'grid' in data:
      msg = messaging.new_message('gridObjects')
      grid = msg.gridObjects
      grid_data = data['grid']

      # Use defaults if not provided
      grid.timestamp = int(time.monotonic() * 1e9)
      grid.frameId = self.frame_id
      grid.resolution = grid_data.get('resolution', 1.0)
      grid.width = grid_data.get('width', 50)
      grid.height = grid_data.get('height', 50)
      grid.originX = grid_data.get('origin_x', -25.0)
      grid.originY = grid_data.get('origin_y', 0.0)
      grid.yaw = grid_data.get('yaw', 0.0)

      # Occupancy Layer
      if 'occupancy' in grid_data:
          occ_layer = grid.layers.add()
          occ_layer.name = "occupancy"
          occ_layer.encoding = log.OccupancyGridEncoding.probability
          occ_layer.scale = 1.0 / 255.0
          occ_layer.offset = 0.0

          # Expecting list of values 0.0-1.0 or integers 0-255
          occ_val = np.array(grid_data['occupancy'], dtype=np.float32)
          # Clip and convert to uint8
          occ_layer.data = np.asarray(np.clip(occ_val, 0.0, 1.0) * 255.0, dtype=np.uint8).tobytes()

      # Cost Layer (Optional)
      if 'cost' in grid_data:
          cost_layer = grid.layers.add()
          cost_layer.name = "cost"
          cost_layer.encoding = log.OccupancyGridEncoding.cost
          cost_layer.scale = 1.0
          cost_layer.offset = 0.0
          cost_layer.data = np.asarray(grid_data['cost'], dtype=np.uint16).tobytes()

      self.pm.send('gridObjects', msg)

    self.frame_id += 1

def main():
  config_realtime_process(Priority.CTRL_LOW, 0)
  externald = ExternalD()
  externald.run()

if __name__ == "__main__":
  main()
