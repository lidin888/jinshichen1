#!/usr/bin/env python3
"""
OnroadView - Driving interface (simple version)
Fullscreen road camera with overlays
"""
from PyQt5.QtWidgets import QWidget, QVBoxLayout
from PyQt5.QtCore import Qt, pyqtSlot
from msgq.visionipc import VisionStreamType

from openpilot.selfdrive.ui.pyqt5.widgets.camera.vision_camera import VisionCameraWidget
from openpilot.selfdrive.ui.pyqt5.widgets.camera.rear_camera_overlay import RearCameraOverlay
from openpilot.selfdrive.ui.pyqt5.widgets.model_renderer import ModelRenderer


class OnroadView(QWidget):
    """Simple onroad driving view"""

    def __init__(self, cereal_bridge=None, parent=None):
        super().__init__(parent)
        self.cereal_bridge = cereal_bridge
        self._setup_ui()

    def _setup_ui(self):
        """Setup UI - camera + model overlay + corner cameras"""
        # Main layout
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Road camera (fullscreen)
        self.camera = VisionCameraWidget(VisionStreamType.VISION_STREAM_ROAD)
        layout.addWidget(self.camera)

        # Model overlay (stacked on top of camera)
        self.model_renderer = ModelRenderer(self)
        self.model_renderer.setGeometry(0, 0, 1024, 600)
        self.model_renderer.raise_()  # Bring to front

        # Corner rear camera overlays (blinker-triggered)
        self.rear_left_overlay = RearCameraOverlay(
            VisionStreamType.VISION_STREAM_REAR_LEFT,
            position='left',
            parent=self
        )
        self.rear_left_overlay.setGeometry(10, 10, 250, 150)  # Top-left corner

        self.rear_right_overlay = RearCameraOverlay(
            VisionStreamType.VISION_STREAM_REAR_RIGHT,
            position='right',
            parent=self
        )
        self.rear_right_overlay.setGeometry(764, 10, 250, 150)  # Top-right corner
        # (1024 - 250 - 10 = 764)

        # Bring overlays to front
        self.rear_left_overlay.raise_()
        self.rear_right_overlay.raise_()

        # Connect to cereal bridge
        if self.cereal_bridge:
            self.cereal_bridge.model_updated.connect(
                self.model_renderer.on_model_updated
            )
            self.cereal_bridge.calibration_updated.connect(
                self.model_renderer.on_calibration_updated
            )
            self.cereal_bridge.radar_updated.connect(
                self.model_renderer.on_radar_updated
            )
            # Connect blinker signals
            self.cereal_bridge.car_state_updated.connect(
                self._on_car_state_updated
            )

        # TODO Phase 4D: Add HUD elements

        print("✅ OnroadView initialized with camera + model + corner cameras")

    @pyqtSlot(object)
    def _on_car_state_updated(self, car_state):
        """Handle car state updates (blinker control)"""
        try:
            # Show/hide rear cameras based on blinkers
            if hasattr(car_state, 'leftBlinker'):
                if car_state.leftBlinker:
                    self.rear_left_overlay.show()
                else:
                    self.rear_left_overlay.hide()

            if hasattr(car_state, 'rightBlinker'):
                if car_state.rightBlinker:
                    self.rear_right_overlay.show()
                else:
                    self.rear_right_overlay.hide()

        except Exception as e:
            print(f"⚠️  Blinker control error: {e}")

    def cleanup(self):
        """Cleanup resources"""
        if hasattr(self, 'camera'):
            self.camera.cleanup()
        if hasattr(self, 'rear_left_overlay'):
            self.rear_left_overlay.cleanup()
        if hasattr(self, 'rear_right_overlay'):
            self.rear_right_overlay.cleanup()
