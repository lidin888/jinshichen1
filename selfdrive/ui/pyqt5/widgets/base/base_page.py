"""
Base page classes for the new architecture.

This module provides base classes for page components,
particularly for offroad settings pages and navigation pages.
"""

from abc import abstractmethod
from typing import Optional, Dict, Any, List, Callable
import logging

from PyQt5.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QFrame, 
                             QPushButton, QButtonGroup, QScrollArea, QSpacerItem, QSizePolicy)
from PyQt5.QtCore import Qt, pyqtSignal

from .base_widget import BaseTimerWidget, BaseServiceWidget

logger = logging.getLogger(__name__)


class BasePage(BaseServiceWidget):
    """
    Base class for all page components.
    
    Pages are full-screen or major UI sections like settings pages,
    navigation pages, etc. They typically contain multiple widgets
    and manage their own state and services.
    """
    
    # Additional signals for page behavior
    page_loaded = pyqtSignal()
    page_unloaded = pyqtSignal()
    page_refreshed = pyqtSignal()
    navigation_requested = pyqtSignal(str)  # target page name
    
    def __init__(self, page_name: str, required_services: List[str] = None, 
                 parent: Optional[QWidget] = None):
        """
        Initialize base page.
        
        Args:
            page_name: Name of the page
            required_services: List of required service names
            parent: Parent widget
        """
        self._page_config: Optional[Dict[str, Any]] = None
        self._content_widgets: List[QWidget] = []
        self._is_loaded = False
        
        super().__init__(page_name, required_services, parent)
    
    def _initialize_content(self) -> None:
        """Initialize page content including layout and services."""
        # Load page configuration
        self._load_page_config()
        
        # Set up page layout
        self._setup_page_layout()
        
        # Initialize page-specific content
        self._initialize_page_content()
    
    def _load_page_config(self) -> None:
        """Load page configuration. Override in subclasses."""
        # Default implementation - subclasses should override to load specific config
        self._page_config = {
            'title': self.widget_name.replace('_', ' ').title(),
            'scrollable': True,
            'show_header': True,
            'padding': 20
        }
    
    def _setup_page_layout(self) -> None:
        """Set up the page layout structure."""
        # Main layout
        self.main_layout = QVBoxLayout(self)
        self.main_layout.setContentsMargins(0, 0, 0, 0)
        self.main_layout.setSpacing(0)
        
        # Header section (optional)
        if self._page_config.get('show_header', True):
            self._create_header()
        
        # Content area
        self._create_content_area()
    
    def _create_header(self) -> None:
        """Create page header with title."""
        header_widget = QWidget()
        header_widget.setFixedHeight(80)
        header_widget.setStyleSheet("""
            QWidget {
                background: rgba(0, 0, 0, 0.8);
                border-bottom: 2px solid #333333;
            }
        """)
        
        header_layout = QHBoxLayout(header_widget)
        header_layout.setContentsMargins(30, 20, 30, 20)
        
        # Page title
        title_label = QLabel(self._page_config.get('title', self.widget_name))
        title_label.setStyleSheet("""
            QLabel {
                color: #ffffff;
                font-size: 24px;
                font-weight: bold;
                background: transparent;
                border: none;
            }
        """)
        header_layout.addWidget(title_label)
        
        # Stretch to push any additional header content to the right
        header_layout.addStretch()
        
        # Add header actions if needed
        self._create_header_actions(header_layout)
        
        self.main_layout.addWidget(header_widget)
    
    def _create_header_actions(self, header_layout: QHBoxLayout) -> None:
        """Create header actions. Override in subclasses."""
        pass
    
    def _create_content_area(self) -> None:
        """Create scrollable content area for page content."""
        if self._page_config.get('scrollable', True):
            # Scrollable content
            self.scroll_area = QScrollArea()
            self.scroll_area.setWidgetResizable(True)
            self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            self.scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
            self.scroll_area.setStyleSheet("""
                QScrollArea {
                    background: transparent;
                    border: none;
                }
                QScrollBar:vertical {
                    background: rgba(255, 255, 255, 0.1);
                    width: 12px;
                    border-radius: 6px;
                }
                QScrollBar::handle:vertical {
                    background: rgba(255, 255, 255, 0.3);
                    border-radius: 6px;
                    min-height: 20px;
                }
                QScrollBar::handle:vertical:hover {
                    background: rgba(255, 255, 255, 0.5);
                }
            """)
            
            # Content widget inside scroll area
            self.content_widget = QWidget()
            self.content_layout = QVBoxLayout(self.content_widget)
            
            padding = self._page_config.get('padding', 20)
            self.content_layout.setContentsMargins(padding, padding, padding, padding)
            self.content_layout.setSpacing(20)
            
            # Add stretch at the bottom
            self.content_layout.addStretch()
            
            self.scroll_area.setWidget(self.content_widget)
            self.main_layout.addWidget(self.scroll_area)
        
        else:
            # Non-scrollable content
            self.content_widget = QWidget()
            self.content_layout = QVBoxLayout(self.content_widget)
            
            padding = self._page_config.get('padding', 20)
            self.content_layout.setContentsMargins(padding, padding, padding, padding)
            self.content_layout.setSpacing(20)
            
            self.main_layout.addWidget(self.content_widget)
    
    @abstractmethod
    def _initialize_page_content(self) -> None:
        """
        Initialize page-specific content.
        
        Subclasses must override this to set up their specific content.
        """
        pass
    
    # Content management helpers
    
    def add_section(self, title: str, widgets: Optional[List[QWidget]] = None) -> QWidget:
        """
        Add a section to the page with optional widgets.
        
        Args:
            title: Section title
            widgets: List of widgets to add to the section
            
        Returns:
            The section widget
        """
        # Remove the stretch before adding new content
        if self.content_layout.count() > 0:
            last_item = self.content_layout.itemAt(self.content_layout.count() - 1)
            if last_item.spacerItem():
                self.content_layout.removeItem(last_item)
        
        # Section container
        section_widget = QWidget()
        section_widget.setStyleSheet("""
            QWidget {
                background: rgba(255, 255, 255, 0.05);
                border: 1px solid rgba(255, 255, 255, 0.1);
                border-radius: 12px;
                padding: 0px;
            }
        """)
        
        section_layout = QVBoxLayout(section_widget)
        section_layout.setContentsMargins(25, 20, 25, 20)
        section_layout.setSpacing(15)
        
        # Section title
        if title:
            title_label = QLabel(title)
            title_label.setStyleSheet("""
                QLabel {
                    color: #ffffff;
                    font-size: 18px;
                    font-weight: bold;
                    background: transparent;
                    border: none;
                    padding: 0px 0px 10px 0px;
                }
            """)
            section_layout.addWidget(title_label)
        
        # Add widgets if provided
        if widgets:
            for widget in widgets:
                section_layout.addWidget(widget)
                self._content_widgets.append(widget)
        
        self.content_layout.addWidget(section_widget)
        self._content_widgets.append(section_widget)
        
        # Re-add stretch at the bottom
        self.content_layout.addStretch()
        
        return section_widget
    
    def create_info_row(self, label: str, value: str) -> QWidget:
        """Create an information row widget."""
        row_widget = QWidget()
        row_layout = QHBoxLayout(row_widget)
        row_layout.setContentsMargins(0, 8, 0, 8)
        row_layout.setSpacing(15)
        
        # Label
        label_widget = QLabel(label)
        label_widget.setStyleSheet("""
            QLabel {
                color: #cccccc;
                font-size: 14px;
                background: transparent;
                border: none;
            }
        """)
        row_layout.addWidget(label_widget)
        
        # Spacer
        row_layout.addStretch()
        
        # Value
        value_widget = QLabel(value)
        value_widget.setStyleSheet("""
            QLabel {
                color: #ffffff;
                font-size: 14px;
                font-weight: bold;
                background: transparent;
                border: none;
            }
        """)
        value_widget.setAlignment(Qt.AlignRight)
        row_layout.addWidget(value_widget)
        
        return row_widget
    
    def create_button_group(self, options: List[str], default_index: int = 0, 
                           callback: Optional[Callable] = None) -> tuple:
        """Create a button group for option selection."""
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
            button.setFixedHeight(40)
            button.setStyleSheet("""
                QPushButton {
                    background: rgba(255, 255, 255, 0.1);
                    color: #ffffff;
                    border: 1px solid rgba(255, 255, 255, 0.2);
                    border-radius: 6px;
                    font-size: 12px;
                    font-weight: bold;
                    padding: 8px 16px;
                }
                QPushButton:checked {
                    background: #007acc;
                    border-color: #007acc;
                }
                QPushButton:hover {
                    background: rgba(255, 255, 255, 0.2);
                }
                QPushButton:checked:hover {
                    background: #0086db;
                }
            """)
            
            button_group.addButton(button, i)
            button_layout.addWidget(button)
        
        # Connect callback if provided
        if callback:
            button_group.buttonClicked.connect(callback)
        
        return button_widget, button_group
    
    def create_setting_row(self, label: str, options: List[str], 
                          default_index: int = 0, callback: Optional[Callable] = None) -> tuple:
        """Create a setting row with label and button group."""
        row_widget = QWidget()
        row_layout = QHBoxLayout(row_widget)
        row_layout.setContentsMargins(0, 8, 0, 8)
        row_layout.setSpacing(15)
        
        # Label
        label_widget = QLabel(label)
        label_widget.setStyleSheet("""
            QLabel {
                color: #cccccc;
                font-size: 14px;
                background: transparent;
                border: none;
            }
        """)
        row_layout.addWidget(label_widget)
        
        # Spacer
        row_layout.addStretch()
        
        # Button group
        button_widget, button_group = self.create_button_group(options, default_index, callback)
        row_layout.addWidget(button_widget)
        
        return row_widget, button_group
    
    # Page lifecycle
    
    def load_page(self) -> None:
        """Load the page."""
        if not self._is_loaded:
            self._on_page_load()
            self._is_loaded = True
            self.page_loaded.emit()
            logger.info(f"Page '{self.widget_name}' loaded")
    
    def unload_page(self) -> None:
        """Unload the page."""
        if self._is_loaded:
            self._on_page_unload()
            self._is_loaded = False
            self.page_unloaded.emit()
            logger.info(f"Page '{self.widget_name}' unloaded")
    
    def refresh_page(self) -> None:
        """Refresh the page content."""
        self._on_page_refresh()
        self.page_refreshed.emit()
        logger.debug(f"Page '{self.widget_name}' refreshed")
    
    def _on_page_load(self) -> None:
        """Handle page load. Override in subclasses."""
        pass
    
    def _on_page_unload(self) -> None:
        """Handle page unload. Override in subclasses."""
        pass
    
    def _on_page_refresh(self) -> None:
        """Handle page refresh. Override in subclasses."""
        pass
    
    def navigate_to(self, page_name: str) -> None:
        """Request navigation to another page."""
        self.navigation_requested.emit(page_name)
        logger.debug(f"Navigation requested from '{self.widget_name}' to '{page_name}'")
    
    # Override activation to handle page lifecycle
    
    def _on_activated(self) -> None:
        """Load page when activated."""
        super()._on_activated()
        self.load_page()
    
    def _on_deactivated(self) -> None:
        """Unload page when deactivated."""
        self.unload_page()
        super()._on_deactivated()
    
    # Getters
    
    def is_loaded(self) -> bool:
        """Check if page is currently loaded."""
        return self._is_loaded
    
    def get_page_config(self) -> Optional[Dict[str, Any]]:
        """Get page configuration."""
        return self._page_config.copy() if self._page_config else None
    
    def get_content_widgets(self) -> List[QWidget]:
        """Get list of content widgets."""
        return self._content_widgets.copy()


class SettingsPage(BasePage):
    """
    Base class for settings pages.
    
    Provides additional functionality specific to settings pages
    like save/reset functionality and setting validation.
    """
    
    # Additional signals for settings pages
    settings_changed = pyqtSignal(dict)
    settings_saved = pyqtSignal()
    settings_reset = pyqtSignal()
    validation_failed = pyqtSignal(str)
    
    def __init__(self, page_name: str, required_services: List[str] = None, 
                 parent: Optional[QWidget] = None):
        """Initialize settings page."""
        self._settings: Dict[str, Any] = {}
        self._original_settings: Dict[str, Any] = {}
        self._setting_widgets: Dict[str, QWidget] = {}
        
        super().__init__(page_name, required_services, parent)
    
    def _create_header_actions(self, header_layout: QHBoxLayout) -> None:
        """Create header actions for settings page."""
        super()._create_header_actions(header_layout)
        
        # Reset button
        reset_button = QPushButton("Reset")
        reset_button.clicked.connect(self.reset_settings)
        reset_button.setStyleSheet("""
            QPushButton {
                background: rgba(255, 100, 100, 0.8);
                color: #ffffff;
                border: none;
                border-radius: 6px;
                font-size: 14px;
                font-weight: bold;
                padding: 8px 16px;
                margin-left: 10px;
            }
            QPushButton:hover {
                background: rgba(255, 100, 100, 1.0);
            }
        """)
        header_layout.addWidget(reset_button)
        
        # Save button
        save_button = QPushButton("Save")
        save_button.clicked.connect(self.save_settings)
        save_button.setStyleSheet("""
            QPushButton {
                background: rgba(100, 200, 100, 0.8);
                color: #ffffff;
                border: none;
                border-radius: 6px;
                font-size: 14px;
                font-weight: bold;
                padding: 8px 16px;
                margin-left: 10px;
            }
            QPushButton:hover {
                background: rgba(100, 200, 100, 1.0);
            }
        """)
        header_layout.addWidget(save_button)
    
    def _on_page_load(self) -> None:
        """Load settings when page loads."""
        super()._on_page_load()
        self._load_settings()
    
    def _load_settings(self) -> None:
        """Load settings from service or configuration."""
        # Override in subclasses to load specific settings
        pass
    
    def save_settings(self) -> None:
        """Save current settings."""
        if self._validate_settings():
            try:
                self._save_settings()
                self._original_settings = self._settings.copy()
                self.settings_saved.emit()
                logger.info(f"Settings saved for page '{self.widget_name}'")
            except Exception as e:
                error_msg = f"Failed to save settings: {e}"
                logger.error(error_msg)
                self.validation_failed.emit(error_msg)
        else:
            self.validation_failed.emit("Settings validation failed")
    
    def reset_settings(self) -> None:
        """Reset settings to original values."""
        self._settings = self._original_settings.copy()
        self._update_setting_widgets()
        self.settings_reset.emit()
        logger.info(f"Settings reset for page '{self.widget_name}'")
    
    def _validate_settings(self) -> bool:
        """Validate current settings. Override in subclasses."""
        return True
    
    def _save_settings(self) -> None:
        """Save settings to service or configuration. Override in subclasses."""
        pass
    
    def _update_setting_widgets(self) -> None:
        """Update widget values from settings. Override in subclasses."""
        pass
    
    def update_setting(self, key: str, value: Any) -> None:
        """Update a setting value."""
        old_value = self._settings.get(key)
        self._settings[key] = value
        
        if old_value != value:
            self.settings_changed.emit({key: value})
            logger.debug(f"Setting '{key}' changed to '{value}' in page '{self.widget_name}'")
    
    def get_setting(self, key: str, default: Any = None) -> Any:
        """Get a setting value."""
        return self._settings.get(key, default)
    
    def get_all_settings(self) -> Dict[str, Any]:
        """Get all current settings."""
        return self._settings.copy()
    
    def has_unsaved_changes(self) -> bool:
        """Check if there are unsaved changes."""
        return self._settings != self._original_settings