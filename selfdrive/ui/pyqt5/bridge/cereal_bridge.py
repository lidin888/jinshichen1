#!/usr/bin/env python3
"""
Cereal Message Bridge - Translates cereal msgq to Qt signals
Zero-copy message passing with non-blocking updates
"""
from PyQt5.QtCore import QObject, QTimer, pyqtSignal, Qt
from cereal import messaging
import time


class CerealBridge(QObject):
    """Bridge between cereal messaging and PyQt5 signals"""

    # Define signals for each message type
    model_updated = pyqtSignal(object)        # modelV2
    car_state_updated = pyqtSignal(object)    # carState
    controls_updated = pyqtSignal(object)     # controlsState
    calibration_updated = pyqtSignal(object)  # liveCalibration
    radar_updated = pyqtSignal(object)        # radarState
    device_state_updated = pyqtSignal(object) # deviceState
    panda_states_updated = pyqtSignal(object) # pandaStates
    selfdrive_state_updated = pyqtSignal(object) # selfdriveState
    driver_monitoring_updated = pyqtSignal(object) # driverMonitoringState

    def __init__(self, update_rate_hz=30, parent=None):
        super().__init__(parent)

        # Subscribe to all UI-relevant topics
        self.topics = [
            'modelV2', 'carState', 'controlsState', 'liveCalibration',
            'radarState', 'deviceState', 'pandaStates', 'carParams',
            'roadCameraState', 'wideRoadCameraState', 'selfdriveState',
            'driverMonitoringState'
        ]

        self.sm = messaging.SubMaster(self.topics)

        # Update timer (non-blocking polling)
        self.timer = QTimer()
        self.timer.timeout.connect(self.update)
        self.timer.setInterval(int(1000 / update_rate_hz))
        self.timer.setTimerType(Qt.PreciseTimer)

        # Performance tracking
        self.frame_count = 0
        self.last_log_time = time.monotonic()

    def start(self):
        """Start polling cereal messages"""
        self.timer.start()
        print(f"CerealBridge started @ {1000/self.timer.interval():.1f} Hz")

    def stop(self):
        """Stop polling"""
        self.timer.stop()
        print("CerealBridge stopped")

    def update(self):
        """Poll messages and emit signals (non-blocking)"""
        # Non-blocking poll (timeout=0)
        self.sm.update(0)

        # Emit signals only for updated messages (zero-copy)
        if self.sm.updated['modelV2']:
            self.model_updated.emit(self.sm['modelV2'])

        if self.sm.updated['carState']:
            self.car_state_updated.emit(self.sm['carState'])

        if self.sm.updated['controlsState']:
            self.controls_updated.emit(self.sm['controlsState'])

        if self.sm.updated['liveCalibration']:
            self.calibration_updated.emit(self.sm['liveCalibration'])

        if self.sm.updated['radarState']:
            self.radar_updated.emit(self.sm['radarState'])

        if self.sm.updated['deviceState']:
            self.device_state_updated.emit(self.sm['deviceState'])

        if self.sm.updated['pandaStates']:
            self.panda_states_updated.emit(self.sm['pandaStates'])

        if self.sm.updated['selfdriveState']:
            self.selfdrive_state_updated.emit(self.sm['selfdriveState'])

        if self.sm.updated['driverMonitoringState']:
            self.driver_monitoring_updated.emit(self.sm['driverMonitoringState'])

        # Performance logging (every 100 frames)
        self.frame_count += 1
        if self.frame_count % 100 == 0:
            self._log_performance()

    def _log_performance(self):
        """Log update rate"""
        now = time.monotonic()
        elapsed = now - self.last_log_time
        fps = 100 / elapsed

        if fps < 25:  # Warning if below 25 Hz
            print(f"⚠️  CerealBridge slow: {fps:.1f} Hz")

        self.last_log_time = now

    def get_data(self, topic):
        """Get latest data for a topic (compatibility API)"""
        return self.sm[topic]


if __name__ == '__main__':
    """Test CerealBridge independently"""
    from PyQt5.QtWidgets import QApplication
    import sys

    app = QApplication(sys.argv)

    bridge = CerealBridge(update_rate_hz=20)

    # Test signal connections
    bridge.model_updated.connect(lambda m: print(f"Model frame: {m.frameId}"))
    bridge.car_state_updated.connect(lambda c: print(f"Speed: {c.vEgo:.1f} m/s"))

    bridge.start()

    print("CerealBridge test running... (Ctrl+C to exit)")
    sys.exit(app.exec_())