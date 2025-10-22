#!/usr/bin/env python3
"""Left blind-spot camera daemon for RK3588.

Captures the left USB camera feed, publishes `rearLeftCameraState`
frames over VisionIPC, and (for now) emits an empty
`leftRearCameraObjects` list so downstream fusion stays alive.
"""

from __future__ import annotations

import os
import time

import cv2
import cereal.messaging as messaging
from msgq.visionipc import VisionIpcServer, VisionStreamType
from openpilot.common.realtime import Ratekeeper
from selfdrive.camerad.camera import RK3588Camera
from selfdrive.camerad.rga_resize import RGAResize

LEFT_CAMERA_PATH = os.getenv("REAR_LEFT_CAMERA", "/dev/video2")
LEFT_CAMERA_WIDTH = int(os.getenv("REAR_LEFT_CAMERA_WIDTH", "1280"))
LEFT_CAMERA_HEIGHT = int(os.getenv("REAR_LEFT_CAMERA_HEIGHT", "720"))
LEFT_CAMERA_FPS = int(os.getenv("REAR_LEFT_CAMERA_FPS", "20"))


class LeftD:
  def __init__(self) -> None:
    self.cap = cv2.VideoCapture(LEFT_CAMERA_PATH, cv2.CAP_V4L2)
    if not self.cap.isOpened():
      raise RuntimeError(f"Unable to open left USB camera at {LEFT_CAMERA_PATH}")

    # Configure capture properties; fall back gracefully if hardware rejects a setting
    self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, LEFT_CAMERA_WIDTH)
    self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, LEFT_CAMERA_HEIGHT)
    self.cap.set(cv2.CAP_PROP_FPS, LEFT_CAMERA_FPS)
    self.cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc('M', 'J', 'P', 'G'))
    self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

    self.width = int(self.cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    self.height = int(self.cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    self.fps = self.cap.get(cv2.CAP_PROP_FPS) or LEFT_CAMERA_FPS

    self.pm = messaging.PubMaster(['rearLeftCameraState', 'leftRearCameraObjects'])
    self.vipc = VisionIpcServer("leftd")
    self.vipc.create_buffers(VisionStreamType.VISION_STREAM_REAR_LEFT, 20, self.width, self.height)
    self.vipc.start_listener()

    self.frame_id = 0
    self.period = 1.0 / self.fps
    self.rga = RGAResize()

  def _publish_frame(self, frame) -> None:
    if self.rga.available:
      nv12 = self.rga.resize_bgr_to_nv12(frame, self.width, self.height)
    else:
      nv12 = RK3588Camera._bgr_to_nv12(frame)
    ts = int(time.time() * 1e9)

    self.vipc.send(VisionStreamType.VISION_STREAM_REAR_LEFT, nv12, self.frame_id, ts, ts)

    state_msg = messaging.new_message('rearLeftCameraState', valid=True)
    dat = state_msg.rearLeftCameraState
    dat.frameId = self.frame_id
    dat.timestampSof = ts
    dat.timestampEof = ts
    dat.transform = [1., 0., 0., 0., 1., 0., 0., 0., 1.]
    self.pm.send('rearLeftCameraState', state_msg)

    objects_msg = messaging.new_message('leftRearCameraObjects')
    objects_msg.leftRearCameraObjects.objects = []
    self.pm.send('leftRearCameraObjects', objects_msg)

    self.frame_id += 1

  def run(self) -> None:
    rk = Ratekeeper(self.fps, warning=False)
    try:
      while True:
        ok, frame = self.cap.read()
        if not ok or frame is None:
          time.sleep(0.01)
          continue
        self._publish_frame(frame)
        rk.keep_time()
    finally:
      self.cap.release()


def main() -> None:
  LeftD().run()


if __name__ == "__main__":
  main()
