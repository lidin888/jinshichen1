#!/usr/bin/env python3
"""CameraOverlay - blind-spot preview that swaps feeds based on blinkers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Optional

import numpy as np
from PyQt5.QtCore import Qt, pyqtSlot
from PyQt5.QtGui import QImage, QPixmap
from PyQt5.QtWidgets import QLabel, QWidget

from msgq.visionipc import VisionStreamType

from openpilot.selfdrive.ui.pyqt5.bridge.visionipc_thread import VisionIpcThread

OVERLAY_WIDTH = 250
OVERLAY_HEIGHT = 150
BORDER_STYLE = """
    CameraOverlay {
        background-color: black;
        border: 2px solid rgba(0, 150, 255, 200);
        border-radius: 5px;
    }
"""


@dataclass
class OverlayPosition:
  x: int
  y: int


class CameraOverlay(QWidget):
  """Single-corner overlay that can display either blind-spot feed."""

  def __init__(
      self,
      streams: Dict[str, VisionStreamType],
      positions: Dict[str, OverlayPosition],
      parent: Optional[QWidget] = None,
  ) -> None:
    super().__init__(parent)

    if not streams:
      raise ValueError("CameraOverlay requires at least one stream")

    self._streams = streams
    self._positions = positions
    self._stream_to_side = {stream: side for side, stream in streams.items()}
    self._threads: Dict[str, VisionIpcThread] = {}
    self._frame_count: Dict[str, int] = {side: 0 for side in streams}
    self._last_log_time: Dict[str, float] = {side: 0.0 for side in streams}
    self._active_side: Optional[str] = None

    # Widget setup
    self.setFixedSize(OVERLAY_WIDTH, OVERLAY_HEIGHT)
    self.setStyleSheet(BORDER_STYLE)

    self.image_label = QLabel(self)
    self.image_label.setAlignment(Qt.AlignCenter)
    self.image_label.setGeometry(0, 0, OVERLAY_WIDTH, OVERLAY_HEIGHT)

    # Spin up VisionIPC threads for each configured stream
    for side, stream in streams.items():
      thread = VisionIpcThread(stream)
      thread.frame_ready.connect(self.on_frame_ready)
      thread.start()
      self._threads[side] = thread
      print(f"✅ CameraOverlay thread started for {side} ({stream})")

    self.hide()

  @pyqtSlot(int, object, int, int, int)
  def on_frame_ready(self, stream_type, buf, width, height, stride) -> None:
    side = self._stream_to_side.get(stream_type)
    if side != self._active_side:
      return

    # Only update while visible to avoid unnecessary work
    if not self.isVisible():
      return

    try:
      y_len = stride * height
      y_data = np.frombuffer(buf.data, dtype=np.uint8, count=y_len)
      y_plane = y_data[:height * stride].reshape((height, stride))[:, :width]

      qimg = QImage(
          y_plane.data,
          width,
          height,
          stride if stride == width else width,
          QImage.Format_Grayscale8,
      )

      pixmap = QPixmap.fromImage(qimg).scaled(
          OVERLAY_WIDTH,
          OVERLAY_HEIGHT,
          Qt.KeepAspectRatio,
          Qt.SmoothTransformation,
      )
      self.image_label.setPixmap(pixmap)

      self._frame_count[side] += 1
    except Exception as err:  # pragma: no cover - best effort logging
      print(f"❌ CameraOverlay frame error ({side}): {err}")

  def set_active_side(self, side: Optional[str]) -> None:
    if side == self._active_side:
      return

    self._active_side = side

    if side is None:
      self.hide()
      return

    position = self._positions.get(side)
    if position:
      self.move(position.x, position.y)

    self.show()

  def cleanup(self) -> None:
    for side, thread in self._threads.items():
      thread.stop()
      thread.wait(1000)
      print(f"CameraOverlay stopped ({side})")

    self._threads.clear()

  @property
  def active_side(self) -> Optional[str]:
    return self._active_side


if __name__ == "__main__":  # pragma: no cover
  import sys
  import time
  from PyQt5.QtWidgets import QApplication

  app = QApplication(sys.argv)

  overlay = CameraOverlay(
      streams={
          "left": VisionStreamType.VISION_STREAM_REAR_LEFT,
          "right": VisionStreamType.VISION_STREAM_REAR_RIGHT,
      },
      positions={
          "left": OverlayPosition(100, 100),
          "right": OverlayPosition(600, 100),
      },
  )

  overlay.show()
  overlay.set_active_side("left")

  # Toggle sides for demo purposes
  def toggle():
    overlay.set_active_side("right" if overlay._active_side == "left" else "left")

  from PyQt5.QtCore import QTimer

  timer = QTimer()
  timer.timeout.connect(toggle)
  timer.start(2000)

  try:
    sys.exit(app.exec_())
  finally:
    overlay.cleanup()
