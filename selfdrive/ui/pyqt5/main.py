#!/usr/bin/env python3
"""
nagaspilot PyQt5 UI - Main Entry Point
Based on nagasware architecture with cereal/VisionIPC integration
"""
import sys
import os
import gc
from PyQt5.QtWidgets import QApplication, QMainWindow
from PyQt5.QtCore import Qt, QTimer

# Configure Python GC for real-time performance
gc.set_threshold(50000, 10, 10)  # Less frequent GC
gc.disable()  # Manual GC only

# Local imports
from openpilot.selfdrive.ui.pyqt5.bridge.cereal_bridge import CerealBridge
from openpilot.selfdrive.ui.pyqt5.widgets.overlays.border_overlay import BorderOverlay


class MainWindow(QMainWindow):
    """Main PyQt5 UI Window"""

    def __init__(self):
        super().__init__()
        self.setWindowTitle("nagaspilot PyQt5 UI")
        self.setFixedSize(1024, 600)  # 1024x600 automotive display

        # Initialize bridges
        self.cereal_bridge = CerealBridge(update_rate_hz=30)

        # Create UI
        self._setup_ui()

        # Start bridges
        self.cereal_bridge.start()

        # GC timer (manual collection when safe)
        self.gc_timer = QTimer()
        self.gc_timer.timeout.connect(self.safe_gc)
        self.gc_timer.start(10000)  # Every 10 seconds

        print("✅ PyQt5 UI initialized")

    def _setup_ui(self):
        """Setup UI structure"""
        # Import here to avoid circular imports
        from openpilot.selfdrive.ui.pyqt5.views.onroad_view import OnroadView

        # Create onroad view (road camera + model overlay)
        self.onroad_view = OnroadView(
            cereal_bridge=self.cereal_bridge,
            parent=self
        )
        self.setCentralWidget(self.onroad_view)

        # Border overlays (copied from nagasware) - stack on top
        self._setup_border_overlays()

    def _setup_border_overlays(self):
        """Create border alert overlays"""
        self.border_overlays = {
            'top': BorderOverlay('top', parent=self, blink_interval_ms=300),
            'bottom': BorderOverlay('bottom', parent=self),
            'left': BorderOverlay('left', parent=self),
            'right': BorderOverlay('right', parent=self)
        }

        # Position overlays for 1024x600 display
        self.border_overlays['top'].setGeometry(0, 0, 1024, 50)
        self.border_overlays['bottom'].setGeometry(0, 550, 1024, 50)
        self.border_overlays['left'].setGeometry(0, 0, 50, 600)
        self.border_overlays['right'].setGeometry(974, 0, 50, 600)

    def safe_gc(self):
        """Manual GC when safe (car stopped)"""
        car_state = self.cereal_bridge.get_data('carState')
        if hasattr(car_state, 'vEgo') and car_state.vEgo < 0.1:
            gc.collect(0)  # Gen-0 only (fast, ~1-5ms)

    def closeEvent(self, event):
        """Cleanup on exit"""
        self.cereal_bridge.stop()
        if hasattr(self, 'onroad_view'):
            self.onroad_view.cleanup()
        super().closeEvent(event)


def main():
    """Application entry point"""
    # Set CPU affinity to A76 core 7 (big core for performance)
    import os
    try:
        # RK3588 CPU layout:
        # Core 0-3: Cortex-A55 (little cores)
        # Core 4-5: Cortex-A76 (big cores)
        # Core 6-7: Cortex-A76 (big cores)
        # Set to core 7 (A76 big core)
        os.sched_setaffinity(0, {7})
        print(f"✅ PyQt5 UI pinned to CPU core 7 (A76)")
    except Exception as e:
        print(f"⚠️  Could not set CPU affinity: {e}")

    # Qt environment
    os.environ['QT_QPA_PLATFORM'] = 'eglfs'  # Direct rendering (no X11)
    os.environ['QT_QPA_EGLFS_INTEGRATION'] = 'eglfs_kms'

    app = QApplication(sys.argv)
    app.setApplicationName("nagaspilot PyQt5")

    window = MainWindow()
    window.show()

    return app.exec_()


if __name__ == '__main__':
    sys.exit(main())