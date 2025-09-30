#!/usr/bin/env python3
"""
Integration test: CerealBridge + VisionIPC together
Validates zero-copy communication works
"""
from PyQt5.QtWidgets import QApplication, QMainWindow, QLabel, QVBoxLayout, QWidget
from PyQt5.QtCore import pyqtSlot
from cereal_bridge import CerealBridge
from visionipc_thread import VisionIpcThread
from msgq.visionipc import VisionStreamType
import sys


class BridgeTestWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Bridge Integration Test")
        self.resize(800, 600)

        # UI labels
        layout = QVBoxLayout()
        self.model_label = QLabel("Model: Waiting...")
        self.car_label = QLabel("Car State: Waiting...")
        self.camera_label = QLabel("Camera: Waiting...")

        layout.addWidget(self.model_label)
        layout.addWidget(self.car_label)
        layout.addWidget(self.camera_label)

        container = QWidget()
        container.setLayout(layout)
        self.setCentralWidget(container)

        # Setup bridges
        self.cereal_bridge = CerealBridge(update_rate_hz=20)
        self.cereal_bridge.model_updated.connect(self.on_model_updated)
        self.cereal_bridge.car_state_updated.connect(self.on_car_state_updated)
        self.cereal_bridge.start()

        self.vipc_thread = VisionIpcThread(VisionStreamType.VISION_STREAM_ROAD)
        self.vipc_thread.frame_ready.connect(self.on_frame_ready)
        self.vipc_thread.start()

        print("✅ Bridge test started")

    @pyqtSlot(object)
    def on_model_updated(self, model):
        self.model_label.setText(f"Model: frame={model.frameId}")

    @pyqtSlot(object)
    def on_car_state_updated(self, car_state):
        self.car_label.setText(f"Car: vEgo={car_state.vEgo:.1f} m/s")

    @pyqtSlot(int, object, int, int, int)
    def on_frame_ready(self, stream_type, buf, width, height, stride):
        self.camera_label.setText(f"Camera: {width}x{height} @ {stride} stride")

    def closeEvent(self, event):
        self.cereal_bridge.stop()
        self.vipc_thread.stop()
        self.vipc_thread.wait(1000)
        super().closeEvent(event)


if __name__ == '__main__':
    app = QApplication(sys.argv)
    window = BridgeTestWindow()
    window.show()
    sys.exit(app.exec_())