#!/usr/bin/env python3
"""
OnroadView - Driving interface (simple version)
Fullscreen road camera with overlays
"""
from PyQt5.QtWidgets import QWidget, QVBoxLayout
from PyQt5.QtCore import Qt
from msgq.visionipc import VisionStreamType

from openpilot.selfdrive.ui.pyqt5.widgets.camera.vision_camera import VisionCameraWidget
from openpilot.selfdrive.ui.pyqt5.widgets.model_renderer import ModelRenderer


class OnroadView(QWidget):
    """Simple onroad driving view"""

    def __init__(self, cereal_bridge=None, parent=None):
        super().__init__(parent)
        self.cereal_bridge = cereal_bridge
        self._setup_ui()

    def _setup_ui(self):
        """Setup UI - camera + model overlay"""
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

        # TODO Phase 4C: Add corner rear camera overlays
        # TODO Phase 4D: Add HUD elements

        print("✅ OnroadView initialized with camera + model overlay")

    def cleanup(self):
        """Cleanup resources"""
        if hasattr(self, 'camera'):
            self.camera.cleanup()
