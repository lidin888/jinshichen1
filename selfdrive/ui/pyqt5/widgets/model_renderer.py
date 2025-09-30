#!/usr/bin/env python3
"""
ModelRenderer - Lane lines, path, and lead car visualization
Simple QPainter overlay on top of camera view
"""
from PyQt5.QtWidgets import QWidget
from PyQt5.QtCore import Qt, pyqtSlot
from PyQt5.QtGui import QPainter, QColor, QPen, QPolygonF, QPointF
import numpy as np


class ModelRenderer(QWidget):
    """Overlay widget for model visualization"""

    def __init__(self, parent=None):
        super().__init__(parent)

        # Transparent overlay
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WA_TranslucentBackground)

        # Model data
        self.model = None
        self.calibration = None
        self.lead_one = None

        # Colors (openpilot style)
        self.lane_line_color = QColor(0, 150, 255, 180)  # Blue
        self.path_color = QColor(255, 255, 255, 200)     # White
        self.lead_color = QColor(255, 0, 0, 220)         # Red

        print("✅ ModelRenderer initialized")

    @pyqtSlot(object)
    def on_model_updated(self, model):
        """Update model data from CerealBridge"""
        self.model = model
        self.update()  # Trigger repaint

    @pyqtSlot(object)
    def on_calibration_updated(self, calibration):
        """Update calibration data"""
        self.calibration = calibration

    @pyqtSlot(object)
    def on_radar_updated(self, radar_state):
        """Update lead car data"""
        if hasattr(radar_state, 'leadOne'):
            self.lead_one = radar_state.leadOne

    def paintEvent(self, event):
        """Render model overlay"""
        if not self.model:
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        try:
            # Draw in order: lane lines, path, lead car
            self._draw_lane_lines(painter)
            self._draw_path(painter)
            self._draw_lead_car(painter)
        except Exception as e:
            print(f"⚠️  Model render error: {e}")

    def _draw_lane_lines(self, painter):
        """Draw lane lines (simple version)"""
        if not hasattr(self.model, 'laneLines'):
            return

        try:
            lane_lines = self.model.laneLines
            lane_probs = self.model.laneLineProbs

            # Draw each lane line
            for i, (line, prob) in enumerate(zip(lane_lines, lane_probs)):
                if prob < 0.3:  # Skip low confidence lines
                    continue

                # Get line points (x, y, z arrays)
                if not hasattr(line, 'x') or not hasattr(line, 'y'):
                    continue

                x = line.x  # Distance forward
                y = line.y  # Distance lateral

                # Convert to screen coordinates (simple projection)
                points = self._project_to_screen(x, y, max_points=20)

                if len(points) < 2:
                    continue

                # Create polygon
                polygon = QPolygonF([QPointF(p[0], p[1]) for p in points])

                # Draw with transparency based on confidence
                alpha = int(prob * 180)
                pen = QPen(QColor(0, 150, 255, alpha), 3)
                painter.setPen(pen)
                painter.drawPolyline(polygon)

        except Exception as e:
            print(f"Lane line draw error: {e}")

    def _draw_path(self, painter):
        """Draw planned path (simple version)"""
        if not hasattr(self.model, 'position'):
            return

        try:
            position = self.model.position

            if not hasattr(position, 'x') or not hasattr(position, 'y'):
                return

            x = position.x
            y = position.y

            # Convert to screen coordinates
            points = self._project_to_screen(x, y, max_points=30)

            if len(points) < 2:
                return

            # Create path polygon (thicker than lane lines)
            polygon = QPolygonF([QPointF(p[0], p[1]) for p in points])

            # Draw path
            pen = QPen(self.path_color, 5)
            painter.setPen(pen)
            painter.drawPolyline(polygon)

        except Exception as e:
            print(f"Path draw error: {e}")

    def _draw_lead_car(self, painter):
        """Draw lead car indicator (simple box)"""
        if not self.lead_one:
            return

        try:
            if not hasattr(self.lead_one, 'status') or not self.lead_one.status:
                return

            # Get lead car distance
            d_rel = self.lead_one.dRel  # Distance forward (meters)
            y_rel = self.lead_one.yRel  # Lateral offset (meters)

            # Project to screen
            points = self._project_to_screen([d_rel], [y_rel])

            if not points:
                return

            x, y = points[0]

            # Draw box around lead car position
            box_size = 40
            painter.setPen(QPen(self.lead_color, 3))
            painter.drawRect(
                int(x - box_size/2),
                int(y - box_size/2),
                box_size,
                box_size
            )

            # Draw distance text
            painter.setPen(QPen(Qt.white, 2))
            painter.drawText(
                int(x - 20),
                int(y - box_size/2 - 10),
                f"{int(d_rel)}m"
            )

        except Exception as e:
            print(f"Lead car draw error: {e}")

    def _project_to_screen(self, x_array, y_array, max_points=20):
        """
        Simple 3D to 2D projection
        This is a simplified version - Phase 7 will use proper camera matrix

        x_array: Forward distance (meters)
        y_array: Lateral offset (meters) - negative is left, positive is right
        Returns: List of (screen_x, screen_y) points
        """
        points = []

        try:
            # Simple perspective projection
            # Constants (tuned for 1024x600 display)
            focal_length = 600  # Pixels
            cam_height = 1.22   # Camera height (meters)

            # Sample points (don't draw all to improve performance)
            step = max(1, len(x_array) // max_points)

            for i in range(0, len(x_array), step):
                x = x_array[i]  # Forward distance
                y = y_array[i]  # Lateral offset

                if x < 1.0:  # Skip too close points
                    continue

                # Simple projection
                # screen_x: lateral position scaled by distance
                # screen_y: vertical position based on distance (vanishing point)

                screen_x = 512 + (y / x) * focal_length  # Center is 512 (1024/2)
                screen_y = 300 + (cam_height / x) * focal_length  # Horizon ~300

                # Clamp to screen bounds
                if 0 <= screen_x <= 1024 and 0 <= screen_y <= 600:
                    points.append((screen_x, screen_y))

        except Exception as e:
            print(f"Projection error: {e}")

        return points


if __name__ == '__main__':
    """Test model renderer standalone"""
    from PyQt5.QtWidgets import QApplication
    import sys

    app = QApplication(sys.argv)

    # Create test widget
    widget = ModelRenderer()
    widget.setGeometry(100, 100, 1024, 600)
    widget.setWindowTitle("ModelRenderer Test")
    widget.setStyleSheet("background-color: rgba(0,0,0,50);")  # Semi-transparent
    widget.show()

    print("ModelRenderer test running...")
    print("Note: No data will show without cereal connection")

    sys.exit(app.exec_())
