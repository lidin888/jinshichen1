#!/usr/bin/env python3
"""Right blind-spot camera daemon for RK3588."""

from __future__ import annotations

import os
import time

import cv2
import cereal.messaging as messaging
from msgq.visionipc import VisionIpcServer, VisionStreamType
from openpilot.common.realtime import Ratekeeper
from selfdrive.camerad.camera import RK3588Camera
from selfdrive.camerad.rga_resize import RGAResize

RIGHT_CAMERA_PATH = os.getenv("REAR_RIGHT_CAMERA", "/dev/video3")
RIGHT_CAMERA_WIDTH = int(os.getenv("REAR_RIGHT_CAMERA_WIDTH", "1280"))
RIGHT_CAMERA_HEIGHT = int(os.getenv("REAR_RIGHT_CAMERA_HEIGHT", "720"))
RIGHT_CAMERA_FPS = int(os.getenv("REAR_RIGHT_CAMERA_FPS", "20"))


class RightD:
  def __init__(self) -> None:
    self.cap = cv2.VideoCapture(RIGHT_CAMERA_PATH, cv2.CAP_V4L2)
    if not self.cap.isOpened():
      raise RuntimeError(f"Unable to open right USB camera at {RIGHT_CAMERA_PATH}")

    self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, RIGHT_CAMERA_WIDTH)
    self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, RIGHT_CAMERA_HEIGHT)
    self.cap.set(cv2.CAP_PROP_FPS, RIGHT_CAMERA_FPS)
    self.cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc('M', 'J', 'P', 'G'))
    self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

    self.width = int(self.cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    self.height = int(self.cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    self.fps = self.cap.get(cv2.CAP_PROP_FPS) or RIGHT_CAMERA_FPS

    self.pm = messaging.PubMaster(['rearRightCameraState', 'rightRearCameraObjects'])
    self.vipc = VisionIpcServer("rightd")
    self.vipc.create_buffers(VisionStreamType.VISION_STREAM_REAR_RIGHT, 20, self.width, self.height)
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

    self.vipc.send(VisionStreamType.VISION_STREAM_REAR_RIGHT, nv12, self.frame_id, ts, ts)

    state_msg = messaging.new_message('rearRightCameraState', valid=True)
    dat = state_msg.rearRightCameraState
    dat.frameId = self.frame_id
    dat.timestampSof = ts
    dat.timestampEof = ts
    dat.transform = [1., 0., 0., 0., 1., 0., 0., 0., 1.]
    self.pm.send('rearRightCameraState', state_msg)

    objects_msg = messaging.new_message('rightRearCameraObjects')
    objects_msg.rightRearCameraObjects.objects = []
    self.pm.send('rightRearCameraObjects', objects_msg)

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
  RightD().run()


if __name__ == "__main__":
  main()
