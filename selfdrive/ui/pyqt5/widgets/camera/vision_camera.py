#!/usr/bin/env python3
"""
VisionCameraWidget - Simple camera display using VisionIPC
Zero-copy frame rendering with QPixmap
"""
from PyQt5.QtWidgets import QWidget, QLabel
from PyQt5.QtCore import pyqtSlot, Qt
from PyQt5.QtGui import QImage, QPixmap
from msgq.visionipc import VisionStreamType
import numpy as np
import time

from openpilot.selfdrive.ui.pyqt5.bridge.visionipc_thread import VisionIpcThread


class VisionCameraWidget(QWidget):
    """Simple camera widget for road/rear cameras"""

    def __init__(self, stream_type: VisionStreamType, parent=None):
        super().__init__(parent)
        self.stream_type = stream_type

        # QLabel for displaying frames
        self.image_label = QLabel(self)
        self.image_label.setAlignment(Qt.AlignCenter)
        self.image_label.setStyleSheet("background-color: black;")

        # VisionIPC thread
        self.vipc_thread = VisionIpcThread(stream_type)
        self.vipc_thread.frame_ready.connect(self.on_frame_ready)

        # Performance tracking
        self.frame_count = 0
        self.last_log_time = time.monotonic()

        # Start receiving frames
        self.vipc_thread.start()

        print(f"✅ VisionCameraWidget initialized for stream {stream_type}")

    def resizeEvent(self, event):
        """Resize image label to fill widget"""
        self.image_label.setGeometry(0, 0, self.width(), self.height())
        super().resizeEvent(event)

    @pyqtSlot(int, object, int, int, int)
    def on_frame_ready(self, stream_type, buf, width, height, stride):
        """Handle new frame from VisionIPC"""
        try:
            # Get Y plane (luminance) from buffer
            # For now, just display grayscale (simple, fast)
            # TODO: Add UV plane for full color in Phase 7 optimization

            # Create numpy array from buffer data (zero-copy view)
            y_len = stride * height
            y_data = np.frombuffer(buf.data, dtype=np.uint8, count=y_len)
            y_plane = y_data[:height * stride].reshape((height, stride))

            # Crop to actual width (stride may be larger)
            y_plane = y_plane[:, :width]

            # Convert to QImage (grayscale for now)
            qimg = QImage(
                y_plane.data,
                width,
                height,
                stride if stride == width else width,
                QImage.Format_Grayscale8
            )

            # Scale to widget size
            pixmap = QPixmap.fromImage(qimg)
            scaled_pixmap = pixmap.scaled(
                self.image_label.size(),
                Qt.KeepAspectRatio,
                Qt.SmoothTransformation
            )

            # Display
            self.image_label.setPixmap(scaled_pixmap)

            # Performance tracking
            self.frame_count += 1
            if self.frame_count % 100 == 0:
                self._log_fps()

        except Exception as e:
            print(f"❌ Error processing frame: {e}")

    def _log_fps(self):
        """Log frame rate"""
        now = time.monotonic()
        elapsed = now - self.last_log_time
        fps = 100 / elapsed
        print(f"Camera stream {self.stream_type}: {fps:.1f} FPS")
        self.last_log_time = now

    def cleanup(self):
        """Stop VisionIPC thread"""
        if self.vipc_thread:
            self.vipc_thread.stop()
            self.vipc_thread.wait(1000)
            print(f"VisionCameraWidget stopped for stream {self.stream_type}")


if __name__ == '__main__':
    """Test camera widget standalone"""
    from PyQt5.QtWidgets import QApplication
    import sys

    app = QApplication(sys.argv)

    # Test with road camera
    widget = VisionCameraWidget(VisionStreamType.VISION_STREAM_ROAD)
    widget.setGeometry(100, 100, 1024, 600)
    widget.setWindowTitle("VisionCameraWidget Test")
    widget.show()

    print("Camera widget test running... (Ctrl+C to exit)")
    sys.exit(app.exec_())
