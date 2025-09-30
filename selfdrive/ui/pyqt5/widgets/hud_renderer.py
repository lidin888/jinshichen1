#!/usr/bin/env python3
"""
HudRenderer - Speed, cruise control, and alerts display
Simple text overlay copying openpilot style
"""
from PyQt5.QtWidgets import QWidget
from PyQt5.QtCore import Qt, pyqtSlot
from PyQt5.QtGui import QPainter, QColor, QPen, QFont


class HudRenderer(QWidget):
    """HUD overlay for speed, cruise, alerts"""

    def __init__(self, parent=None):
        super().__init__(parent)

        # Transparent overlay
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WA_TranslucentBackground)

        # State
        self.speed = 0.0  # m/s
        self.cruise_speed = 0.0  # m/s
        self.cruise_enabled = False
        self.alerts = []

        # Fonts
        self.speed_font = QFont('Inter', 60, QFont.Bold)
        self.cruise_font = QFont('Inter', 36, QFont.Bold)
        self.alert_font = QFont('Inter', 24, QFont.Bold)

        print("✅ HudRenderer initialized")

    @pyqtSlot(object)
    def on_car_state_updated(self, car_state):
        """Update from carState"""
        try:
            if hasattr(car_state, 'vEgo'):
                self.speed = car_state.vEgo  # m/s
                self.update()
        except Exception as e:
            print(f"HUD carState error: {e}")

    @pyqtSlot(object)
    def on_controls_updated(self, controls_state):
        """Update from controlsState"""
        try:
            if hasattr(controls_state, 'vCruise'):
                self.cruise_speed = controls_state.vCruise  # m/s
            if hasattr(controls_state, 'enabled'):
                self.cruise_enabled = controls_state.enabled
            self.update()
        except Exception as e:
            print(f"HUD controlsState error: {e}")

    @pyqtSlot(list)
    def on_alerts_updated(self, alerts):
        """Update alerts list"""
        self.alerts = alerts[:3]  # Max 3 alerts
        self.update()

    def paintEvent(self, event):
        """Render HUD"""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        # Draw speed (bottom-left)
        self._draw_speed(painter)

        # Draw cruise (bottom-center)
        if self.cruise_enabled:
            self._draw_cruise(painter)

        # Draw alerts (top-center)
        if self.alerts:
            self._draw_alerts(painter)

    def _draw_speed(self, painter):
        """Draw current speed"""
        # Convert m/s to mph
        speed_mph = int(self.speed * 2.237)

        # Position: bottom-left
        x = 50
        y = 550

        # Draw speed with shadow for readability
        painter.setFont(self.speed_font)

        # Shadow
        painter.setPen(QPen(QColor(0, 0, 0, 180), 3))
        painter.drawText(x + 2, y + 2, f"{speed_mph}")

        # Main text
        painter.setPen(QPen(Qt.white, 2))
        painter.drawText(x, y, f"{speed_mph}")

        # Unit (smaller)
        painter.setFont(QFont('Inter', 24))
        painter.drawText(x + 80, y, "mph")

    def _draw_cruise(self, painter):
        """Draw cruise control status"""
        if self.cruise_speed <= 0:
            return

        # Convert m/s to mph
        cruise_mph = int(self.cruise_speed * 2.237)

        # Position: bottom-center
        x = 400
        y = 550

        painter.setFont(self.cruise_font)

        # Shadow
        painter.setPen(QPen(QColor(0, 0, 0, 180), 3))
        painter.drawText(x + 2, y + 2, f"CRUISE {cruise_mph}")

        # Main text (green when active)
        painter.setPen(QPen(QColor(0, 255, 0, 255), 2))
        painter.drawText(x, y, f"CRUISE {cruise_mph}")

    def _draw_alerts(self, painter):
        """Draw alert messages"""
        if not self.alerts:
            return

        painter.setFont(self.alert_font)

        # Position: top-center
        x = 300
        y = 100

        for i, alert in enumerate(self.alerts):
            # Shadow
            painter.setPen(QPen(QColor(0, 0, 0, 200), 3))
            painter.drawText(x + 2, y + i * 35 + 2, alert)

            # Main text (red for warnings)
            painter.setPen(QPen(QColor(255, 100, 100, 255), 2))
            painter.drawText(x, y + i * 35, alert)


if __name__ == '__main__':
    """Test HUD renderer standalone"""
    from PyQt5.QtWidgets import QApplication
    import sys

    app = QApplication(sys.argv)

    # Create test widget
    widget = HudRenderer()
    widget.setGeometry(100, 100, 1024, 600)
    widget.setWindowTitle("HudRenderer Test")
    widget.setStyleSheet("background-color: rgba(0,0,0,100);")

    # Set test data
    class FakeCarState:
        vEgo = 20.0  # 20 m/s ≈ 45 mph

    class FakeControls:
        vCruise = 25.0  # 25 m/s ≈ 56 mph
        enabled = True

    widget.on_car_state_updated(FakeCarState())
    widget.on_controls_updated(FakeControls())
    widget.on_alerts_updated(["Lane Departure", "Following Too Close"])

    widget.show()

    print("HudRenderer test running...")
    sys.exit(app.exec_())
