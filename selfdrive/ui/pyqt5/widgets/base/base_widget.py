"""
Simplified Base Widget classes to avoid segfault issues.

This is a temporary simplified version to get the application running.
"""

from PyQt5.QtWidgets import QWidget
from PyQt5.QtCore import pyqtSignal
from typing import Optional, Dict, Any

# Import enums only (no complex interfaces to avoid issues)
from src.core.interfaces.ui_interface import UITheme, UIComponentState


class BaseWidget(QWidget):
    """Simplified base widget to avoid initialization issues."""
    
    # Basic signals
    widget_ready = pyqtSignal()
    state_changed = pyqtSignal(str)
    
    def __init__(self, widget_name: str, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.widget_name = widget_name
        self._current_theme = UITheme.DARK
        self._state = UIComponentState.READY
    
    def get_component_name(self) -> str:
        """Get component identifier name."""
        return self.widget_name
    
    def get_component_state(self) -> UIComponentState:
        """Get current component state."""
        return self._state
    
    def set_theme(self, theme: UITheme) -> None:
        """Apply theme to component (simplified)."""
        self._current_theme = theme
    
    def cleanup(self) -> None:
        """Clean up component resources (simplified)."""
        pass
    
    def handle_user_input(self, event_type: str, data: Dict[str, Any]) -> bool:
        """Handle user input events (simplified)."""
        return False
    
    def handle_data_update(self, data: Dict[str, Any]) -> None:
        """Handle data updates (simplified)."""
        pass


class BaseServiceWidget(BaseWidget):
    """Simplified base service widget."""
    
    def __init__(self, widget_name: str, required_services=None, parent: Optional[QWidget] = None):
        super().__init__(widget_name, parent)
        self.required_services = required_services or []


class BaseTimerWidget(BaseWidget):
    """Simplified base timer widget."""
    
    def __init__(self, widget_name: str, parent: Optional[QWidget] = None):
        super().__init__(widget_name, parent)