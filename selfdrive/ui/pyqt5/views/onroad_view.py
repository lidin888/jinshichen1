#!/usr/bin/env python3
"""
OnroadView - Driving interface (simple version)
Fullscreen road camera with overlays
"""
from typing import Optional

from PyQt5.QtWidgets import QWidget, QVBoxLayout
from PyQt5.QtCore import pyqtSlot
from msgq.visionipc import VisionStreamType

from openpilot.selfdrive.ui.pyqt5.widgets.camera.vision_camera import VisionCameraWidget
from openpilot.selfdrive.ui.pyqt5.widgets.camera.camera_overlay import CameraOverlay, OverlayPosition
from openpilot.selfdrive.ui.pyqt5.widgets.model_renderer import ModelRenderer
from openpilot.selfdrive.ui.pyqt5.widgets.hud_renderer import HudRenderer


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

        # Blind-spot camera overlay (switches feeds based on blinkers)
        overlay_positions = {
            'left': OverlayPosition(10, 10),
            'right': OverlayPosition(1024 - 250 - 10, 10),
        }
        overlay_streams = {
            'left': VisionStreamType.VISION_STREAM_REAR_LEFT,
            'right': VisionStreamType.VISION_STREAM_REAR_RIGHT,
        }
        self.camera_overlay = CameraOverlay(overlay_streams, overlay_positions, parent=self)
        self.camera_overlay.raise_()

        # HUD overlay (speed, cruise, alerts)
        self.hud_renderer = HudRenderer(self)
        self.hud_renderer.setGeometry(0, 0, 1024, 600)
        self.hud_renderer.raise_()  # On top of everything

        # Connect to cereal bridge
        if self.cereal_bridge:
            # Model renderer
            self.cereal_bridge.model_updated.connect(
                self.model_renderer.on_model_updated
            )
            self.cereal_bridge.calibration_updated.connect(
                self.model_renderer.on_calibration_updated
            )
            self.cereal_bridge.radar_updated.connect(
                self.model_renderer.on_radar_updated
            )
            # HUD renderer
            self.cereal_bridge.car_state_updated.connect(
                self.hud_renderer.on_car_state_updated
            )
            self.cereal_bridge.controls_updated.connect(
                self.hud_renderer.on_controls_updated
            )
            # Blinker control for blind-spot overlay
            self.cereal_bridge.car_state_updated.connect(
                self._on_car_state_updated
            )

        print("✅ OnroadView initialized with all overlays")

    @pyqtSlot(object)
    def _on_car_state_updated(self, car_state):
        """Handle car state updates (blinker control)"""
        try:
            # Show/hide rear cameras based on blinkers
            left_on = getattr(car_state, 'leftBlinker', False)
            right_on = getattr(car_state, 'rightBlinker', False)

            target_side: Optional[str]
            if left_on and not right_on:
                target_side = 'left'
            elif right_on and not left_on:
                target_side = 'right'
            elif left_on and right_on:
                # Hazard lights: keep showing the previously active side, defaulting to right.
                target_side = self.camera_overlay.active_side or 'right'
            else:
                target_side = None

            self.camera_overlay.set_active_side(target_side)

        except Exception as e:
            print(f"⚠️  Blinker control error: {e}")

    def cleanup(self):
        """Cleanup resources"""
        if hasattr(self, 'camera'):
            self.camera.cleanup()
        if hasattr(self, 'camera_overlay'):
            self.camera_overlay.cleanup()
