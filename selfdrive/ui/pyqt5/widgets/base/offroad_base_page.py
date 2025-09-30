"""
Base classes for OffroadView pages.

This module provides standardized base classes that all offroad pages
should inherit from, ensuring consistent behavior, styling, and configuration
management across the entire offroad UI system.
"""

from abc import abstractmethod
from typing import Optional, Dict, Any, List, Callable
from pathlib import Path
import logging

from PyQt5.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QFrame, 
                             QPushButton, QButtonGroup, QScrollArea, QSpacerItem, QSizePolicy)
from PyQt5.QtCore import Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QFont

# Local imports

from src.core.config.simple_config import get_config_manager, OffroadPageConfig
from src.core.utils.ui_constants import (
    COLORS, TYPOGRAPHY, LAYOUT, SCROLLBAR_STYLE,
    get_base_widget_style, get_section_widget_style, get_error_label_style,
    get_section_title_style, get_info_label_style, get_info_value_style,
    get_button_group_style
)

logger = logging.getLogger(__name__)


class OffroadPageError(Exception):
    """Base exception for offroad page errors."""
    pass


class BaseOffroadPage(QWidget):
    """
    Base class for all offroad settings pages.
    
    Provides standardized behavior for:
    - Configuration loading and validation
    - Consistent automotive styling and layout
    - Language support and theme management
    - Update timer management
    - Resource cleanup
    """
    
    # Signals for page communication
    page_ready = pyqtSignal()
    page_error = pyqtSignal(str)
    content_updated = pyqtSignal(dict)
    language_changed = pyqtSignal(str)
    
    # Constants are now imported from ui_constants module
    
    def __init__(self, page_name: str, parent: Optional[QWidget] = None):
        """
        Initialize base offroad page.
        
        Args:
            page_name: Name of the page (used for config lookup)
            parent: Parent widget
        """
        super().__init__(parent)
        
        self.page_name = page_name
        self._config_manager = None
        self._page_config: Optional[OffroadPageConfig] = None
        self._update_timer: Optional[QTimer] = None
        self._is_initialized = False
        self._resources_to_cleanup: List[Any] = []
        
        # Page state
        self._is_updating = False
        self._last_error: Optional[str] = None
        self._current_language = "English"
        
        # Initialize page
        try:
            self._initialize_page()
        except Exception as e:
            logger.error(f"Failed to initialize offroad page '{page_name}': {e}")
            self.page_error.emit(str(e))
            self._create_error_fallback(str(e))
    
    def _initialize_page(self) -> None:
        """Initialize the page with configuration and styling."""
        # Load configuration
        self._config_manager = get_config_manager()
        self._page_config = self._config_manager.get_offroad_page_config(self.page_name)
        
        if not self._page_config:
            raise OffroadPageError(f"No configuration found for page '{self.page_name}'")
        
        if not self._page_config.enabled:
            raise OffroadPageError(f"Page '{self.page_name}' is disabled in configuration")
        
        # Set up styling and layout
        self._apply_base_styling()
        self._setup_base_layout()
        self._setup_update_timer()
        
        # Call subclass initialization
        self._initialize_page_content()
        
        self._is_initialized = True
        self.page_ready.emit()
        
        logger.info(f"Offroad page '{self.page_name}' initialized successfully")
    
    def _apply_base_styling(self) -> None:
        """Apply consistent base styling."""
        self.setStyleSheet(get_base_widget_style())
    
    def _setup_base_layout(self) -> None:
        """Create consistent base layout structure."""
        # Main layout with proper spacing
        self.main_layout = QVBoxLayout(self)
        self.main_layout.setContentsMargins(0, 0, 0, 0)
        self.main_layout.setSpacing(0)
        
        # Scrollable content area
        self._create_content_area()
    
    def _create_content_area(self) -> None:
        """Create scrollable content area for page content."""
        # Scroll area for content
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.scroll_area.setStyleSheet(SCROLLBAR_STYLE)
        
        # Content widget inside scroll area
        self.content_widget = QWidget()
        self.content_layout = QVBoxLayout(self.content_widget)
        self.content_layout.setContentsMargins(25, 25, 25, 25)
        self.content_layout.setSpacing(LAYOUT['section_spacing'])
        
        # Add stretch at the bottom
        self.content_layout.addStretch()
        
        self.scroll_area.setWidget(self.content_widget)
        self.main_layout.addWidget(self.scroll_area)
    
    def _setup_update_timer(self) -> None:
        """Set up the update timer based on page configuration."""
        if not self._page_config:
            return
            
        update_interval = self._page_config.update_interval
        
        self._update_timer = QTimer()
        self._update_timer.timeout.connect(self._handle_update)
        self._update_timer.setInterval(update_interval)
        
        # Register timer for cleanup
        self._resources_to_cleanup.append(self._update_timer)
        
        logger.debug(f"Update timer set up for page '{self.page_name}' ({update_interval}ms)")
    
    def _handle_update(self) -> None:
        """Handle update timer timeout with error handling."""
        if not self._is_updating:
            return
            
        try:
            self._update_page_content()
            self._last_error = None
        except Exception as e:
            error_msg = f"Update error in page '{self.page_name}': {e}"
            logger.error(error_msg)
            self._last_error = error_msg
            self.page_error.emit(error_msg)
    
    def _create_error_fallback(self, error_message: str) -> None:
        """Create error display when page fails to initialize."""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        
        error_label = QLabel(f"{self.page_name.title()} Page\n❌ Error\n{error_message}")
        error_label.setAlignment(Qt.AlignCenter)
        error_label.setStyleSheet(get_error_label_style())
        layout.addWidget(error_label)
        
        logger.error(f"Error fallback created for page '{self.page_name}': {error_message}")
    
    # Abstract methods that subclasses must implement
    
    @abstractmethod
    def _initialize_page_content(self) -> None:
        """
        Initialize page-specific content.
        
        This method is called after basic page setup is complete.
        Subclasses should override this to set up their specific content.
        """
        pass
    
    @abstractmethod
    def _update_page_content(self) -> None:
        """
        Update page content.
        
        This method is called by the update timer.
        Subclasses should override this to implement their update logic.
        """
        pass
    
    # Helper methods for common UI patterns
    
    def add_section(self, title: str, items: Optional[List[QWidget]] = None) -> tuple:
        """
        Add a consistent section to the page.
        
        Args:
            title: Section title
            items: List of widgets to add to section
            
        Returns:
            Tuple of (section_widget, section_layout)
        """
        # Remove the stretch before adding new content
        self.content_layout.takeAt(self.content_layout.count() - 1)
        
        # Section container - minimalist flat design
        section_widget = QWidget()
        section_widget.setStyleSheet(get_section_widget_style())
        
        section_layout = QVBoxLayout(section_widget)
        section_layout.setContentsMargins(LAYOUT['card_padding'], 
                                        LAYOUT['card_padding'],
                                        LAYOUT['card_padding'], 
                                        LAYOUT['card_padding'])
        section_layout.setSpacing(LAYOUT['item_spacing'])
        
        # Section title - minimalist
        title_label = QLabel(title)
        title_label.setStyleSheet(get_section_title_style())
        section_layout.addWidget(title_label)
        
        # Add items if provided
        if items:
            for item in items:
                section_layout.addWidget(item)
                
        self.content_layout.addWidget(section_widget)
        
        # Re-add stretch at the bottom
        self.content_layout.addStretch()
        
        return section_widget, section_layout
    
    def create_info_item(self, label: str, value: str, description: str = "") -> QWidget:
        """Create minimal info display item."""
        item_widget = QWidget()
        item_layout = QHBoxLayout(item_widget)
        item_layout.setContentsMargins(0, 8, 0, 8)
        item_layout.setSpacing(15)
        
        # Left side - label
        label_widget = QLabel(label)
        label_widget.setStyleSheet(get_info_label_style())
        item_layout.addWidget(label_widget)
        
        # Spacer
        item_layout.addStretch()
        
        # Right side - value
        value_widget = QLabel(value)
        value_widget.setStyleSheet(get_info_value_style())
        value_widget.setAlignment(Qt.AlignRight)
        item_layout.addWidget(value_widget)
        
        return item_widget
    
    def create_button_group(self, options: List[str], default_index: int = 0, 
                           callback: Optional[Callable] = None) -> tuple:
        """Create compact inline button group."""
        button_widget = QWidget()
        button_layout = QHBoxLayout(button_widget)
        button_layout.setContentsMargins(0, 0, 0, 0)
        button_layout.setSpacing(4)
        
        button_group = QButtonGroup()
        button_group.setExclusive(True)
        
        for i, option in enumerate(options):
            button = QPushButton(option)
            button.setCheckable(True)
            button.setChecked(i == default_index)
            button.setFixedHeight(42)
            button.setStyleSheet(get_button_group_style())
            
            button_group.addButton(button, i)
            button_layout.addWidget(button)
            
        # Connect callback if provided
        if callback:
            button_group.buttonClicked.connect(callback)
            
        return button_widget, button_group
    
    def create_setting_with_buttons(self, label: str, options: List[str], 
                                   default_index: int = 0, 
                                   callback: Optional[Callable] = None) -> tuple:
        """Create setting item with inline button group."""
        item_widget = QWidget()
        item_layout = QHBoxLayout(item_widget)
        item_layout.setContentsMargins(0, 8, 0, 8)
        item_layout.setSpacing(15)
        
        # Left side - label
        label_widget = QLabel(label)
        label_widget.setStyleSheet(get_info_label_style())
        item_layout.addWidget(label_widget)
        
        # Spacer
        item_layout.addStretch()
        
        # Right side - button group
        button_widget, button_group = self.create_button_group(options, default_index, callback)
        item_layout.addWidget(button_widget)
        
        return item_widget, button_group
    
    # Public interface methods
    
    def start_updates(self) -> None:
        """Start page updates."""
        if not self._is_initialized:
            logger.warning(f"Cannot start updates for uninitialized page '{self.page_name}'")
            return
            
        if self._update_timer and not self._is_updating:
            self._is_updating = True
            self._update_timer.start()
            logger.info(f"Started updates for page '{self.page_name}'")
    
    def stop_updates(self) -> None:
        """Stop page updates."""
        if self._update_timer and self._is_updating:
            self._update_timer.stop()
            self._is_updating = False
            logger.info(f"Stopped updates for page '{self.page_name}'")
    
    def cleanup_resources(self) -> None:
        """Clean up page resources."""
        logger.info(f"Cleaning up resources for page '{self.page_name}'")
        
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
            self._cleanup_page_specific()
        except Exception as e:
            logger.error(f"Error in specific cleanup for page '{self.page_name}': {e}")
    
    def _cleanup_page_specific(self) -> None:
        """
        Page-specific cleanup.
        
        Subclasses can override this to perform additional cleanup.
        """
        pass
    
    def set_language(self, language: str) -> None:
        """Set page language and refresh content."""
        if language in self._config_manager.get_available_languages():
            self._current_language = language
            self.language_changed.emit(language)
            # Subclasses should override _on_language_changed to refresh content
            self._on_language_changed(language)
    
    def _on_language_changed(self, language: str) -> None:
        """Handle language change. Subclasses should override this."""
        pass
    
    # Getters
    
    def is_initialized(self) -> bool:
        """Check if page is properly initialized."""
        return self._is_initialized
    
    def is_updating(self) -> bool:
        """Check if page is currently updating."""
        return self._is_updating
    
    def get_last_error(self) -> Optional[str]:
        """Get last error message."""
        return self._last_error
    
    def get_page_name(self) -> str:
        """Get page name."""
        return self.page_name
    
    def get_page_config(self) -> Optional[OffroadPageConfig]:
        """Get page configuration."""
        return self._page_config
    
    def get_current_language(self) -> str:
        """Get current language."""
        return self._current_language
    
    def register_resource(self, resource: Any) -> None:
        """Register a resource for automatic cleanup."""
        self._resources_to_cleanup.append(resource)