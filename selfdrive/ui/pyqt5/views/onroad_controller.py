#!/usr/bin/env python3
"""
Onroad Controller - Business logic for driving interface
Adapted from nagasware MVC pattern with cereal integration
"""
from PyQt5.QtCore import QObject, pyqtSignal
from openpilot.common.params import Params


class OnroadController(QObject):
    """Business logic for onroad driving view"""

    # Signals
    panel_content_changed = pyqtSignal(str, str)  # panel, content
    vehicle_state_updated = pyqtSignal(dict)

    def __init__(self, parent=None):
        super().__init__(parent)

        # Params for persistent settings
        self.params = Params()

        # Panel state
        self.panel_states = {"left": "none", "right": "none"}
        self.available_content = [
            "rear_camera_left", "rear_camera_right",
            "trip_stats", "vehicle_speed", "none"
        ]

        # Load saved panel config
        self._load_panel_config()

    def _load_panel_config(self):
        """Load panel configuration from Params"""
        left = self.params.get("PyQt5PanelLeft", encoding='utf8')
        right = self.params.get("PyQt5PanelRight", encoding='utf8')

        if left and left in self.available_content:
            self.panel_states["left"] = left
        if right and right in self.available_content:
            self.panel_states["right"] = right

    def set_panel_content(self, panel: str, content: str):
        """Set panel content and persist to Params"""
        if panel not in ["left", "right"]:
            return

        if content not in self.available_content:
            return

        # Update state
        self.panel_states[panel] = content

        # Persist to Params
        param_key = f"PyQt5Panel{panel.capitalize()}"
        self.params.put(param_key, content)

        # Emit signal
        self.panel_content_changed.emit(panel, content)

    def cycle_panel_content(self, panel: str, direction: int = 1):
        """Cycle through available content"""
        current = self.panel_states[panel]
        current_idx = self.available_content.index(current)

        # Find next valid content
        other_panel = "right" if panel == "left" else "left"
        num_types = len(self.available_content)

        for i in range(num_types):
            next_idx = (current_idx + direction * (i + 1)) % num_types
            next_content = self.available_content[next_idx]

            # Check not duplicate (unless "none")
            if next_content == "none" or self.panel_states[other_panel] != next_content:
                self.set_panel_content(panel, next_content)
                break

    def swap_panel_contents(self):
        """Swap left and right panel contents"""
        left = self.panel_states["left"]
        right = self.panel_states["right"]

        self.set_panel_content("left", right)
        self.set_panel_content("right", left)