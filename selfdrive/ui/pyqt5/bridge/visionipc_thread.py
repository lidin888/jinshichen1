#!/usr/bin/env python3
"""
VisionIPC Background Thread - Receives camera frames
Zero-copy buffer passing to Qt main thread via signals
"""
from PyQt5.QtCore import QThread, pyqtSignal
from msgq.visionipc import VisionIpcClient, VisionStreamType
import time


class VisionIpcThread(QThread):
    """Background thread for VisionIPC frame reception"""

    # Signal: (stream_type, frame_data, width, height, stride)
    frame_ready = pyqtSignal(int, object, int, int, int)

    def __init__(self, stream_type: VisionStreamType, parent=None):
        super().__init__(parent)
        self.stream_type = stream_type
        self.running = False
        self.vipc = None

    def run(self):
        """Main receive loop"""
        # Determine process name
        if self.stream_type in [VisionStreamType.VISION_STREAM_ROAD,
                                VisionStreamType.VISION_STREAM_WIDE_ROAD]:
            proc_name = "camerad"
        elif self.stream_type in [VisionStreamType.VISION_STREAM_REAR_LEFT,
                                   VisionStreamType.VISION_STREAM_REAR_RIGHT]:
            proc_name = "rearcamerad"
        else:
            proc_name = "camerad"

        # Create VisionIPC client with conflation (drop old frames)
        self.vipc = VisionIpcClient(proc_name, self.stream_type, conflate=True)

        # Connection retry loop with timeout
        self.running = True
        timeout_start = time.monotonic()
        timeout_duration = 30  # 30 second timeout

        while self.running and not self.vipc.connect(False):
            elapsed = time.monotonic() - timeout_start
            if elapsed > timeout_duration:
                print(f"❌ VisionIPC timeout: {proc_name} stream {self.stream_type} not available after {timeout_duration}s")
                self.running = False
                return

            print(f"VisionIPC: Waiting for {proc_name} stream {self.stream_type}... ({elapsed:.0f}s)")
            time.sleep(0.2)

        if not self.running:
            return

        print(f"✅ VisionIPC connected: {proc_name} stream {self.stream_type}")

        # Main receive loop
        frame_count = 0
        while self.running:
            # Non-blocking receive with short timeout
            buf = self.vipc.recv(timeout_ms=100)

            if buf is not None:
                # Emit signal with buffer info (zero-copy)
                self.frame_ready.emit(
                    self.stream_type,
                    buf,  # Pass entire VisionBuf object
                    buf.width,
                    buf.height,
                    buf.stride
                )

                frame_count += 1
                if frame_count % 100 == 0:
                    print(f"VisionIPC: {frame_count} frames received from stream {self.stream_type}")

    def stop(self):
        """Stop the thread gracefully"""
        print(f"Stopping VisionIPC thread for stream {self.stream_type}...")
        self.running = False


if __name__ == '__main__':
    """Test VisionIPC thread independently"""
    from PyQt5.QtWidgets import QApplication
    from msgq.visionipc import VisionStreamType
    import sys

    app = QApplication(sys.argv)

    # Test road camera stream
    thread = VisionIpcThread(VisionStreamType.VISION_STREAM_ROAD)

    def on_frame(stream_type, buf, width, height, stride):
        print(f"Frame: {width}x{height}, stride={stride}, fd={buf.fd}")

    thread.frame_ready.connect(on_frame)
    thread.start()

    print("VisionIPC test running... (Ctrl+C to exit)")
    sys.exit(app.exec_())