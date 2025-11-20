#!/usr/bin/env python3
"""
Shared USB V4L2 helper inspired by LubanCat's v4l2Cam example.
Provides a minimal MMAP-only capture path that can be reused by webcamd/leftd/rightd.
"""

from __future__ import annotations

import os
import fcntl
import mmap
import select
from dataclasses import dataclass
from typing import Optional

import numpy as np
import cv2

from selfdrive.camerad.v4l2 import (
  VIDIOC_QUERYCAP,
  VIDIOC_S_FMT,
  VIDIOC_G_FMT,
  VIDIOC_S_PARM,
  VIDIOC_REQBUFS,
  VIDIOC_QUERYBUF,
  VIDIOC_QBUF,
  VIDIOC_DQBUF,
  VIDIOC_STREAMON,
  VIDIOC_STREAMOFF,
  V4L2_BUF_TYPE_VIDEO_CAPTURE,
  V4L2_MEMORY_MMAP,
  V4L2_PIX_FMT_YUYV,
  V4L2_PIX_FMT_NV12,
  V4L2_PIX_FMT_MJPEG,
  v4l2_capability,
  v4l2_pix_format,
  v4l2_buffer,
  v4l2_requestbuffers,
)


@dataclass
class USBBuffer:
  index: int
  length: int
  mmap_obj: mmap.mmap


class USBCamera:
  """Simple MMAP-based V4L2 reader for generic USB webcams."""

  def __init__(self,
               device_path: str,
               width: int,
               height: int,
               fps: int = 20,
               pixel_format: int = V4L2_PIX_FMT_YUYV):
    self.device_path = device_path
    self.width = width
    self.height = height
    self.fps = fps
    self.pixel_format = pixel_format
    self.fd: int = -1
    self.buffers: list[USBBuffer] = []
    self.streaming = False

  def open(self) -> bool:
    self.fd = os.open(self.device_path, os.O_RDWR | os.O_NONBLOCK)
    self._query_caps()
    self._set_format()
    self._set_fps()
    self._init_mmap_buffers()
    self._start_stream()
    return True

  def close(self) -> None:
    if self.streaming:
      self._stop_stream()
    for buf in self.buffers:
      buf.mmap_obj.close()
    self.buffers.clear()
    if self.fd >= 0:
      os.close(self.fd)
    self.fd = -1

  def capture_frame(self, timeout: float = 0.5) -> Optional[np.ndarray]:
    """
    Capture a frame and return it as NV12 bytes.
    """
    if self.fd < 0:
      return None

    ready, _, _ = select.select([self.fd], [], [], timeout)
    if not ready:
      return None

    buf = v4l2_buffer()
    buf.type = V4L2_BUF_TYPE_VIDEO_CAPTURE
    buf.memory = V4L2_MEMORY_MMAP
    fcntl.ioctl(self.fd, VIDIOC_DQBUF, buf)

    mmap_obj = self.buffers[buf.index].mmap_obj
    mmap_obj.seek(0)
    raw = np.frombuffer(mmap_obj.read(buf.bytesused), dtype=np.uint8).copy()

    fcntl.ioctl(self.fd, VIDIOC_QBUF, buf)

    if self.pixel_format == V4L2_PIX_FMT_NV12:
      return raw
    if self.pixel_format == V4L2_PIX_FMT_YUYV:
      return yuyv_to_nv12(raw, self.width, self.height)
    if self.pixel_format == V4L2_PIX_FMT_MJPEG:
      return mjpeg_to_nv12(raw, self.width, self.height)
    return raw

  def _query_caps(self) -> None:
    cap = v4l2_capability()
    fcntl.ioctl(self.fd, VIDIOC_QUERYCAP, cap)

  def _set_format(self) -> None:
    fmt = v4l2_pix_format()
    fmt.width = self.width
    fmt.height = self.height
    fmt.pixelformat = self.pixel_format
    try:
      fcntl.ioctl(self.fd, VIDIOC_S_FMT, fmt)
    except OSError as e:
      print(f"USBCamera: VIDIOC_S_FMT failed ({e}); keeping driver defaults")
    try:
      fcntl.ioctl(self.fd, VIDIOC_G_FMT, fmt)
    except OSError:
      pass
    self.width = fmt.width
    self.height = fmt.height
    self.pixel_format = fmt.pixelformat

  def _set_fps(self) -> None:
    # struct v4l2_streamparm is 200 bytes; reuse bytearray approach
    parm = bytearray(200)
    view = memoryview(parm)
    view[0:4] = int(V4L2_BUF_TYPE_VIDEO_CAPTURE).to_bytes(4, 'little')
    num_off = 16
    den_off = 20
    view[num_off:num_off + 4] = (1).to_bytes(4, 'little')
    view[den_off:den_off + 4] = max(1, self.fps).to_bytes(4, 'little')
    if 'VIDIOC_S_PARM' not in globals():
      return
    try:
      fcntl.ioctl(self.fd, VIDIOC_S_PARM, view)
    except OSError:
      print("USBCamera: VIDIOC_S_PARM failed; using driver FPS default")

  def _init_mmap_buffers(self, count: int = 4) -> None:
    req = v4l2_requestbuffers()
    req.count = count
    req.type = V4L2_BUF_TYPE_VIDEO_CAPTURE
    req.memory = V4L2_MEMORY_MMAP
    fcntl.ioctl(self.fd, VIDIOC_REQBUFS, req)
    actual = req.count
    self.buffers = []
    for idx in range(actual):
      buf = v4l2_buffer()
      buf.type = V4L2_BUF_TYPE_VIDEO_CAPTURE
      buf.memory = V4L2_MEMORY_MMAP
      buf.index = idx
      fcntl.ioctl(self.fd, VIDIOC_QUERYBUF, buf)
      mm = mmap.mmap(self.fd, buf.length, mmap.MAP_SHARED,
                     mmap.PROT_READ | mmap.PROT_WRITE, offset=buf.m[0])
      self.buffers.append(USBBuffer(index=idx, length=buf.length, mmap_obj=mm))
      fcntl.ioctl(self.fd, VIDIOC_QBUF, buf)

  def _start_stream(self) -> None:
    buf_type = (V4L2_BUF_TYPE_VIDEO_CAPTURE).to_bytes(4, 'little')
    fcntl.ioctl(self.fd, VIDIOC_STREAMON, buf_type)
    self.streaming = True

  def _stop_stream(self) -> None:
    buf_type = (V4L2_BUF_TYPE_VIDEO_CAPTURE).to_bytes(4, 'little')
    try:
      fcntl.ioctl(self.fd, VIDIOC_STREAMOFF, buf_type)
    finally:
      self.streaming = False


def yuyv_to_nv12(frame: np.ndarray, width: int, height: int) -> np.ndarray:
  """Convert packed YUYV data into NV12 layout."""
  if frame.size < width * height * 2:
    return np.empty(0, dtype=np.uint8)

  pairs = frame.reshape((height, width // 2, 4))
  y = np.empty((height, width), dtype=np.uint8)
  y[:, 0::2] = pairs[:, :, 0]
  y[:, 1::2] = pairs[:, :, 2]

  u = pairs[:, :, 1]
  v = pairs[:, :, 3]
  u = ((u[0::2, :] + u[1::2, :]) // 2).astype(np.uint8)
  v = ((v[0::2, :] + v[1::2, :]) // 2).astype(np.uint8)

  uv = np.empty((height // 2, width), dtype=np.uint8)
  uv[:, 0::2] = u
  uv[:, 1::2] = v

  return np.concatenate((y.flatten(), uv.flatten()))


def mjpeg_to_nv12(frame: np.ndarray, width: int, height: int) -> np.ndarray:
  bgr = cv2.imdecode(frame, cv2.IMREAD_COLOR)
  if bgr is None:
    raise RuntimeError("Failed to decode MJPEG frame")
  h, w, _ = bgr.shape
  if h != height or w != width:
    height, width = h, w
  yuv420 = cv2.cvtColor(bgr, cv2.COLOR_BGR2YUV_I420)
  y_size = width * height
  uv_size = y_size // 4
  y = yuv420[:y_size]
  u = yuv420[y_size:y_size + uv_size]
  v = yuv420[y_size + uv_size:]
  uv = np.empty(uv_size * 2, dtype=np.uint8)
  uv[0::2] = u
  uv[1::2] = v
  return np.concatenate((y, uv))
