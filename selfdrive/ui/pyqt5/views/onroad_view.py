"""
Enhanced OnRoad View Controller for PyQt5 Automotive Interface
Implements Model-View-Controller pattern for onroad driving functionality
Orchestrates all onroad UI components with business logic separation
"""
from __future__ import annotations
import sys
import os
import datetime
from typing import Optional, Dict, Any, List, Tuple
from pathlib import Path

from PyQt5.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QFrame, 
                             QLabel, QPushButton, QSizePolicy, QSpacerItem)
from PyQt5.QtCore import Qt, pyqtSignal, QTimer, QThread, QObject, QRect, QSize
from PyQt5.QtGui import QFont, QPixmap, QPainter, QColor, QPen, QBrush, QPainterPath

# Add src to path for imports
current_dir = Path(__file__).parent
src_dir = current_dir.parent.parent
if str(src_dir) not in sys.path:
    sys.path.insert(0, str(src_dir))

from src.core.interfaces.ui_interface import UITheme, UIComponentState
from src.ui.components.base.base_page import BasePage
from src.core.services.repositories.config_repository import ConfigRepository
from src.core.services.repositories.log_repository import LogRepository

# Import onroad components
from src.ui.components.onroad.vehicle_telemetry_display import TripStatOverlay
from src.ui.components.onroad.vehicle_dynamics_display import VehicleSpeedOverlay
from src.ui.components.onroad.nav_stream_overlay import NavStreamOverlay
from src.ui.components.onroad.hmi_camera_widget import CameraStreamOverlay
from src.ui.components.onroad.hmi_rear_camera_widget import RearStreamOverlay
from src.ui.components.onroad.time_display_overlay import TimeDisplayOverlay
from src.ui.components.onroad.center_overlay import CenterOverlay


class OnroadController(QObject):
    """
    OnRoad Controller - Handles business logic for driving interface
    Implements proper MVC separation of concerns
    """
    
    # Signals for view updates
    panel_content_changed = pyqtSignal(str, str)  # panel, content_type
    blinker_state_changed = pyqtSignal(bool, bool)  # left, right
    vehicle_state_updated = pyqtSignal(dict)  # vehicle telemetry
    navigation_state_changed = pyqtSignal(dict)  # navigation status
    system_alerts_updated = pyqtSignal(list)  # system alerts/warnings
    
    def __init__(self, parent: Optional[QObject] = None):
        super().__init__(parent)
        
        # Initialize repositories with proper paths
        from pathlib import Path
        config_dir = Path(__file__).parent.parent.parent.parent / "config"
        log_dir = Path(__file__).parent.parent.parent.parent / "logs"
        self.config_repo = ConfigRepository(config_dir)
        self.log_repo = LogRepository(log_dir)
        
        # Vehicle and UI state
        self.current_vehicle_state = {}
        self.navigation_active = False
        self.system_alerts = []
        self.panel_states = {"left": "none", "right": "none"}
        self.blinker_state = {"left": False, "right": False}
        
        # Available panel content types
        self.available_content_types = [
            "nav_map", "rear_camera", "trip_stats", "vehicle_speed", "time_display", "none"
        ]
        
        # Load configuration
        self._load_configuration()
        
        # Setup periodic updates
        self.update_timer = QTimer()
        self.update_timer.timeout.connect(self._update_vehicle_state)
        self.update_timer.start(1000)  # Update every second
        
    def _load_configuration(self):
        """Load onroad configuration from repository"""
        try:
            # Load panel settings
            left_panel = self.config_repo.get("onroad.panels.left") or "none"
            right_panel = self.config_repo.get("onroad.panels.right") or "none"
            
            if left_panel in self.available_content_types:
                self.panel_states["left"] = left_panel
            if right_panel in self.available_content_types:
                self.panel_states["right"] = right_panel
                
            print(f"Onroad configuration loaded: left={left_panel}, right={right_panel}")
            
        except Exception as e:
            print(f"Error loading onroad configuration: {e}")
            
    def set_panel_content(self, panel: str, content_type: str):
        """Set content for a specific panel"""
        try:
            if panel not in ["left", "right"]:
                print(f"Invalid panel: {panel}")
                return
                
            if content_type not in self.available_content_types:
                print(f"Invalid content type: {content_type}")
                return
                
            # Check for duplicate content (except 'none')
            other_panel = "right" if panel == "left" else "left"
            if content_type != "none" and self.panel_states[other_panel] == content_type:
                print(f"Content type {content_type} already in use by {other_panel} panel")
                return
                
            # Update state
            self.panel_states[panel] = content_type
            
            # Save to configuration
            self.config_repo.set(f"onroad.panels.{panel}", content_type)
            
            # Emit update signal
            self.panel_content_changed.emit(panel, content_type)
            
            print(f"Panel content updated: {panel} = {content_type}")
            
        except Exception as e:
            print(f"Error setting panel content: {e}")
            
    def cycle_panel_content(self, panel: str, direction: int = 1):
        """Cycle through available content for a panel"""
        try:
            current_content = self.panel_states[panel]
            current_index = self.available_content_types.index(current_content)
            
            # Find next valid content type
            num_types = len(self.available_content_types)
            other_panel = "right" if panel == "left" else "left"
            
            for i in range(num_types):
                next_index = (current_index + direction * (i + 1)) % num_types
                next_content = self.available_content_types[next_index]
                
                # Check if this content is valid (not duplicate unless 'none')
                if next_content == "none" or self.panel_states[other_panel] != next_content:
                    self.set_panel_content(panel, next_content)
                    break
                    
        except Exception as e:
            print(f"Error cycling panel content: {e}")
            
    def swap_panel_contents(self):
        """Swap content between left and right panels"""
        try:
            left_content = self.panel_states["left"]
            right_content = self.panel_states["right"]
            
            self.set_panel_content("left", right_content)
            self.set_panel_content("right", left_content)
            
            print("Panel contents swapped")
            
        except Exception as e:
            print(f"Error swapping panel contents: {e}")
            
    def set_blinker_state(self, left_active: bool, right_active: bool):
        """Update blinker state and force camera overlays when active"""
        try:
            self.blinker_state["left"] = left_active
            self.blinker_state["right"] = right_active
            
            self.blinker_state_changed.emit(left_active, right_active)
            
            print(f"Blinker state updated: left={left_active}, right={right_active}")
            
        except Exception as e:
            print(f"Error updating blinker state: {e}")
            
    def _update_vehicle_state(self):
        """Update vehicle telemetry and status"""
        try:
            # TODO: Get real vehicle data from hardware/ROS2 services
            # Mock vehicle state for now
            self.current_vehicle_state = {
                "speed": 65.5,
                "rpm": 2200,
                "fuel_level": 0.75,
                "engine_temp": 195,
                "battery_voltage": 12.6,
                "odometer": 45267.3,
                "trip_distance": 23.7,
                "avg_fuel_economy": 28.4,
                "gps_speed": 65.2,
                "heading": 245,
                "altitude": 1245,
                "satellites": 12
            }
            
            self.vehicle_state_updated.emit(self.current_vehicle_state)
            
        except Exception as e:
            print(f"Error updating vehicle state: {e}")
            
    def add_system_alert(self, alert_type: str, message: str, severity: str = "info"):
        """Add a system alert/warning"""
        try:
            alert = {
                "type": alert_type,
                "message": message,
                "severity": severity,
                "timestamp": datetime.datetime.now().isoformat()
            }
            
            self.system_alerts.append(alert)
            
            # Keep only last 10 alerts
            self.system_alerts = self.system_alerts[-10:]
            
            self.system_alerts_updated.emit(self.system_alerts)
            
            print(f"System alert added: {alert_type} - {message}")
            
        except Exception as e:
            print(f"Error adding system alert: {e}")
            
    def clear_system_alerts(self):
        """Clear all system alerts"""
        try:
            self.system_alerts.clear()
            self.system_alerts_updated.emit(self.system_alerts)
            print("System alerts cleared")
            
        except Exception as e:
            print(f"Error clearing system alerts: {e}")


class OnroadView(BasePage):
    """
    Enhanced OnRoad View - Main automotive driving interface controller
    Implements MVC pattern with proper separation of UI and business logic
    Orchestrates all onroad/driving components
    """
    
    # OnRoad view signals
    panel_interaction = pyqtSignal(str, str)  # panel, action
    nav_overlay_clicked = pyqtSignal()  # Navigation overlay clicked
    vehicle_control_requested = pyqtSignal(str, dict)  # control type, parameters
    
    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__("onroad_view", ["config", "logging"], parent)
        
        # MVC Controller
        self.controller = OnroadController(self)
        
        # UI state
        self.panel_widgets = {"left": None, "right": None, "center": None}
        self.overlay_widgets = {}
        
        # Layout configuration (from centralized config)
        self.display_config = {
            "width": 1600,
            "height": 600,
            "panels": {
                "left": {"width": 400, "height": 500, "x": 100, "y": 50},
                "center": {"width": 600, "height": 500, "x": 500, "y": 50},
                "right": {"width": 400, "height": 500, "x": 1100, "y": 50}
            }
        }
        
    def _initialize_page_content(self) -> None:
        """Initialize onroad view content with MVC pattern (override from BasePage)."""
        self._setup_onroad_ui()
        self._connect_controller_signals()
        
        # Initialize panels with current controller state
        self._update_panel_content("left", self.controller.panel_states["left"])
        self._update_panel_content("right", self.controller.panel_states["right"])
        self._setup_center_panel()
        
        self.logger.info("Enhanced OnRoad View initialized with MVC pattern")
        
    def _setup_onroad_ui(self):
        """Setup onroad-specific UI within BasePage structure"""
        # Make the content area transparent for onroad overlay functionality
        if hasattr(self, 'content_widget'):
            self.content_widget.setAttribute(Qt.WA_TranslucentBackground, True)
            self.content_widget.setStyleSheet("background: transparent;")
        
        # Create onroad overlay panels using the content area
        self._create_onroad_overlays()
        
    def _create_onroad_overlays(self):
        """Create onroad overlay panels within the BasePage content area"""
        if hasattr(self, 'content_layout'):
            # Create a simple onroad display for now
            onroad_label = QLabel("🚗 ONROAD VIEW - Driving Mode Active")
            onroad_label.setStyleSheet("""
                QLabel {
                    color: #00ff00;
                    font-size: 24px;
                    font-weight: bold;
                    background: rgba(0, 0, 0, 0.8);
                    border: 2px solid #00ff00;
                    border-radius: 12px;
                    padding: 30px;
                    text-align: center;
                }
            """)
            onroad_label.setAlignment(Qt.AlignCenter)
            
            # Remove any existing stretch from base page
            for i in reversed(range(self.content_layout.count())):
                child = self.content_layout.itemAt(i)
                if child.spacerItem():
                    self.content_layout.removeItem(child)
                    
            self.content_layout.addWidget(onroad_label)
            
        else:
            # Fallback to old method
            self._setup_ui()
        
    def _setup_ui(self):
        """Setup the onroad view UI with transparent overlay panels"""
        # Set transparent background
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setStyleSheet("""
            OnroadView { 
                background: transparent;
                background-color: transparent; 
            }
        """)
        self.setAutoFillBackground(False)
        self.setFocusPolicy(Qt.StrongFocus)
        
        # Create overlay panels
        self._create_left_panel()
        self._create_right_panel()
        self._create_center_panel()
        
        # Create ADAS foundation layer
        self._create_adas_foundation()
        
    def _create_left_panel(self):
        """Create left panel overlay"""
        panel_config = self.display_config["panels"]["left"]
        
        self.panel_widgets["left"] = QFrame(self)
        self.panel_widgets["left"].setFixedSize(panel_config["width"], panel_config["height"])
        self.panel_widgets["left"].move(panel_config["x"], panel_config["y"])
        self.panel_widgets["left"].setAttribute(Qt.WA_TranslucentBackground, True)
        self.panel_widgets["left"].setStyleSheet("""
            QFrame { 
                background: transparent;
                background-color: rgba(255, 255, 255, 0.9); 
                border: none;
                border-radius: 8px;
            }
        """)
        
        layout = QVBoxLayout(self.panel_widgets["left"])
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        
    def _create_right_panel(self):
        """Create right panel overlay"""
        panel_config = self.display_config["panels"]["right"]
        
        self.panel_widgets["right"] = QFrame(self)
        self.panel_widgets["right"].setFixedSize(panel_config["width"], panel_config["height"])
        self.panel_widgets["right"].move(panel_config["x"], panel_config["y"])
        self.panel_widgets["right"].setAttribute(Qt.WA_TranslucentBackground, True)
        self.panel_widgets["right"].setStyleSheet("""
            QFrame { 
                background: transparent;
                background-color: rgba(255, 255, 255, 0.9); 
                border: none;
                border-radius: 8px;
            }
        """)
        
        layout = QVBoxLayout(self.panel_widgets["right"])
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        
    def _create_center_panel(self):
        """Create center panel overlay"""
        panel_config = self.display_config["panels"]["center"]
        
        self.panel_widgets["center"] = QFrame(self)
        self.panel_widgets["center"].setFixedSize(panel_config["width"], panel_config["height"])
        self.panel_widgets["center"].move(panel_config["x"], panel_config["y"])
        self.panel_widgets["center"].setAttribute(Qt.WA_TranslucentBackground, True)
        self.panel_widgets["center"].setStyleSheet("""
            QFrame { 
                background: transparent;
                border: none;
            }
        """)
        
        layout = QVBoxLayout(self.panel_widgets["center"])
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        
    def _create_adas_foundation(self):
        """Create transparent foundation layer for ADAS graphics"""
        self.adas_foundation = QFrame(self)
        self.adas_foundation.setObjectName("adasFoundationPlaceholder")
        self.adas_foundation.setAttribute(Qt.WA_TranslucentBackground, True)
        self.adas_foundation.setStyleSheet("""
            #adasFoundationPlaceholder { 
                background: transparent; 
                border: none; 
            }
        """)
        self.adas_foundation.setFixedSize(self.display_config["width"], 450)
        self.adas_foundation.move(0, 100)
        
    def _setup_center_panel(self):
        """Setup center panel with ADAS indicators and messages"""
        try:
            layout = self.panel_widgets["center"].layout()
            self._clear_layout(layout)
            
            self.center_overlay = CenterOverlay()
            layout.addWidget(self.center_overlay)
            
            # Store references
            self.overlay_widgets["center"] = self.center_overlay
            
            self.logger.info("Center panel setup completed")
            
        except Exception as e:
            self.logger.error(f"Error setting up center panel: {e}")
            
    def _connect_controller_signals(self):
        """Connect controller signals to view updates"""
        self.controller.panel_content_changed.connect(self._handle_panel_content_change)
        self.controller.blinker_state_changed.connect(self._handle_blinker_state_change)
        self.controller.vehicle_state_updated.connect(self._handle_vehicle_state_update)
        self.controller.navigation_state_changed.connect(self._handle_navigation_state_change)
        self.controller.system_alerts_updated.connect(self._handle_system_alerts_update)
        
    def _handle_panel_content_change(self, panel: str, content_type: str):
        """Handle panel content change from controller"""
        self._update_panel_content(panel, content_type)
        
    def _handle_blinker_state_change(self, left_active: bool, right_active: bool):
        """Handle blinker state changes"""
        # Force camera overlays when blinkers are active
        if left_active and self.controller.panel_states["left"] != "rear_camera":
            self._force_camera_overlay("left")
        elif not left_active:
            # Return to normal content
            self._update_panel_content("left", self.controller.panel_states["left"])
            
        if right_active and self.controller.panel_states["right"] != "rear_camera":
            self._force_camera_overlay("right")
        elif not right_active:
            # Return to normal content
            self._update_panel_content("right", self.controller.panel_states["right"])
            
    def _handle_vehicle_state_update(self, vehicle_state: dict):
        """Handle vehicle state updates"""
        # Update any vehicle-related overlays
        for widget in self.overlay_widgets.values():
            if hasattr(widget, 'update_vehicle_data'):
                widget.update_vehicle_data(vehicle_state)
                
    def _handle_navigation_state_change(self, nav_state: dict):
        """Handle navigation state changes"""
        # Update navigation-related overlays
        pass
        
    def _handle_system_alerts_update(self, alerts: list):
        """Handle system alerts updates"""
        # Update center overlay with alerts
        if hasattr(self.center_overlay, 'update_alerts'):
            self.center_overlay.update_alerts(alerts)
            
    def _update_panel_content(self, panel: str, content_type: str):
        """Update panel content based on type"""
        try:
            if panel not in self.panel_widgets or not self.panel_widgets[panel]:
                return
                
            layout = self.panel_widgets[panel].layout()
            self._clear_layout(layout)
            
            # Create content based on type
            if content_type == "nav_map":
                widget = self._create_navigation_overlay()
            elif content_type == "rear_camera":
                widget = self._create_rear_camera_overlay()
            elif content_type == "trip_stats":
                widget = self._create_trip_stats_overlay()
            elif content_type == "vehicle_speed":
                widget = self._create_vehicle_speed_overlay()
            elif content_type == "time_display":
                widget = self._create_time_display_overlay()
            elif content_type == "none":
                widget = None
            else:
                widget = self._create_error_overlay(f"Unknown content: {content_type}")
                
            if widget:
                layout.addWidget(widget)
                self.overlay_widgets[f"{panel}_content"] = widget
                
            self.logger.info(f"Panel content updated: {panel} = {content_type}")
            
        except Exception as e:
            self.logger.error(f"Error updating panel content: {e}")
            
    def _force_camera_overlay(self, panel: str):
        """Force camera overlay for blinker activation"""
        try:
            layout = self.panel_widgets[panel].layout()
            self._clear_layout(layout)
            
            # Create camera overlay based on panel side
            if panel == "left":
                widget = self._create_left_camera_overlay()
            else:  # right
                widget = self._create_right_camera_overlay()
                
            if widget:
                layout.addWidget(widget)
                self.overlay_widgets[f"{panel}_blinker"] = widget
                
        except Exception as e:
            self.logger.error(f"Error forcing camera overlay: {e}")
            
    def _create_navigation_overlay(self):
        """Create navigation stream overlay"""
        try:
            nav_overlay = NavStreamOverlay()
            nav_overlay.nav_overlay_clicked.connect(self.nav_overlay_clicked.emit)
            
            # Load navigation image
            nav_image_path = os.path.join("assets", "images", "nav_map.jpeg")
            if os.path.exists(nav_image_path):
                nav_overlay.setImage(nav_image_path)
                
            return nav_overlay
            
        except Exception as e:
            self.logger.error(f"Error creating navigation overlay: {e}")
            return self._create_error_overlay("Navigation Error")
            
    def _create_rear_camera_overlay(self):
        """Create rear camera overlay"""
        try:
            rear_overlay = RearStreamOverlay()
            
            # Load rear camera image
            rear_image_path = os.path.join("assets", "images", "rear_view.jpeg")
            if os.path.exists(rear_image_path):
                rear_overlay.setImage(rear_image_path)
                
            return rear_overlay
            
        except Exception as e:
            self.logger.error(f"Error creating rear camera overlay: {e}")
            return self._create_error_overlay("Rear Camera Error")
            
    def _create_left_camera_overlay(self):
        """Create left camera overlay"""
        try:
            left_overlay = CameraStreamOverlay()
            left_overlay.setCameraType("Left Perspective")
            
            # Load left camera image
            left_image_path = os.path.join("assets", "images", "left_camera.jpeg")
            if os.path.exists(left_image_path):
                left_overlay.startStream(left_image_path)
                
            return left_overlay
            
        except Exception as e:
            self.logger.error(f"Error creating left camera overlay: {e}")
            return self._create_error_overlay("Left Camera Error")
            
    def _create_right_camera_overlay(self):
        """Create right camera overlay"""
        try:
            right_overlay = CameraStreamOverlay()
            right_overlay.setCameraType("Right Perspective")
            
            # Load right camera image
            right_image_path = os.path.join("assets", "images", "right_camera.jpeg")
            if os.path.exists(right_image_path):
                right_overlay.startStream(right_image_path)
                
            return right_overlay
            
        except Exception as e:
            self.logger.error(f"Error creating right camera overlay: {e}")
            return self._create_error_overlay("Right Camera Error")
            
    def _create_trip_stats_overlay(self):
        """Create trip statistics overlay"""
        try:
            trip_overlay = TripStatOverlay()
            trip_overlay.startUpdating()
            return trip_overlay
            
        except Exception as e:
            self.logger.error(f"Error creating trip stats overlay: {e}")
            return self._create_error_overlay("Trip Stats Error")
            
    def _create_vehicle_speed_overlay(self):
        """Create vehicle speed overlay"""
        try:
            speed_overlay = VehicleSpeedOverlay()
            speed_overlay.startUpdating()
            return speed_overlay
            
        except Exception as e:
            self.logger.error(f"Error creating vehicle speed overlay: {e}")
            return self._create_error_overlay("Speed Display Error")
            
    def _create_time_display_overlay(self):
        """Create time display overlay"""
        try:
            time_overlay = TimeDisplayOverlay()
            time_overlay.startUpdating()
            return time_overlay
            
        except Exception as e:
            self.logger.error(f"Error creating time display overlay: {e}")
            return self._create_error_overlay("Time Display Error")
            
    def _create_error_overlay(self, error_message: str):
        """Create error overlay widget"""
        error_label = QLabel(f"{error_message}\n❌ Load Error")
        error_label.setAlignment(Qt.AlignCenter)
        error_label.setStyleSheet("""
            color: #ff6b6b;
            font-size: 18px;
            font-weight: bold;
            background: rgba(255, 255, 255, 0.1);
            border-radius: 10px;
            padding: 20px;
        """)
        return error_label
        
    def _clear_layout(self, layout):
        """Safely clear a layout and dispose of widgets"""
        for i in reversed(range(layout.count())):
            child = layout.itemAt(i)
            if child and child.widget():
                widget = child.widget()
                # Stop any running timers
                if hasattr(widget, 'timer') and hasattr(widget.timer, 'stop'):
                    widget.timer.stop()
                if hasattr(widget, 'update_timer') and hasattr(widget.update_timer, 'stop'):
                    widget.update_timer.stop()
                # Remove and delete widget
                layout.removeWidget(widget)
                widget.setParent(None)
                widget.deleteLater()
                
    # Public interface methods for external control
    
    def cycle_panel_stream(self, panel: str, direction: int = 1):
        """Cycle content for a panel"""
        self.controller.cycle_panel_content(panel, direction)
        self.panel_interaction.emit(panel, "cycle")
        
    def swap_panel_contents(self):
        """Swap content between panels"""
        self.controller.swap_panel_contents()
        self.panel_interaction.emit("both", "swap")
        
    def set_blinker_state(self, left_active: bool, right_active: bool):
        """Update blinker state"""
        self.controller.set_blinker_state(left_active, right_active)
        
    def set_panel_content(self, panel: str, content_type: str):
        """Set specific panel content"""
        self.controller.set_panel_content(panel, content_type)
        
    def update_content(self):
        """Update dynamic content - called when switching to onroad mode"""
        # Activate demo indicators
        if hasattr(self.center_overlay, 'indicator_overlay'):
            self.center_overlay.indicator_overlay.demo_all_indicators_active()
            self.logger.info("Demo indicators activated in onroad mode")
            
    def demo_separated_overlays(self):
        """Demo comprehensive ADAS indicators"""
        if hasattr(self, 'center_overlay'):
            self.center_overlay.indicator_overlay.show_highway_mode()
            self.center_overlay.show_info("Demo: Highway Mode - Large ADAS Indicators Active!")
            
    def demo_city_mode(self):
        """Demo city driving mode"""
        if hasattr(self, 'center_overlay'):
            self.center_overlay.indicator_overlay.show_city_mode()
            self.center_overlay.show_info("City Mode: Pedestrian & Traffic Light Detection")
            
    def demo_parking_assist(self):
        """Demo parking assistance mode"""
        if hasattr(self, 'center_overlay'):
            self.center_overlay.indicator_overlay.show_parking_mode()
            self.center_overlay.show_info("Parking Assist: Large symbols guide you")
            
    def demo_emergency_warnings(self):
        """Demo emergency/collision warning state"""
        if hasattr(self, 'center_overlay'):
            self.center_overlay.indicator_overlay.show_emergency_state()
            self.center_overlay.show_warning("COLLISION WARNING - Large Emergency Indicators!")
            
    def hide_all_messages(self):
        """Hide all message overlays"""
        if hasattr(self, 'center_overlay'):
            self.center_overlay.hide_message()
            
    def reset_to_default_overlays(self):
        """Reset panels to default state"""
        self.controller.set_panel_content("left", "none")
        self.controller.set_panel_content("right", "none")
        
    def set_theme(self, theme: UITheme) -> None:
        """Apply theme to all onroad components."""
        super().set_theme(theme)
        
        # Update all overlay widgets
        for widget in self.overlay_widgets.values():
            if hasattr(widget, 'set_theme'):
                widget.set_theme(theme)
                
    def cleanup(self):
        """Clean up resources when view is destroyed"""
        if hasattr(self.controller, 'update_timer'):
            self.controller.update_timer.stop()
            
        super().cleanup()