#!/usr/bin/env python3
"""
Rear Camera Overlay Widget
Picture-in-picture display for rear left/right cameras triggered by turn signals
"""

from msgq.visionipc import VisionStreamType
from openpilot.selfdrive.ui.onroad.cameraview import CameraView


class RearCameraOverlay(CameraView):
    """
    Picture-in-picture overlay for rear cameras
    Inherits from CameraView for stream rendering
    """
    def __init__(self, side: str):
        """
        Initialize rear camera overlay

        Args:
            side: 'left' or 'right'
        """
        self.side = side
        stream_type = (VisionStreamType.VISION_STREAM_REAR_LEFT if side == "left"
                       else VisionStreamType.VISION_STREAM_REAR_RIGHT)

        # Initialize base CameraView with rearcamerad stream
        super().__init__("rearcamerad", stream_type)

        self.visible = False

    def update_visibility(self, blinker_active: bool):
        """
        Update overlay visibility based on blinker state

        Args:
            blinker_active: True if corresponding turn signal is active
        """
        self.visible = blinker_active

    def render(self, rect):
        """
        Render overlay at specified position if visible

        Args:
            rect: pyray Rectangle for overlay position
        """
        if not self.visible:
            return

        # Render camera view using parent class implementation
        self._render(rect)