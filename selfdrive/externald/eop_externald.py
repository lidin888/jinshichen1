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
from openpilot.selfdrive.externald.eop_udp_parser import EopUdpParser

# UDP Configuration
EOP_UDP_IP = "0.0.0.0"
EOP_UDP_PORT = 5000  # Default port, configurable via params?
EOP_TIMEOUT = 0.1    # Socket timeout

class EopExternalD:
  def __init__(self):
    self.params = Params()
    self.pm = messaging.PubMaster(['modelV2', 'gridObjects', 'cameraOdometry', 'modelExt'])

    self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    self.sock.bind((EOP_UDP_IP, EOP_UDP_PORT))
    self.sock.settimeout(EOP_TIMEOUT)

    self.parser = EopUdpParser()
    self.frame_id = 0

    cloudlog.info(f"EOP externald bound to {EOP_UDP_IP}:{EOP_UDP_PORT}")

    self.last_rcv_time = time.monotonic()

  def run(self):
    # Run at 20Hz (similar to modeld)
    rk = Ratekeeper(20, print_delay_threshold=None)

    while True:
      try:
        data, addr = self.sock.recvfrom(65536) # Buffer size
        self.last_rcv_time = time.monotonic()

        # Parse data
        parsed_data = self.parser.parse(data)

        if parsed_data:
          self.publish(parsed_data)

      except socket.timeout:
        # Handle timeout
        pass
      except Exception:
        cloudlog.exception("EOP externald: error receiving/parsing UDP")

      # Check for data decay / disconnection (0.2s threshold)
      if time.monotonic() - self.last_rcv_time > 0.2:
        self.publish_failsafe()

      rk.monitor_time()

  def publish_failsafe(self):
    # 1. Publish invalid modelV2 to disengage controls
    msg = messaging.new_message('modelV2')
    msg.valid = False
    msg.modelV2.frameId = self.frame_id
    msg.modelV2.timestampEof = int(time.monotonic() * 1e9)
    # Empty trajectory
    msg.modelV2.position.x = [0.0] * 33
    msg.modelV2.position.y = [0.0] * 33
    msg.modelV2.position.z = [0.0] * 33
    self.pm.send('modelV2', msg)

    # 2. Publish high-variance cameraOdometry to degrade localization
    msg = messaging.new_message('cameraOdometry')
    msg.valid = False # or True with high variance, but False is clearer for "lost"
    odom = msg.cameraOdometry
    odom.frameId = self.frame_id
    odom.timestampEof = int(time.monotonic() * 1e9)

    # High uncertainty
    odom.transStd = [10.0, 10.0, 10.0]
    odom.rotStd = [5.0, 5.0, 5.0]

    self.pm.send('cameraOdometry', msg)

    self.frame_id += 1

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

    # 3. Publish cameraOdometry
    # Required for locationd -> paramsd -> controlsd chain
    msg = messaging.new_message('cameraOdometry')
    msg.valid = True
    odom = msg.cameraOdometry
    odom.frameId = self.frame_id
    odom.timestampEof = int(time.monotonic() * 1e9)

    pose = data.get('pose', {})

    # Translation (x, y, z) in device frame
    odom.trans = pose.get('trans', [0.0, 0.0, 0.0])

    # Rotation (roll, pitch, yaw) in device frame (RPY euler angles)
    # Note: openpilot uses rotation vector or euler depending on context,
    # here it expects rotation vector or euler?
    # fill_pose_msg uses rot from pose (3 float).
    odom.rot = pose.get('rot', [0.0, 0.0, 0.0])

    # Wide camera mounting (calibration)
    odom.wideFromDeviceEuler = pose.get('wide_from_device_euler', [0.0, 0.0, 0.0])

    # Road transform
    odom.roadTransformTrans = pose.get('road_transform_trans', [0.0, 0.0, 0.0])

    # Standard deviations (critical for Kalman filters in locationd)
    # Default to low uncertainty (high confidence) if coming from external source
    odom.transStd = pose.get('trans_std', [1e-2, 1e-2, 1e-2])
    odom.rotStd = pose.get('rot_std', [1e-3, 1e-3, 1e-3])
    odom.wideFromDeviceEulerStd = pose.get('wide_from_device_euler_std', [1e-3, 1e-3, 1e-3])
    odom.roadTransformTransStd = pose.get('road_transform_trans_std', [1e-2, 1e-2, 1e-2])

    self.pm.send('cameraOdometry', msg)



    # 4. ModelExt (Enhancements)
    if 'model_ext' in data:
      msg = messaging.new_message('modelExt')
      msg.valid = True

      ext = msg.modelExt
      ext_data = data['model_ext']

      ext.multiCameraFusion = ext_data.get('multi_camera_fusion', False)
      ext.rk3588Optimized = ext_data.get('rk3588_optimized', False)
      ext.inferenceTimeMs = ext_data.get('inference_time_ms', 0.0)
      ext.npuCoreUtilization = ext_data.get('npu_core_utilization', [])
      ext.roadCondition = ext_data.get('road_condition', "")

      self.pm.send('modelExt', msg)

    self.frame_id += 1

def main():
  config_realtime_process(Priority.CTRL_LOW, 0)
  externald = EopExternalD()
  externald.run()

if __name__ == "__main__":
  main()
