#!/usr/bin/env python3
"""
RearCameraOverlay - Corner camera display (blinker-triggered)
Small 250x150 overlay for rear-left/rear-right cameras
"""
from PyQt5.QtWidgets import QWidget, QLabel
from PyQt5.QtCore import pyqtSlot, Qt
from PyQt5.QtGui import QImage, QPixmap
from msgq.visionipc import VisionStreamType
import numpy as np
import time

from openpilot.selfdrive.ui.pyqt5.bridge.visionipc_thread import VisionIpcThread


class RearCameraOverlay(QWidget):
    """Corner overlay for rear camera (blinker-triggered)"""

    def __init__(self, stream_type: VisionStreamType, position='left', parent=None):
        super().__init__(parent)

        self.stream_type = stream_type
        self.position = position  # 'left' or 'right'

        # Fixed size for corner overlay
        self.setFixedSize(250, 150)

        # Styling
        self.setStyleSheet("""
            RearCameraOverlay {
                background-color: black;
                border: 2px solid rgba(0, 150, 255, 200);
                border-radius: 5px;
            }
        """)

        # QLabel for displaying frames
        self.image_label = QLabel(self)
        self.image_label.setAlignment(Qt.AlignCenter)
        self.image_label.setGeometry(0, 0, 250, 150)

        # VisionIPC thread
        self.vipc_thread = VisionIpcThread(stream_type)
        self.vipc_thread.frame_ready.connect(self.on_frame_ready)

        # Performance tracking
        self.frame_count = 0
        self.last_log_time = time.monotonic()

        # Initially hidden
        self.hide()

        # Start receiving frames
        self.vipc_thread.start()

        print(f"✅ RearCameraOverlay initialized ({position}) for stream {stream_type}")

    @pyqtSlot(int, object, int, int, int)
    def on_frame_ready(self, stream_type, buf, width, height, stride):
        """Handle new frame from VisionIPC"""
        # Only update if visible (save CPU when hidden)
        if not self.isVisible():
            return

        try:
            # Get Y plane (grayscale for now)
            y_len = stride * height
            y_data = np.frombuffer(buf.data, dtype=np.uint8, count=y_len)
            y_plane = y_data[:height * stride].reshape((height, stride))

            # Crop to actual width
            y_plane = y_plane[:, :width]

            # Convert to QImage (grayscale)
            qimg = QImage(
                y_plane.data,
                width,
                height,
                stride if stride == width else width,
                QImage.Format_Grayscale8
            )

            # Scale to overlay size (250x150)
            pixmap = QPixmap.fromImage(qimg)
            scaled_pixmap = pixmap.scaled(
                250, 150,
                Qt.KeepAspectRatio,
                Qt.SmoothTransformation
            )

            # Display
            self.image_label.setPixmap(scaled_pixmap)

            # Performance tracking
            self.frame_count += 1
            if self.frame_count % 50 == 0:
                self._log_fps()

        except Exception as e:
            print(f"❌ Error processing rear camera frame: {e}")

    def _log_fps(self):
        """Log frame rate"""
        now = time.monotonic()
        elapsed = now - self.last_log_time
        fps = 50 / elapsed
        print(f"Rear camera {self.position}: {fps:.1f} FPS")
        self.last_log_time = now

    def cleanup(self):
        """Stop VisionIPC thread"""
        if self.vipc_thread:
            self.vipc_thread.stop()
            self.vipc_thread.wait(1000)
            print(f"RearCameraOverlay stopped ({self.position})")


if __name__ == '__main__':
    """Test rear camera overlay standalone"""
    from PyQt5.QtWidgets import QApplication
    import sys

    app = QApplication(sys.argv)

    # Test with rear-left camera
    widget = RearCameraOverlay(
        VisionStreamType.VISION_STREAM_REAR_LEFT,
        position='left'
    )
    widget.setGeometry(100, 100, 250, 150)
    widget.setWindowTitle("RearCameraOverlay Test")
    widget.show()

    print("Rear camera overlay test running...")
    print("Note: Requires rearcamerad running with USB cameras")

    sys.exit(app.exec_())
