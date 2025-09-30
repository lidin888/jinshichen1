"""
Base overlay classes for the new architecture.

This module provides base classes specifically for overlay components
that are displayed on top of other content (like onroad overlays).
"""

from abc import abstractmethod
from typing import Optional, Dict, Any, List
import logging
from pathlib import Path

from PyQt5.QtWidgets import QWidget, QVBoxLayout, QLabel
from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5 import uic

from .base_widget import BaseWidget, BaseTimerWidget

logger = logging.getLogger(__name__)


class BaseOverlay(BaseTimerWidget):
    """
    Base class for all overlay components.
    
    Overlays are UI elements that appear on top of other content,
    typically used for onroad displays, popups, and floating elements.
    """
    
    # Additional signals for overlay-specific behavior
    overlay_shown = pyqtSignal()
    overlay_hidden = pyqtSignal()
    overlay_positioned = pyqtSignal(int, int)  # x, y position
    
    def __init__(self, overlay_name: str, update_interval: int = 1000, 
                 ui_file: Optional[str] = None, parent: Optional[QWidget] = None):
        """
        Initialize base overlay.
        
        Args:
            overlay_name: Name of the overlay
            update_interval: Update interval in milliseconds
            ui_file: Optional UI file to load
            parent: Parent widget
        """
        self._ui_file = ui_file
        self._ui_panel: Optional[QWidget] = None
        self._is_visible = False
        self._position = (0, 0)
        
        super().__init__(overlay_name, update_interval, parent)
        
        # Set overlay-specific properties
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
    
    def _initialize_content(self) -> None:
        """Initialize overlay content including UI loading."""
        # Load UI file if specified
        if self._ui_file:
            self._load_ui_file()
        
        # Set up overlay layout
        self._setup_overlay_layout()
        
        # Initialize overlay-specific content
        self._initialize_overlay_content()
    
    def _load_ui_file(self) -> bool:
        """Load UI file for this overlay."""
        try:
            ui_path = Path(self._ui_file)
            
            if ui_path.exists():
                self._ui_panel = uic.loadUi(str(ui_path))
                logger.info(f"Loaded UI for overlay '{self.widget_name}' from: {ui_path}")
                return True
            else:
                logger.warning(f"UI file not found for overlay '{self.widget_name}': {ui_path}")
                return False
                
        except Exception as e:
            logger.error(f"Error loading UI for overlay '{self.widget_name}': {e}")
            return False
    
    def _setup_overlay_layout(self) -> None:
        """Set up the overlay layout."""
        # Clear any existing layout
        if self.layout():
            layout = self.layout()
            while layout.count():
                item = layout.takeAt(0)
                if item.widget():
                    item.widget().deleteLater()
        
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        
        if self._ui_panel:
            layout.addWidget(self._ui_panel)
            self._setup_ui_elements()
        else:
            # Create fallback content
            self._create_fallback_content(layout)
    
    def _create_fallback_content(self, layout: QVBoxLayout) -> None:
        """Create fallback content when UI file is not available."""
        fallback_label = QLabel(f"{self.widget_name}\n(Overlay)")
        fallback_label.setAlignment(Qt.AlignCenter)
        fallback_label.setStyleSheet("""
            QLabel {
                color: #ffffff;
                font-size: 14px;
                font-weight: bold;
                background: rgba(0, 0, 0, 0.7);
                border: 1px solid #ffffff;
                border-radius: 8px;
                padding: 10px;
            }
        """)
        layout.addWidget(fallback_label)
        
        logger.warning(f"Using fallback content for overlay '{self.widget_name}'")
    
    @abstractmethod
    def _initialize_overlay_content(self) -> None:
        """
        Initialize overlay-specific content.
        
        Subclasses must override this to set up their specific overlay content.
        """
        pass
    
    def _setup_ui_elements(self) -> None:
        """Set up references to UI elements. Override in subclasses."""
        pass
    
    # Overlay visibility and positioning
    
    def show_overlay(self) -> None:
        """Show the overlay."""
        if not self._is_visible:
            self.show()
            self._is_visible = True
            self.overlay_shown.emit()
            logger.debug(f"Overlay '{self.widget_name}' shown")
    
    def hide_overlay(self) -> None:
        """Hide the overlay."""
        if self._is_visible:
            self.hide()
            self._is_visible = False
            self.overlay_hidden.emit()
            logger.debug(f"Overlay '{self.widget_name}' hidden")
    
    def toggle_overlay(self) -> None:
        """Toggle overlay visibility."""
        if self._is_visible:
            self.hide_overlay()
        else:
            self.show_overlay()
    
    def set_position(self, x: int, y: int) -> None:
        """Set overlay position."""
        self._position = (x, y)
        self.move(x, y)
        self.overlay_positioned.emit(x, y)
        logger.debug(f"Overlay '{self.widget_name}' positioned at ({x}, {y})")
    
    def get_position(self) -> tuple:
        """Get current overlay position."""
        return self._position
    
    def is_overlay_visible(self) -> bool:
        """Check if overlay is currently visible."""
        return self._is_visible
    
    # Override activation behavior for overlays
    
    def _on_activated(self) -> None:
        """Show overlay and start updates when activated."""
        super()._on_activated()
        self.show_overlay()
    
    def _on_deactivated(self) -> None:
        """Hide overlay and stop updates when deactivated."""
        self.hide_overlay()
        super()._on_deactivated()


class DataOverlay(BaseOverlay):
    """
    Base class for overlays that display data.
    
    Provides additional functionality for data-driven overlays
    like telemetry displays, status indicators, etc.
    """
    
    # Additional signals for data overlays
    data_threshold_exceeded = pyqtSignal(str, float)  # metric, value
    data_warning = pyqtSignal(str)
    
    def __init__(self, overlay_name: str, update_interval: int = 1000,
                 data_source: Optional[str] = None, ui_file: Optional[str] = None,
                 parent: Optional[QWidget] = None):
        """
        Initialize data overlay.
        
        Args:
            overlay_name: Name of the overlay
            update_interval: Update interval in milliseconds
            data_source: Name of the data source
            ui_file: Optional UI file to load
            parent: Parent widget
        """
        self.data_source = data_source
        self._data_thresholds: Dict[str, Dict[str, float]] = {}  # metric -> {warning, critical}
        self._data_formatters: Dict[str, callable] = {}  # metric -> formatter function
        
        super().__init__(overlay_name, update_interval, ui_file, parent)
    
    def _update_content(self) -> None:
        """Update overlay content with latest data."""
        # Get data from service or data source
        data = self._get_data()
        
        if data:
            # Update internal data
            self.update_data(data)
            
            # Check thresholds
            self._check_data_thresholds(data)
            
            # Update display
            self._update_data_display(data)
    
    def _get_data(self) -> Optional[Dict[str, Any]]:
        """Get data for the overlay. Override in subclasses."""
        # Default implementation tries to get data from a registered service
        if self.data_source and self.has_service(self.data_source):
            service = self.get_service(self.data_source)
            if hasattr(service, 'get_data'):
                return service.get_data()
        
        return None
    
    def _check_data_thresholds(self, data: Dict[str, Any]) -> None:
        """Check data against configured thresholds."""
        for metric, value in data.items():
            if metric in self._data_thresholds and isinstance(value, (int, float)):
                thresholds = self._data_thresholds[metric]
                
                if 'critical' in thresholds and value >= thresholds['critical']:
                    self.data_threshold_exceeded.emit(metric, value)
                elif 'warning' in thresholds and value >= thresholds['warning']:
                    self.data_warning.emit(metric)
    
    @abstractmethod
    def _update_data_display(self, data: Dict[str, Any]) -> None:
        """
        Update the visual display with new data.
        
        Subclasses must override this to implement their specific display logic.
        """
        pass
    
    def set_data_threshold(self, metric: str, warning: Optional[float] = None, 
                          critical: Optional[float] = None) -> None:
        """Set warning and critical thresholds for a data metric."""
        if metric not in self._data_thresholds:
            self._data_thresholds[metric] = {}
        
        if warning is not None:
            self._data_thresholds[metric]['warning'] = warning
        
        if critical is not None:
            self._data_thresholds[metric]['critical'] = critical
        
        logger.debug(f"Set thresholds for metric '{metric}': {self._data_thresholds[metric]}")
    
    def set_data_formatter(self, metric: str, formatter: callable) -> None:
        """Set a formatter function for a data metric."""
        self._data_formatters[metric] = formatter
        logger.debug(f"Set formatter for metric '{metric}'")
    
    def format_data_value(self, metric: str, value: Any) -> str:
        """Format a data value using registered formatter or default."""
        if metric in self._data_formatters:
            try:
                return self._data_formatters[metric](value)
            except Exception as e:
                logger.warning(f"Error formatting metric '{metric}': {e}")
        
        # Default formatting
        if isinstance(value, float):
            return f"{value:.2f}"
        else:
            return str(value)


class CameraOverlay(BaseOverlay):
    """
    Base class for camera-based overlays.
    
    Provides additional functionality for overlays that display
    camera feeds or image content.
    """
    
    # Additional signals for camera overlays
    image_loaded = pyqtSignal(str)  # image path
    image_load_failed = pyqtSignal(str)  # error message
    
    def __init__(self, overlay_name: str, update_interval: int = 1000,
                 camera_source: Optional[str] = None, ui_file: Optional[str] = None,
                 parent: Optional[QWidget] = None):
        """
        Initialize camera overlay.
        
        Args:
            overlay_name: Name of the overlay
            update_interval: Update interval in milliseconds
            camera_source: Name of the camera source
            ui_file: Optional UI file to load
            parent: Parent widget
        """
        self.camera_source = camera_source
        self._current_image_path: Optional[str] = None
        self._image_cache: Dict[str, Any] = {}
        
        super().__init__(overlay_name, update_interval, ui_file, parent)
    
    def _update_content(self) -> None:
        """Update overlay with latest camera image."""
        # Get latest image from camera service
        image_path = self._get_current_image()
        
        if image_path and image_path != self._current_image_path:
            self.set_image(image_path)
    
    def _get_current_image(self) -> Optional[str]:
        """Get current image path from camera service. Override in subclasses."""
        if self.camera_source and self.has_service(self.camera_source):
            service = self.get_service(self.camera_source)
            if hasattr(service, 'get_current_image'):
                return service.get_current_image()
        
        return None
    
    def set_image(self, image_path: str) -> None:
        """Set camera image."""
        try:
            self._current_image_path = image_path
            self._load_and_display_image(image_path)
            self.image_loaded.emit(image_path)
            logger.debug(f"Image loaded for overlay '{self.widget_name}': {image_path}")
        
        except Exception as e:
            error_msg = f"Failed to load image: {e}"
            logger.error(f"Overlay '{self.widget_name}': {error_msg}")
            self.image_load_failed.emit(error_msg)
    
    def clear_image(self) -> None:
        """Clear camera image."""
        self._current_image_path = None
        self._clear_image_display()
        logger.debug(f"Image cleared for overlay '{self.widget_name}'")
    
    @abstractmethod
    def _load_and_display_image(self, image_path: str) -> None:
        """Load and display image. Must be implemented by subclasses."""
        pass
    
    @abstractmethod
    def _clear_image_display(self) -> None:
        """Clear image display. Must be implemented by subclasses."""
        pass
    
    def get_current_image_path(self) -> Optional[str]:
        """Get current image path."""
        return self._current_image_path
    
    def cache_image(self, image_path: str, image_data: Any) -> None:
        """Cache image data for performance."""
        self._image_cache[image_path] = image_data
        
        # Limit cache size
        if len(self._image_cache) > 10:
            # Remove oldest entry
            oldest_key = next(iter(self._image_cache))
            del self._image_cache[oldest_key]
    
    def get_cached_image(self, image_path: str) -> Optional[Any]:
        """Get cached image data."""
        return self._image_cache.get(image_path)
    
    def clear_image_cache(self) -> None:
        """Clear image cache."""
        self._image_cache.clear()
        logger.debug(f"Image cache cleared for overlay '{self.widget_name}'")