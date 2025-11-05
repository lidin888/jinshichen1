#!/usr/bin/env python3
"""
Direct CAN Performance Monitoring System Main Module
Integrates all performance monitoring components with RK3588 optimizations
Following lubancat reference patterns for system integration
"""

import os
import sys
import time
import signal
import logging
import argparse
import threading
from typing import Dict, List, Optional
from dataclasses import dataclass

# Add selfdrive to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '../../..'))

import cereal.messaging as messaging
from selfdrive.can.performance.can_performance_monitor import CanPerformanceMonitor
from selfdrive.can.performance.rk3588_can_analyzer import RK3588CanAnalyzer
from selfdrive.can.performance.can_latency_monitor import CanLatencyMonitor
from selfdrive.can.performance.ui.can_performance_dashboard import CanPerformanceDashboard


@dataclass
class CanPerformanceConfig:
    """Configuration for CAN performance monitoring system"""
    # Bus configuration
    bus_count: int = 3
    can_speeds: List[int] = None
    
    # Performance monitoring
    performance_window: float = 1.0
    update_rate_hz: int = 10
    max_samples_per_message: int = 1000
    
    # Latency monitoring
    target_precision_ns: int = 100  # 100ns precision
    alert_threshold_ms: float = 0.5  # 0.5ms alert threshold
    
    # RK3588-specific
    can_controller_ids: List[int] = None
    hardware_polling_rate: int = 100  # 100Hz hardware polling
    
    # UI configuration
    enable_ui: bool = True
    use_dark_theme: bool = True
    max_messages_display: int = 20
    
    # Logging
    log_level: str = "INFO"
    log_file: Optional[str] = None
    
    def __post_init__(self):
        if self.can_speeds is None:
            self.can_speeds = [1000, 500, 250]  # 1Mbps, 500kbps, 250kbps
        if self.can_controller_ids is None:
            self.can_controller_ids = [0, 1, 2]


class CanPerformanceSystem:
    """
    Main CAN Performance Monitoring System
    Integrates all monitoring components with RK3588 optimizations
    """
    
    def __init__(self, config: CanPerformanceConfig):
        self.config = config
        self.running = False
        self.components = {}
        
        # Initialize logging
        self._setup_logging()
        
        # Initialize components
        self._initialize_components()
        
        # Thread management
        self.threads = []
        self.shutdown_event = threading.Event()
        
        # Performance tracking
        self.start_time = time.monotonic()
        self.total_messages_processed = 0
        self.total_errors_detected = 0
        
    def _setup_logging(self):
        """Setup logging configuration"""
        log_format = '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
        log_level = getattr(logging, self.config.log_level.upper(), logging.INFO)
        
        if self.config.log_file:
            logging.basicConfig(
                level=log_level,
                format=log_format,
                handlers=[
                    logging.FileHandler(self.config.log_file),
                    logging.StreamHandler()
                ]
            )
        else:
            logging.basicConfig(level=log_level, format=log_format)
            
        self.logger = logging.getLogger(__name__)
        self.logger.info("CAN Performance System logging initialized")
        
    def _initialize_components(self):
        """Initialize all performance monitoring components"""
        self.logger.info("Initializing CAN Performance System components")
        
        # Initialize CAN Performance Monitor
        self.components['performance_monitor'] = CanPerformanceMonitor(
            bus_count=self.config.bus_count,
            performance_window=self.config.performance_window
        )
        
        # Initialize RK3588 CAN Analyzer
        self.components['rk3588_analyzer'] = RK3588CanAnalyzer(
            can_controller_ids=self.config.can_controller_ids
        )
        
        # Initialize CAN Latency Monitor
        self.components['latency_monitor'] = CanLatencyMonitor(
            target_precision_ns=self.config.target_precision_ns,
            max_samples_per_message=self.config.max_samples_per_message,
            alert_threshold_ms=self.config.alert_threshold_ms
        )
        
        # Initialize Dashboard UI (if enabled)
        if self.config.enable_ui:
            self.components['dashboard'] = CanPerformanceDashboard(
                update_rate_hz=self.config.update_rate_hz,
                max_messages_display=self.config.max_messages_display,
                use_dark_theme=self.config.use_dark_theme
            )
            
        self.logger.info(f"Initialized {len(self.components)} components")
        
    def start_system(self):
        """Start the CAN performance monitoring system"""
        if self.running:
            self.logger.warning("System already running")
            return
            
        self.logger.info("Starting CAN Performance System")
        self.running = True
        
        # Start all components
        for name, component in self.components.items():
            try:
                if hasattr(component, 'start_monitoring'):
                    component.start_monitoring()
                elif hasattr(component, 'start_analysis'):
                    component.start_analysis()
                elif hasattr(component, 'start_dashboard'):
                    component.start_dashboard()
                    
                self.logger.info(f"Started component: {name}")
            except Exception as e:
                self.logger.error(f"Failed to start component {name}: {e}")
                
        # Setup signal handlers
        signal.signal(signal.SIGINT, self._signal_handler)
        signal.signal(signal.SIGTERM, self._signal_handler)
        
        self.logger.info("CAN Performance System started successfully")
        
    def stop_system(self):
        """Stop the CAN performance monitoring system"""
        if not self.running:
            return
            
        self.logger.info("Stopping CAN Performance System")
        self.running = False
        self.shutdown_event.set()
        
        # Stop all components
        for name, component in self.components.items():
            try:
                if hasattr(component, 'stop_monitoring'):
                    component.stop_monitoring()
                elif hasattr(component, 'stop_analysis'):
                    component.stop_analysis()
                elif hasattr(component, 'stop_dashboard'):
                    component.stop_dashboard()
                    
                self.logger.info(f"Stopped component: {name}")
            except Exception as e:
                self.logger.error(f"Failed to stop component {name}: {e}")
                
        self.logger.info("CAN Performance System stopped")
        
    def _signal_handler(self, signum, frame):
        """Handle shutdown signals"""
        self.logger.info(f"Received signal {signum}, shutting down...")
        self.stop_system()
        sys.exit(0)
        
    def get_system_status(self) -> Dict:
        """Get overall system status"""
        current_time = time.monotonic()
        uptime = current_time - self.start_time
        
        status = {
            'running': self.running,
            'uptime_seconds': uptime,
            'components': {},
            'performance_summary': {}
        }
        
        # Get component status
        for name, component in self.components.items():
            component_status = {
                'active': getattr(component, 'running', False),
                'type': type(component).__name__
            }
            
            # Add component-specific status
            if hasattr(component, 'get_summary_stats'):
                try:
                    component_status['stats'] = component.get_summary_stats()
                except Exception as e:
                    self.logger.warning(f"Failed to get stats for {name}: {e}")
                    
            if hasattr(component, 'get_hardware_summary'):
                try:
                    component_status['hardware_summary'] = component.get_hardware_summary()
                except Exception as e:
                    self.logger.warning(f"Failed to get hardware summary for {name}: {e}")
                    
            status['components'][name] = component_status
            
        # Get overall performance summary
        try:
            if 'performance_monitor' in self.components:
                perf_stats = self.components['performance_monitor'].get_summary_stats()
                status['performance_summary'] = perf_stats
                
            if 'latency_monitor' in self.components:
                latency_stats = self.components['latency_monitor'].get_summary_statistics()
                status['latency_summary'] = latency_stats
                
        except Exception as e:
            self.logger.warning(f"Failed to get performance summary: {e}")
            
        return status
        
    def log_system_status(self):
        """Log current system status"""
        status = self.get_system_status()
        
        self.logger.info("=== CAN Performance System Status ===")
        self.logger.info(f"Running: {status['running']}")
        self.logger.info(f"Uptime: {status['uptime_seconds']:.1f} seconds")
        
        for name, component_status in status['components'].items():
            self.logger.info(f"{name}: {'Active' if component_status['active'] else 'Inactive'}")
            
        if 'performance_summary' in status and status['performance_summary']:
            perf = status['performance_summary']
            self.logger.info(f"Total Messages: {perf.get('total_messages', 0)}")
            self.logger.info(f"Unique Messages: {perf.get('unique_messages', 0)}")
            
        if 'latency_summary' in status and status['latency_summary']:
            latency = status['latency_summary']
            self.logger.info(f"Avg Latency: {latency.get('average_latency_ms', 0):.3f}ms")
            self.logger.info(f"Min Latency: {latency.get('min_latency_ms', 0):.3f}ms")
            self.logger.info(f"Max Latency: {latency.get('max_latency_ms', 0):.3f}ms")
            self.logger.info(f"Precision Violations: {latency.get('precision_violations', 0)}")
            
        self.logger.info("=====================================")


def main():
    """Main function for standalone operation"""
    parser = argparse.ArgumentParser(description="CAN Performance Monitoring System")
    parser.add_argument('--bus-count', type=int, default=3, help='Number of CAN buses')
    parser.add_argument('--no-ui', action='store_true', help='Disable UI dashboard')
    parser.add_argument('--update-rate', type=int, default=10, help='UI update rate (Hz)')
    parser.add_argument('--precision-ns', type=int, default=100, help='Target latency precision (ns)')
    parser.add_argument('--alert-threshold', type=float, default=0.5, help='Latency alert threshold (ms)')
    parser.add_argument('--log-level', default='INFO', help='Logging level')
    parser.add_argument('--log-file', help='Log file path')
    parser.add_argument('--daemon', action='store_true', help='Run as daemon')
    
    args = parser.parse_args()
    
    # Create configuration
    config = CanPerformanceConfig(
        bus_count=args.bus_count,
        enable_ui=not args.no_ui,
        update_rate_hz=args.update_rate,
        target_precision_ns=args.precision_ns,
        alert_threshold_ms=args.alert_threshold,
        log_level=args.log_level,
        log_file=args.log_file
    )
    
    # Create and start system
    system = CanPerformanceSystem(config)
    
    try:
        system.start_system()
        print("CAN Performance System started. Press Ctrl+C to stop.")
        
        # Main loop
        while system.running:
            time.sleep(10)  # Log status every 10 seconds
            system.log_system_status()
            
    except KeyboardInterrupt:
        print("\nShutting down CAN Performance System...")
    finally:
        system.stop_system()
        print("CAN Performance System stopped.")


if __name__ == "__main__":
    main()