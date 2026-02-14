#!/usr/bin/env python3

import time
import socket
import json
import struct
import numpy as np
import cereal.messaging as messaging
from cereal import log
from openpilot.common.params import Params
from openpilot.common.realtime import Ratekeeper, Priority, config_realtime_process
from openpilot.common.swaglog import cloudlog
from openpilot.selfdrive.modeld.constants import ModelConstants
from openpilot.selfdrive.externald.eop_udp_parser import EopUdpParser

# UDP Configuration
# EOP (EnhancedOpenPilot) acts as the central hub.
# Receives computed data from SurroundLocalizer on 8200.
# Sends GNSS/Configuration to SurroundLocalizer on 8201.
EOP_UDP_IP = "0.0.0.0"
EOP_RECV_PORT = 8200
EOP_SEND_PORT = 8201
SL_IP = "192.168.199.10"  # Target SurroundLocalizer IP
EOP_TIMEOUT = 0.1


class MessageType:
  SIDE_LEFT = 0x01
  SIDE_RIGHT = 0x02
  CAR_POSITION = 0x03
  DRIVEABLE_AREA = 0x04
  AVM_STATE = 0x05
  GRID_DATA = 0x06
  TRAJECTORY_DATA = 0x07
  GNSS_DATA = 0x10
  HEARTBEAT = 0xFF


class EopExternalD:
  def __init__(self):
    self.params = Params()
    # Subscribe to GNSS for forwarding
    self.sm = messaging.SubMaster(['gpsLocationExternal'])
    self.pm = messaging.PubMaster(['modelV2', 'gridObjects', 'cameraOdometry', 'modelExt', 'driverMonitoringState', 'carState'])

    # Socket for Receiving from SL
    self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    self.sock.bind((EOP_UDP_IP, EOP_RECV_PORT))
    self.sock.settimeout(EOP_TIMEOUT)
    self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)

    self.parser = EopUdpParser()
    self.frame_id = 0
    self.sequence_number = 0

    cloudlog.info(f"EOP externald bound to {EOP_UDP_IP}:{EOP_RECV_PORT}, sending to {SL_IP}:{EOP_SEND_PORT}")

    self.last_rcv_time = time.monotonic()

  def _pack_message(self, msg_type: int, data: dict) -> bytes:
    """Pack message for UDP transmission."""
    magic = b"SL"
    timestamp = int(time.time() * 1000)
    payload = json.dumps(data).encode("utf-8")
    header = struct.pack(">2sBIQI", magic, msg_type, self.sequence_number, timestamp, len(payload))
    self.sequence_number = (self.sequence_number + 1) % 0xFFFFFFFF
    return header + payload

  def run(self):
    # Run at 20Hz (similar to modeld)
    rk = Ratekeeper(20, print_delay_threshold=None)

    while True:
      # 1. Receive Data from SL
      try:
        data, addr = self.sock.recvfrom(65536)
        self.last_rcv_time = time.monotonic()

        # Parse data
        # Note: EopUdpParser needs update to handle binary header if SL sends it.
        # For now assuming SL sends standard payload or we adapt.
        # SL's externald sends headers. EopUdpParser currently expects raw JSON.
        # We should update parser or strip header here.
        # SL header is 19 bytes.

        parsed_data = None
        if len(data) > 19:
          magic, msg_type, seq, timestamp, length = struct.unpack(">2sBIQI", data[:19])
          if magic == b"SL":
            payload = data[19 : 19 + length]
            try:
              parsed_data = json.loads(payload)
              # Inject message type into data for handling
              if isinstance(parsed_data, dict):
                parsed_data['_msg_type'] = msg_type
            except Exception:
              pass

        if parsed_data:
          self.publish(parsed_data)

      except TimeoutError:
        pass
      except Exception:
        cloudlog.exception("EOP externald: error receiving/parsing UDP")

      # 2. Send GNSS Data to SL
      self.sm.update(0)
      if self.sm.updated['gpsLocationExternal']:
        gps = self.sm['gpsLocationExternal']
        gnss_payload = {
          "latitude": gps.latitude,
          "longitude": gps.longitude,
          "altitude": gps.altitude,
          "speed": gps.speed,
          "bearing": gps.bearingDeg,
          "accuracy": gps.accuracy,
          "timestamp": gps.timestamp * 1e-9,
        }
        msg = self._pack_message(MessageType.GNSS_DATA, gnss_payload)
        try:
          self.sock.sendto(msg, (SL_IP, EOP_SEND_PORT))
        except Exception as e:
          cloudlog.warning(f"Failed to send GNSS to SL: {e}")

      # Check for data decay / disconnection (0.5s threshold)
      if time.monotonic() - self.last_rcv_time > 0.5:
        self.publish_failsafe()

      rk.monitor_time()

  def publish_failsafe(self):
    # 1. Publish invalid modelV2
    msg = messaging.new_message('modelV2')
    msg.valid = False
    msg.modelV2.frameId = self.frame_id
    msg.modelV2.timestampEof = int(time.monotonic() * 1e9)
    msg.modelV2.position.x = [0.0] * 33
    msg.modelV2.position.y = [0.0] * 33
    msg.modelV2.position.z = [0.0] * 33
    self.pm.send('modelV2', msg)

    # 2. Publish high-variance cameraOdometry
    msg = messaging.new_message('cameraOdometry')
    msg.valid = False
    odom = msg.cameraOdometry
    odom.frameId = self.frame_id
    odom.timestampEof = int(time.monotonic() * 1e9)
    odom.transStd = [10.0, 10.0, 10.0]
    odom.rotStd = [5.0, 5.0, 5.0]
    self.pm.send('cameraOdometry', msg)

    self.frame_id += 1

  def publish(self, data):
    msg_type = data.get('_msg_type')

    # 1. Side Object Detection
    if msg_type in [MessageType.SIDE_LEFT, MessageType.SIDE_RIGHT]:
      # Log or use for driver monitoring / blindspot
      pass

    # 2. Trajectory -> modelV2
    if msg_type == MessageType.TRAJECTORY_DATA:
      # Check if data itself is the payload (if parser unwraps it)
      # Or if it's in a subkey.
      # Assuming data is the payload dict.
      self._publish_trajectory(data)

    # 3. Grid -> gridObjects
    if msg_type == MessageType.GRID_DATA:
      self._publish_grid(data)

    # 4. Pose -> cameraOdometry
    # Usually passed with Trajectory or separately.
    # If SL sends separate CAR_POSITION we might use it, but EOP expects it via cameraOdometry usually.
    # In `publish_failsafe` we publish cameraOdometry.
    # We need to publish cameraOdometry if valid data exists.
    # Let's assume Trajectory message might contain pose or we have a separate update.
    # Existing code had 'pose' key.

    if 'pose' in data:
      self._publish_pose(data['pose'])

    # 5. AVM State
    if msg_type == MessageType.AVM_STATE:
      pass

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

  def _publish_trajectory(self, data):
    if 'trajectory' in data:
      traj = data['trajectory']
    else:
      traj = data  # Maybe data IS the trajectory dict if msg_type is TRAJECTORY_DATA

    # Validate
    if 'x' not in traj:
      return

    msg = messaging.new_message('modelV2')
    msg.valid = True
    modelV2 = msg.modelV2
    modelV2.frameId = self.frame_id
    modelV2.timestampEof = int(time.monotonic() * 1e9)

    # Expected format: {'x': [...], 'y': [...], ...} (33 points)
    if len(traj['x']) == 33:
      modelV2.position.x = traj['x']
      modelV2.position.y = traj['y']
      modelV2.position.z = traj.get('z', [0.0] * 33)
      modelV2.position.t = ModelConstants.T_IDXS

      modelV2.velocity.x = traj.get('vx', [0.0] * 33)
      modelV2.velocity.y = traj.get('vy', [0.0] * 33)
      modelV2.velocity.z = traj.get('vz', [0.0] * 33)
      modelV2.velocity.t = ModelConstants.T_IDXS

      modelV2.orientation.x = traj.get('roll', [0.0] * 33)
      modelV2.orientation.y = traj.get('pitch', [0.0] * 33)
      modelV2.orientation.z = traj.get('yaw', [0.0] * 33)
      modelV2.orientation.t = ModelConstants.T_IDXS

      # Fill acceleration if available
      if 'ax' in traj:
        modelV2.acceleration.x = traj['ax']
        modelV2.acceleration.y = traj['ay']
        modelV2.acceleration.z = traj.get('az', [0.0] * 33)
        modelV2.acceleration.t = ModelConstants.T_IDXS

    self.pm.send('modelV2', msg)

  def _publish_grid(self, data):
    if 'grid' in data:
      grid_data = data['grid']
    else:
      grid_data = data

    msg = messaging.new_message('gridObjects')
    grid = msg.gridObjects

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

  def _publish_pose(self, pose):
    msg = messaging.new_message('cameraOdometry')
    msg.valid = True
    odom = msg.cameraOdometry
    odom.frameId = self.frame_id
    odom.timestampEof = int(time.monotonic() * 1e9)

    # Translation (x, y, z) in device frame
    odom.trans = pose.get('trans', [0.0, 0.0, 0.0])

    # Rotation (roll, pitch, yaw) in device frame
    odom.rot = pose.get('rot', [0.0, 0.0, 0.0])

    # Wide camera mounting (calibration)
    odom.wideFromDeviceEuler = pose.get('wide_from_device_euler', [0.0, 0.0, 0.0])

    # Road transform
    odom.roadTransformTrans = pose.get('road_transform_trans', [0.0, 0.0, 0.0])

    # Standard deviations
    odom.transStd = pose.get('trans_std', [1e-2, 1e-2, 1e-2])
    odom.rotStd = pose.get('rot_std', [1e-3, 1e-3, 1e-3])
    odom.wideFromDeviceEulerStd = pose.get('wide_from_device_euler_std', [1e-3, 1e-3, 1e-3])
    odom.roadTransformTransStd = pose.get('road_transform_trans_std', [1e-2, 1e-2, 1e-2])

    self.pm.send('cameraOdometry', msg)


def main():
  config_realtime_process(Priority.CTRL_LOW, 0)
  externald = EopExternalD()
  externald.run()


if __name__ == "__main__":
  main()
