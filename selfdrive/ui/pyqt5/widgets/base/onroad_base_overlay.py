"""
Base classes for OnroadView overlay components.

This module provides standardized base classes that all overlay components
should inherit from, ensuring consistent behavior and interfaces.
"""

from abc import abstractmethod
from typing import Optional, Dict, Any, List
from pathlib import Path
import logging

from PyQt5.QtWidgets import QWidget, QVBoxLayout, QLabel
from PyQt5.QtCore import Qt, QTimer, pyqtSignal
from PyQt5 import uic

# Local imports

from src.core.config.simple_config import get_config_manager, PanelConfig
from src.core.utils.ui_constants import get_fallback_label_style

logger = logging.getLogger(__name__)


class ComponentError(Exception):
    """Base exception for component errors."""
    pass


class ComponentInitializationError(ComponentError):
    """Raised when component fails to initialize."""
    pass


class BaseOverlay(QWidget):
    """
    Base class for all OnroadView overlay components.
    
    This class provides standardized behavior for:
    - Configuration loading
    - UI file loading with fallback
    - Resource management
    - Update timer management
    - Error handling
    """
    
    # Signals for component communication
    component_ready = pyqtSignal()
    component_error = pyqtSignal(str)
    data_updated = pyqtSignal(dict)
    
    def __init__(self, component_name: str, parent: Optional[QWidget] = None):
        """
        Initialize base overlay component.
        
        Args:
            component_name: Name of the component (used for config lookup)
            parent: Parent widget
        """
        super().__init__(parent)
        
        self.component_name = component_name
        self._config_manager = None
        self._ui_panel: Optional[QWidget] = None
        self._update_timer: Optional[QTimer] = None
        self._is_initialized = False
        self._resources_to_cleanup: List[Any] = []
        
        # Component state
        self._is_updating = False
        self._last_error: Optional[str] = None
        
        # Initialize component
        try:
            self._initialize_component()
        except Exception as e:
            logger.error(f"Failed to initialize component '{component_name}': {e}")
            self.component_error.emit(str(e))
            self._create_error_fallback(str(e))
    
    def _initialize_component(self) -> None:
        """Initialize the component with configuration and UI."""
        # Load configuration
        self._config_manager = get_config_manager()
        
        # Set up UI
        self._load_ui()
        self._setup_layout()
        self._setup_update_timer()
        
        # Call subclass initialization
        self._initialize_specific()
        
        self._is_initialized = True
        self.component_ready.emit()
        
        logger.info(f"Component '{self.component_name}' initialized successfully")
    
    def _load_ui(self) -> bool:
        """
        Load UI file for this component.
        
        Returns:
            True if UI loaded successfully, False otherwise
        """
        try:
            ui_path = self._config_manager.get_ui_file_path(self.component_name)
            
            if ui_path and ui_path.exists():
                self._ui_panel = uic.loadUi(str(ui_path))
                logger.info(f"Loaded UI for '{self.component_name}' from: {ui_path}")
                return True
            else:
                logger.warning(f"UI file not found for '{self.component_name}': {ui_path}")
                return False
                
        except Exception as e:
            logger.error(f"Error loading UI for '{self.component_name}': {e}")
            return False
    
    def _setup_layout(self) -> None:
        """Set up the widget layout."""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        
        if self._ui_panel:
            layout.addWidget(self._ui_panel)
            self._setup_ui_elements()
        else:
            # Create fallback UI
            self._create_fallback_ui(layout)
        
        logger.debug(f"Layout set up for '{self.component_name}'")
    
    def _setup_update_timer(self) -> None:
        """Set up the update timer based on configuration."""
        update_interval = self._config_manager.get_component_update_interval(self.component_name)
        
        self._update_timer = QTimer()
        self._update_timer.timeout.connect(self._handle_update)
        self._update_timer.setInterval(update_interval)
        
        # Register timer for cleanup
        self._resources_to_cleanup.append(self._update_timer)
        
        logger.debug(f"Update timer set up for '{self.component_name}' ({update_interval}ms)")
    
    def _handle_update(self) -> None:
        """Handle update timer timeout with error handling."""
        if not self._is_updating:
            return
            
        try:
            self._update_content()
            self._last_error = None
        except Exception as e:
            error_msg = f"Update error in '{self.component_name}': {e}"
            logger.error(error_msg)
            self._last_error = error_msg
            self.component_error.emit(error_msg)
    
    def _create_fallback_ui(self, layout: QVBoxLayout) -> None:
        """Create fallback UI when main UI fails to load."""
        fallback_label = QLabel(f"{self.component_name}\n(Fallback UI)")
        fallback_label.setAlignment(Qt.AlignCenter)
        fallback_label.setStyleSheet(get_fallback_label_style())
        layout.addWidget(fallback_label)
        
        logger.warning(f"Using fallback UI for '{self.component_name}'")
    
    def _create_error_fallback(self, error_message: str) -> None:
        """Create error display when component fails to initialize."""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        
        error_label = QLabel(f"{self.component_name}\n❌ Error\n{error_message}")
        error_label.setAlignment(Qt.AlignCenter)
        error_label.setStyleSheet("""
            QLabel {
                color: #ff3333;
                font-size: 12px;
                font-weight: bold;
                background: rgba(255, 51, 51, 0.1);
                border: 2px solid #ff3333;
                border-radius: 8px;
                padding: 15px;
            }
        """)
        layout.addWidget(error_label)
        
        logger.error(f"Error fallback created for '{self.component_name}': {error_message}")
    
    # Abstract methods that subclasses must implement
    
    @abstractmethod
    def _initialize_specific(self) -> None:
        """
        Initialize component-specific functionality.
        
        This method is called after basic initialization is complete.
        Subclasses should override this to set up their specific UI elements
        and behavior.
        """
        pass
    
    @abstractmethod
    def _setup_ui_elements(self) -> None:
        """
        Set up references to UI elements.
        
        This method is called when UI is loaded successfully.
        Subclasses should override this to get references to their specific
        UI elements from the loaded UI file.
        """
        pass
    
    @abstractmethod
    def _update_content(self) -> None:
        """
        Update component content.
        
        This method is called by the update timer.
        Subclasses should override this to implement their update logic.
        """
        pass
    
    # Public interface methods
    
    def start_updates(self) -> None:
        """Start component updates."""
        if not self._is_initialized:
            logger.warning(f"Cannot start updates for uninitialized component '{self.component_name}'")
            return
            
        if self._update_timer and not self._is_updating:
            self._is_updating = True
            self._update_timer.start()
            logger.info(f"Started updates for '{self.component_name}'")
    
    def stop_updates(self) -> None:
        """Stop component updates."""
        if self._update_timer and self._is_updating:
            self._update_timer.stop()
            self._is_updating = False
            logger.info(f"Stopped updates for '{self.component_name}'")
    
    def cleanup_resources(self) -> None:
        """Clean up component resources."""
        logger.info(f"Cleaning up resources for '{self.component_name}'")
        
        # Stop updates
        self.stop_updates()
        
        # Clean up registered resources
        for resource in self._resources_to_cleanup:
            try:
                if hasattr(resource, 'stop'):
                    resource.stop()
                if hasattr(resource, 'deleteLater'):
                    resource.deleteLater()
            except Exception as e:
                logger.warning(f"Error cleaning up resource: {e}")
        
        self._resources_to_cleanup.clear()
        
        # Call subclass cleanup
        try:
            self._cleanup_specific()
        except Exception as e:
            logger.error(f"Error in specific cleanup for '{self.component_name}': {e}")
    
    def _cleanup_specific(self) -> None:
        """
        Component-specific cleanup.
        
        Subclasses can override this to perform additional cleanup.
        """
        pass
    
    def is_initialized(self) -> bool:
        """Check if component is properly initialized."""
        return self._is_initialized
    
    def is_updating(self) -> bool:
        """Check if component is currently updating."""
        return self._is_updating
    
    def get_last_error(self) -> Optional[str]:
        """Get last error message."""
        return self._last_error
    
    def get_component_name(self) -> str:
        """Get component name."""
        return self.component_name
    
    def get_update_interval(self) -> int:
        """Get current update interval in milliseconds."""
        if self._update_timer:
            return self._update_timer.interval()
        return 0
    
    def set_update_interval(self, interval_ms: int) -> None:
        """Set update interval in milliseconds."""
        if self._update_timer:
            was_running = self._update_timer.isActive()
            if was_running:
                self._update_timer.stop()
            
            self._update_timer.setInterval(interval_ms)
            
            if was_running:
                self._update_timer.start()
                
            logger.debug(f"Update interval for '{self.component_name}' changed to {interval_ms}ms")
    
    def get_configuration_value(self, key: str, default: Any = None) -> Any:
        """Get configuration value for this component."""
        return self._config_manager.get_advanced_config(
            self.component_name.lower(), 
            key, 
            default
        )
    
    def register_resource(self, resource: Any) -> None:
        """Register a resource for automatic cleanup."""
        self._resources_to_cleanup.append(resource)


class DataOverlay(BaseOverlay):
    """
    Base class for overlays that display data (speed, stats, etc.).
    
    Provides additional functionality for data-driven components.
    """
    
    def __init__(self, component_name: str, data_source: Optional[str] = None, parent: Optional[QWidget] = None):
        """
        Initialize data overlay.
        
        Args:
            component_name: Name of the component
            data_source: Name of the data source (for file-based data)
            parent: Parent widget
        """
        self.data_source = data_source
        self._current_data: Dict[str, Any] = {}
        
        super().__init__(component_name, parent)
    
    def get_data_file_path(self) -> Optional[Path]:
        """Get path to data file for this component."""
        if self.data_source:
            return self._config_manager.get_data_file_path(self.data_source)
        return None
    
    def update_data(self, data: Dict[str, Any]) -> None:
        """Update component data."""
        self._current_data.update(data)
        self.data_updated.emit(self._current_data)
    
    def get_current_data(self) -> Dict[str, Any]:
        """Get current component data."""
        return self._current_data.copy()


class CameraOverlay(BaseOverlay):
    """
    Base class for camera-based overlays.
    
    Provides additional functionality for camera feeds and image display.
    """
    
    def __init__(self, component_name: str, perspective_type: str = "Generic Perspective", parent: Optional[QWidget] = None):
        """
        Initialize camera overlay.
        
        Args:
            component_name: Name of the component
            perspective_type: Type of perspective (for display purposes)
            parent: Parent widget
        """
        self.perspective_type = perspective_type
        self._current_image_path: Optional[str] = None
        
        super().__init__(component_name, parent)
    
    def set_image(self, image_path: str) -> None:
        """Set camera image."""
        self._current_image_path = image_path
        self._load_image(image_path)
    
    def clear_image(self) -> None:
        """Clear camera image."""
        self._current_image_path = None
        self._clear_image_display()
    
    def get_current_image_path(self) -> Optional[str]:
        """Get current image path."""
        return self._current_image_path
    
    @abstractmethod
    def _load_image(self, image_path: str) -> None:
        """Load and display image. Must be implemented by subclasses."""
        pass
    
    @abstractmethod
    def _clear_image_display(self) -> None:
        """Clear image display. Must be implemented by subclasses."""
        pass