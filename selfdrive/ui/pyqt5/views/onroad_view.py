#!/usr/bin/env python3
"""
OnroadView - Driving interface (simple version)
Fullscreen road camera with overlays
"""
from PyQt5.QtWidgets import QWidget, QVBoxLayout
from PyQt5.QtCore import Qt
from msgq.visionipc import VisionStreamType

from openpilot.selfdrive.ui.pyqt5.widgets.camera.vision_camera import VisionCameraWidget


class OnroadView(QWidget):
    """Simple onroad driving view"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._setup_ui()

    def _setup_ui(self):
        """Setup UI - just camera for now"""
        # Main layout
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Road camera (fullscreen)
        self.camera = VisionCameraWidget(VisionStreamType.VISION_STREAM_ROAD)
        layout.addWidget(self.camera)

        # TODO Phase 4B: Add model overlay on top
        # TODO Phase 4C: Add corner rear camera overlays
        # TODO Phase 4D: Add HUD elements

        print("✅ OnroadView initialized with road camera")

    def cleanup(self):
        """Cleanup resources"""
        if hasattr(self, 'camera'):
            self.camera.cleanup()
