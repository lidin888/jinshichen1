#!/usr/bin/env python3
"""Simple SocketCAN rear camera daemon for RK3588 USB cameras."""
from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass
from typing import List

import cv2

import cereal.messaging as messaging
from msgq.visionipc import VisionIpcServer, VisionStreamType
from openpilot.common.realtime import Ratekeeper
from selfdrive.camerad.camera import RK3588Camera

@dataclass
class USBCameraConfig:
  msg_name: str
  stream: VisionStreamType
  device_path: str
  width: int = 1280
  height: int = 720
  fps: int = 20

USB_CAMERA_CONFIGS: List[USBCameraConfig] = [
  USBCameraConfig("rearLeftCameraState", VisionStreamType.VISION_STREAM_REAR_LEFT, os.getenv("REAR_LEFT_CAMERA", "/dev/video2")),
  USBCameraConfig("rearRightCameraState", VisionStreamType.VISION_STREAM_REAR_RIGHT, os.getenv("REAR_RIGHT_CAMERA", "/dev/video3")),
]

class USBCamera:
  def __init__(self, config: USBCameraConfig) -> None:
    self.config = config
    self.cap = cv2.VideoCapture(config.device_path, cv2.CAP_V4L2)
    if not self.cap.isOpened():
      raise RuntimeError(f"Unable to open camera {config.device_path}")

    # Configure resolution and format
    self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, config.width)
    self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, config.height)
    self.cap.set(cv2.CAP_PROP_FPS, config.fps)
    self.cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc('M', 'J', 'P', 'G'))
    self.width = int(self.cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    self.height = int(self.cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

    self.frame_id = 0

  def read(self):
    ok, frame = self.cap.read()
    if not ok:
      return None
    return frame

  def close(self):
    try:
      self.cap.release()
    except Exception:
      pass

class RearCameraDaemon:
  def __init__(self) -> None:
    self.pm = messaging.PubMaster([cfg.msg_name for cfg in USB_CAMERA_CONFIGS])
    self.vipc = VisionIpcServer("rearcamerad")
    self.cameras: List[USBCamera] = []
    for cfg in USB_CAMERA_CONFIGS:
      try:
        cam = USBCamera(cfg)
        self.cameras.append(cam)
        self.vipc.create_buffers(cfg.stream, 20, cam.width, cam.height)
        print(f"✅ Rear camera {cfg.msg_name} on {cfg.device_path} ({cam.width}x{cam.height})")
      except Exception as e:
        print(f"⚠️ Unable to start {cfg.msg_name} on {cfg.device_path}: {e}")

    if not self.cameras:
      raise RuntimeError("No rear cameras available")

    self.vipc.start_listener()
    self.running = True
    self.threads = []
    for cam in self.cameras:
      t = threading.Thread(target=self._capture_loop, args=(cam,), daemon=True)
      t.start()
      self.threads.append(t)

  def stop(self):
    self.running = False
    for cam in self.cameras:
      cam.close()

  def _capture_loop(self, cam: USBCamera) -> None:
    cfg = next(c for c in USB_CAMERA_CONFIGS if c.msg_name == cam.config.msg_name)
    rk = Ratekeeper(cfg.fps, warning=False)
    while self.running:
      frame = cam.read()
      if frame is None:
        time.sleep(0.01)
        continue
      try:
        nv12 = RK3588Camera._bgr_to_nv12(frame)
        ts = int(time.time() * 1e9)
        self.vipc.send(cfg.stream, nv12, cam.frame_id, ts, ts)
        msg = messaging.new_message(cfg.msg_name, valid=True)
        dat = getattr(msg, cfg.msg_name)
        dat.frameId = cam.frame_id
        dat.timestampSof = ts
        dat.timestampEof = ts
        dat.transform = [1., 0., 0., 0., 1., 0., 0., 0., 1.]
        self.pm.send(cfg.msg_name, msg)
        cam.frame_id += 1
      except Exception as e:
        print(f"⚠️ Rear camera error ({cfg.msg_name}): {e}")
      rk.keep_time()


def main() -> int:
  try:
    daemon = RearCameraDaemon()
    print("🔥 Rear camera daemon started")
    while True:
      time.sleep(1)
  except KeyboardInterrupt:
    print("Stopping rear camera daemon")
  except Exception as e:
    print(f"❌ Rear camera daemon failed: {e}")
    return 1
  return 0

if __name__ == "__main__":
  exit(main())
