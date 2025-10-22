#!/usr/bin/env python3
"""Stereo camera daemon for RK3588."""

from __future__ import annotations

import time
from typing import Dict

import cereal.messaging as messaging
from msgq.visionipc import VisionIpcServer, VisionStreamType
from openpilot.common.realtime import Ratekeeper
from openpilot.system.hardware import HARDWARE
from selfdrive.camerad.camera import RK3588Camera

STEREO_LEFT_ID = "stereo_left_camera"
STEREO_RIGHT_ID = "stereo_right_camera"


class StereoD:
  def __init__(self) -> None:
    configs: Dict[str, dict] = {cfg['id']: cfg for cfg in HARDWARE.get_camera_configs()}
    if STEREO_LEFT_ID not in configs or STEREO_RIGHT_ID not in configs:
      raise RuntimeError("Stereo camera configuration missing from hardware profile")

    left_cfg = configs[STEREO_LEFT_ID]
    right_cfg = configs[STEREO_RIGHT_ID]

    self.left_cam = RK3588Camera(
      cam_type_state="leftStereoCameraState",
      stream_type=VisionStreamType.VISION_STREAM_STEREO_LEFT,
      device_path=left_cfg.get('device', '/dev/video2'),
      cam_id=STEREO_LEFT_ID,
    )
    self.right_cam = RK3588Camera(
      cam_type_state="rightStereoCameraState",
      stream_type=VisionStreamType.VISION_STREAM_STEREO_RIGHT,
      device_path=right_cfg.get('device', '/dev/video3'),
      cam_id=STEREO_RIGHT_ID,
    )

    self.pm = messaging.PubMaster(['stereoCameraObjects'])
    self.vipc = VisionIpcServer("stereod")
    self.vipc.create_buffers(VisionStreamType.VISION_STREAM_STEREO_LEFT, 20, self.left_cam.W, self.left_cam.H)
    self.vipc.create_buffers(VisionStreamType.VISION_STREAM_STEREO_RIGHT, 20, self.right_cam.W, self.right_cam.H)
    self.vipc.create_buffers(VisionStreamType.VISION_STREAM_STEREO_DEPTH, 20, self.left_cam.W, self.left_cam.H)
    self.vipc.start_listener()

    self.left_frame = 0
    self.right_frame = 0
    self.depth_frame = 0

    self.depth_blank = bytes(self.left_cam.H * self.left_cam.W * 3 // 2)

    self.left_gen = self.left_cam.read_frames()
    self.right_gen = self.right_cam.read_frames()

    self.ratekeeper = Ratekeeper(self.left_cam.sensor_specs['fps'], warning=False)

  def publish_depth(self) -> None:
    ts = int(time.time() * 1e9)
    self.vipc.send(VisionStreamType.VISION_STREAM_STEREO_DEPTH, self.depth_blank, self.depth_frame, ts, ts)
    self.depth_frame += 1

  def publish_objects(self) -> None:
    msg = messaging.new_message('stereoCameraObjects')
    msg.stereoCameraObjects.objects = []
    self.pm.send('stereoCameraObjects', msg)

  def run(self) -> None:
    try:
      while True:
        left_nv12 = next(self.left_gen)
        ts_left = int(time.time() * 1e9)
        self.vipc.send(VisionStreamType.VISION_STREAM_STEREO_LEFT, left_nv12, self.left_frame, ts_left, ts_left)
        self.left_frame += 1

        right_nv12 = next(self.right_gen)
        ts_right = int(time.time() * 1e9)
        self.vipc.send(VisionStreamType.VISION_STREAM_STEREO_RIGHT, right_nv12, self.right_frame, ts_right, ts_right)
        self.right_frame += 1

        self.publish_depth()
        self.publish_objects()
        self.ratekeeper.keep_time()
    except KeyboardInterrupt:
      pass


def main() -> None:
  StereoD().run()


if __name__ == "__main__":
  main()
