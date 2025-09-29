#!/usr/bin/env python3
"""
Rear Camera Overlay Widget - FIXED VERSION
Incorporates high-priority fixes:
- Proper CameraView inheritance and usage
- Placeholder color for disconnected state
- Composition pattern instead of direct _render() call
"""

import pyray as rl
from msgq.visionipc import VisionStreamType
from openpilot.selfdrive.ui.onroad.cameraview import CameraView
from openpilot.selfdrive.ui.ui_state import UIStatus
from openpilot.system.ui.widgets import Widget


# Border colors from augmented_road_view.py
BORDER_COLORS = {
    UIStatus.DISENGAGED: rl.Color(0x17, 0x33, 0x49, 0xC8),
    UIStatus.OVERRIDE: rl.Color(0x91, 0x9B, 0x95, 0xF1),
    UIStatus.ENGAGED: rl.Color(0x17, 0x86, 0x44, 0xF1),
}


class RearCameraOverlay(Widget):
    """
    Picture-in-picture overlay for rear cameras
    CRITICAL FIX #7: Use composition instead of problematic inheritance
    """

    def __init__(self, side: str):
        """
        Initialize rear camera overlay

        Args:
            side: 'left' or 'right'
        """
        super().__init__()
        self.side = side

        stream_type = (VisionStreamType.VISION_STREAM_REAR_LEFT if side == "left"
                       else VisionStreamType.VISION_STREAM_REAR_RIGHT)

        # Composition: CameraView manages its own connection/rendering
        self.camera_view = CameraView("rearcamerad", stream_type)

        # CRITICAL FIX #8: Set placeholder color for when camera disconnected
        placeholder_color = rl.Color(50, 50, 50, 255)  # Dark gray
        self.camera_view._set_placeholder_color(placeholder_color)

        self.visible = False

    def update_visibility(self, blinker_active: bool):
        """
        Update overlay visibility based on blinker state

        Args:
            blinker_active: True if corresponding turn signal is active
        """
        self.visible = blinker_active

    def _render(self, rect: rl.Rectangle):
        """
        Render overlay at specified position if visible

        Args:
            rect: pyray Rectangle for overlay position
        """
        if not self.visible:
            return

        # CRITICAL FIX #7: Delegate to composed CameraView
        # This properly handles connection retry, stream switching, etc.
        self.camera_view._render(rect)