#!/usr/bin/env python3
"""
Real-time Safety System Visualization
Provides live dashboard for TC275 safety module monitoring
Optimized for RK3588 with hardware-accelerated rendering
"""

import time
import threading
import numpy as np
from collections import deque
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple, Deque
import json
import cereal.messaging as messaging
from cereal import log, custom

try:
    import pygame
    import pygame.ftfont
    VISUALIZATION_AVAILABLE = True
except ImportError:
    VISUALIZATION_AVAILABLE = False
    print("Warning: pygame not available, visualization disabled")

from selfdrive.safety.tc275_safety_monitor import (
    Tc275SafetyMonitor, Tc275SafetyStatus, AsilSafetyLevel, 
    SafetyDecision, Tc275HealthMetrics
)


@dataclass
class VisualizationConfig:
    """Configuration for safety visualization"""
    screen_width: int = 1920
    screen_height: int = 1080
    fps: int = 30
    background_color: Tuple[int, int, int] = (20, 20, 30)
    text_color: Tuple[int, int, int] = (255, 255, 255)
    warning_color: Tuple[int, int, int] = (255, 165, 0)
    error_color: Tuple[int, int, int] = (255, 0, 0)
    success_color: Tuple[int, int, int] = (0, 255, 0)
    info_color: Tuple[int, int, int] = (100, 200, 255)
    
    # Layout configuration
    status_panel_width: int = 400
    metrics_panel_height: int = 300
    decision_history_size: int = 50
    graph_history_size: int = 200


class SafetyVisualizer:
    """
    Real-time safety system visualization dashboard
    Provides live monitoring of TC275 safety module
    """
    
    def __init__(self, config: Optional[VisualizationConfig] = None):
        self.config = config or VisualizationConfig()
        
        if not VISUALIZATION_AVAILABLE:
            self.initialized = False
            return
            
        # Initialize pygame
        pygame.init()
        pygame.ftfont.init()
        
        # Create display
        self.screen = pygame.display.set_mode((
            self.config.screen_width, 
            self.config.screen_height
        ))
        pygame.display.set_caption("TC275 Safety Monitor Dashboard")
        
        # Initialize fonts
        self.font_large = pygame.ftfont.Font(None, 48)
        self.font_medium = pygame.ftfont.Font(None, 32)
        self.font_small = pygame.ftfont.Font(None, 24)
        self.font_tiny = pygame.ftfont.Font(None, 16)
        
        # Data storage
        self.status_history: Deque[Tuple[float, str, str]] = deque(maxlen=self.config.graph_history_size)
        self.health_history: Deque[Tc275HealthMetrics] = deque(maxlen=self.config.graph_history_size)
        self.decision_history: Deque[SafetyDecision] = deque(maxlen=self.config.decision_history_size)
        self.latency_history: Deque[float] = deque(maxlen=self.config.graph_history_size)
        
        # Current data
        self.current_status = Tc275SafetyStatus.UNKNOWN
        self.current_asil = AsilSafetyLevel.QM
        self.current_health = Tc275HealthMetrics()
        self.current_metrics = {}
        
        # Visualization state
        self.running = False
        self.update_thread = None
        self.clock = pygame.time.Clock()
        
        self.initialized = True
        
    def start_visualization(self, safety_monitor: Tc275SafetyMonitor):
        """Start the safety visualization"""
        if not self.initialized:
            print("Visualization not available - pygame not installed")
            return
            
        # Connect to safety monitor
        safety_monitor.add_status_callback(self._on_status_update)
        safety_monitor.add_health_callback(self._on_health_update)
        safety_monitor.add_decision_callback(self._on_decision_update)
        
        self.running = True
        self.update_thread = threading.Thread(target=self._visualization_loop, daemon=True)
        self.update_thread.start()
        
        print("Safety visualization started")
        
    def stop_visualization(self):
        """Stop the safety visualization"""
        self.running = False
        if self.update_thread:
            self.update_thread.join(timeout=1.0)
            
        if self.initialized:
            pygame.quit()
            
        print("Safety visualization stopped")
        
    def _on_status_update(self, status: Tc275SafetyStatus, asil_level: AsilSafetyLevel):
        """Handle safety status updates"""
        self.current_status = status
        self.current_asil = asil_level
        self.status_history.append((time.monotonic(), status.name, asil_level.name))
        
    def _on_health_update(self, health_metrics: Tc275HealthMetrics):
        """Handle health metrics updates"""
        self.current_health = health_metrics
        self.health_history.append(health_metrics)
        
    def _on_decision_update(self, decision: SafetyDecision):
        """Handle safety decision updates"""
        self.decision_history.append(decision)
        self.latency_history.append(decision.response_time_ms)
        
    def _visualization_loop(self):
        """Main visualization loop"""
        while self.running:
            try:
                # Handle events
                for event in pygame.event.get():
                    if event.type == pygame.QUIT:
                        self.running = False
                        return
                    elif event.type == pygame.KEYDOWN:
                        if event.key == pygame.K_ESCAPE:
                            self.running = False
                            return
                            
                # Clear screen
                self.screen.fill(self.config.background_color)
                
                # Draw dashboard components
                self._draw_status_panel()
                self._draw_health_panel()
                self._draw_metrics_panel()
                self._draw_decision_panel()
                self._draw_latency_graph()
                self._draw_safety_indicators()
                
                # Update display
                pygame.display.flip()
                
                # Control frame rate
                self.clock.tick(self.config.fps)
                
            except Exception as e:
                print(f"Visualization error: {e}")
                time.sleep(0.1)
                
    def _draw_status_panel(self):
        """Draw safety status panel"""
        x, y = 20, 20
        width = self.config.status_panel_width
        height = 200
        
        # Draw panel background
        panel_rect = pygame.Rect(x, y, width, height)
        pygame.draw.rect(self.screen, (40, 40, 50), panel_rect)
        pygame.draw.rect(self.screen, self.config.info_color, panel_rect, 2)
        
        # Title
        title = self.font_large.render("SAFETY STATUS", True, self.config.text_color)
        self.screen.blit(title, (x + 20, y + 20))
        
        # Current status
        status_text = f"TC275: {self.current_status.name}"
        status_color = self._get_status_color(self.current_status)
        status_surface = self.font_medium.render(status_text, True, status_color)
        self.screen.blit(status_surface, (x + 20, y + 80))
        
        # ASIL level
        asil_text = f"ASIL Level: {self.current_asil.name}"
        asil_surface = self.font_medium.render(asil_text, True, self.config.info_color)
        self.screen.blit(asil_surface, (x + 20, y + 120))
        
        # Uptime
        if self.status_history:
            uptime = time.monotonic() - self.status_history[0][0]
            uptime_text = f"Uptime: {uptime:.1f}s"
            uptime_surface = self.font_small.render(uptime_text, True, self.config.text_color)
            self.screen.blit(uptime_surface, (x + 20, y + 160))
            
    def _draw_health_panel(self):
        """Draw health metrics panel"""
        x = self.config.screen_width - self.config.status_panel_width - 20
        y = 20
        width = self.config.status_panel_width
        height = 300
        
        # Draw panel background
        panel_rect = pygame.Rect(x, y, width, height)
        pygame.draw.rect(self.screen, (40, 40, 50), panel_rect)
        pygame.draw.rect(self.screen, self.config.info_color, panel_rect, 2)
        
        # Title
        title = self.font_large.render("HEALTH METRICS", True, self.config.text_color)
        self.screen.blit(title, (x + 20, y + 20))
        
        # CPU Usage
        cpu_text = f"CPU: {self.current_health.cpu_utilization:.1f}%"
        cpu_color = self._get_health_color(self.current_health.cpu_utilization, 80, 90)
        cpu_surface = self.font_medium.render(cpu_text, True, cpu_color)
        self.screen.blit(cpu_surface, (x + 20, y + 80))
        
        # Memory Usage
        mem_text = f"Memory: {self.current_health.memory_usage_percent:.1f}%"
        mem_color = self._get_health_color(self.current_health.memory_usage_percent, 85, 95)
        mem_surface = self.font_medium.render(mem_text, True, mem_color)
        self.screen.blit(mem_surface, (x + 20, y + 120))
        
        # Temperature
        temp_text = f"Temp: {self.current_health.temperature_celsius:.1f}°C"
        temp_color = self._get_health_color(self.current_health.temperature_celsius, 70, 80)
        temp_surface = self.font_medium.render(temp_text, True, temp_color)
        self.screen.blit(temp_surface, (x + 20, y + 160))
        
        # Voltage
        volt_text = f"Voltage: {self.current_health.voltage_mv:.0f}mV"
        volt_color = self._get_health_color(abs(self.current_health.voltage_mv - 3300), 100, 200)
        volt_surface = self.font_medium.render(volt_text, True, volt_color)
        self.screen.blit(volt_surface, (x + 20, y + 200))
        
        # Communication errors
        comm_text = f"Comm Errors: {self.current_health.communication_errors}"
        comm_color = self._get_health_color(self.current_health.communication_errors, 5, 10)
        comm_surface = self.font_medium.render(comm_text, True, comm_color)
        self.screen.blit(comm_surface, (x + 20, y + 240))
        
    def _draw_metrics_panel(self):
        """Draw safety metrics panel"""
        x = 20
        y = 240
        width = self.config.status_panel_width
        height = self.config.metrics_panel_height
        
        # Draw panel background
        panel_rect = pygame.Rect(x, y, width, height)
        pygame.draw.rect(self.screen, (40, 40, 50), panel_rect)
        pygame.draw.rect(self.screen, self.config.info_color, panel_rect, 2)
        
        # Title
        title = self.font_large.render("SAFETY METRICS", True, self.config.text_color)
        self.screen.blit(title, (x + 20, y + 20))
        
        if not self.current_metrics:
            return
            
        # Total decisions
        total_text = f"Total Decisions: {self.current_metrics.get('total_decisions', 0)}"
        total_surface = self.font_medium.render(total_text, True, self.config.text_color)
        self.screen.blit(total_surface, (x + 20, y + 80))
        
        # Decision breakdown
        allow_text = f"Allow: {self.current_metrics.get('allow_decisions', 0)}"
        deny_text = f"Deny: {self.current_metrics.get('deny_decisions', 0)}"
        limit_text = f"Limit: {self.current_metrics.get('limit_decisions', 0)}"
        monitor_text = f"Monitor: {self.current_metrics.get('monitor_decisions', 0)}"
        
        self.screen.blit(self.font_small.render(allow_text, True, self.config.success_color), (x + 20, y + 120))
        self.screen.blit(self.font_small.render(deny_text, True, self.config.error_color), (x + 120, y + 120))
        self.screen.blit(self.font_small.render(limit_text, True, self.config.warning_color), (x + 20, y + 150))
        self.screen.blit(self.font_small.render(monitor_text, True, self.config.info_color), (x + 120, y + 150))
        
        # Latency
        latency_text = f"Avg Latency: {self.current_metrics.get('avg_latency_ms', 0):.2f}ms"
        latency_surface = self.font_medium.render(latency_text, True, self.config.text_color)
        self.screen.blit(latency_surface, (x + 20, y + 180))
        
        # Safety score
        score = self.current_metrics.get('safety_response_score', 0)
        score_text = f"Safety Score: {score:.1f}/100"
        score_color = self._get_health_color(100 - score, 20, 40)
        score_surface = self.font_medium.render(score_text, True, score_color)
        self.screen.blit(score_surface, (x + 20, y + 220))
        
    def _draw_decision_panel(self):
        """Draw recent decisions panel"""
        x = self.config.screen_width - self.config.status_panel_width - 20
        y = 340
        width = self.config.status_panel_width
        height = 400
        
        # Draw panel background
        panel_rect = pygame.Rect(x, y, width, height)
        pygame.draw.rect(self.screen, (40, 40, 50), panel_rect)
        pygame.draw.rect(self.screen, self.config.info_color, panel_rect, 2)
        
        # Title
        title = self.font_large.render("RECENT DECISIONS", True, self.config.text_color)
        self.screen.blit(title, (x + 20, y + 20))
        
        # Recent decisions
        decisions = list(self.decision_history)[-10:]  # Last 10 decisions
        for i, decision in enumerate(decisions):
            decision_text = f"{decision.decision_type.upper()}: {decision.reason[:40]}..."
            color = self._get_decision_color(decision.decision_type)
            decision_surface = self.font_tiny.render(decision_text, True, color)
            self.screen.blit(decision_surface, (x + 20, y + 60 + i * 25))
            
            # Severity indicator
            severity_color = self._get_severity_color(decision.severity)
            severity_rect = pygame.Rect(x + width - 40, y + 60 + i * 25, 30, 15)
            pygame.draw.rect(self.screen, severity_color, severity_rect)
            
    def _draw_latency_graph(self):
        """Draw latency trend graph"""
        x = 20
        y = self.config.screen_height - 250
        width = self.config.screen_width - 40
        height = 200
        
        # Draw graph background
        graph_rect = pygame.Rect(x, y, width, height)
        pygame.draw.rect(self.screen, (30, 30, 40), graph_rect)
        pygame.draw.rect(self.screen, self.config.info_color, graph_rect, 2)
        
        # Title
        title = self.font_large.render("LATENCY TREND", True, self.config.text_color)
        self.screen.blit(title, (x + 20, y + 20))
        
        # Draw latency graph
        if len(self.latency_history) > 1:
            latencies = list(self.latency_history)
            max_latency = max(latencies) if latencies else 1.0
            min_latency = min(latencies) if latencies else 0.0
            
            # Scale factors
            x_scale = (width - 40) / max(1, len(latencies) - 1)
            y_scale = (height - 80) / max(1, max_latency - min_latency) if max_latency != min_latency else 1.0
            
            # Draw grid lines
            for i in range(5):
                grid_y = y + 60 + i * (height - 80) // 4
                pygame.draw.line(self.screen, (60, 60, 70), 
                               (x + 20, grid_y), (x + width - 20, grid_y), 1)
                
            # Draw latency line
            points = []
            for i, latency in enumerate(latencies):
                point_x = x + 20 + i * x_scale
                point_y = y + height - 20 - (latency - min_latency) * y_scale
                points.append((point_x, point_y))
                
            if len(points) > 1:
                pygame.draw.lines(self.screen, self.config.info_color, False, points, 2)
                
            # Current latency
            if latencies:
                current_latency = latencies[-1]
                latency_text = f"Current: {current_latency:.2f}ms"
                latency_surface = self.font_small.render(latency_text, True, self.config.text_color)
                self.screen.blit(latency_surface, (x + width - 200, y + 20))
                
    def _draw_safety_indicators(self):
        """Draw safety status indicators"""
        center_x = self.config.screen_width // 2
        y = self.config.screen_height - 100
        
        # Large safety indicator circle
        radius = 40
        color = self._get_status_color(self.current_status)
        
        # Draw outer circle
        pygame.draw.circle(self.screen, color, (center_x, y), radius, 4)
        
        # Draw inner status
        if self.current_status == Tc275SafetyStatus.OPERATIONAL:
            pygame.draw.circle(self.screen, color, (center_x, y), radius - 5)
            
        # Status text
        status_text = self.font_medium.render(self.current_status.name, True, color)
        text_rect = status_text.get_rect(center=(center_x, y + radius + 30))
        self.screen.blit(status_text, text_rect)
        
        # ASIL level indicator
        asil_color = self._get_asil_color(self.current_asil)
        asil_text = self.font_small.render(f"ASIL-{self.current_asil.name[-1]}", True, asil_color)
        asil_rect = asil_text.get_rect(center=(center_x, y + radius + 60))
        self.screen.blit(asil_text, asil_rect)
        
    def _get_status_color(self, status: Tc275SafetyStatus) -> Tuple[int, int, int]:
        """Get color for safety status"""
        if status == Tc275SafetyStatus.OPERATIONAL:
            return self.config.success_color
        elif status in [Tc275SafetyStatus.DEGRADED, Tc275SafetyStatus.DIAGNOSTIC]:
            return self.config.warning_color
        elif status in [Tc275SafetyStatus.FAULT, Tc275SafetyStatus.SAFE_STATE]:
            return self.config.error_color
        else:
            return self.config.info_color
            
    def _get_health_color(self, value: float, warning_threshold: float, error_threshold: float) -> Tuple[int, int, int]:
        """Get color based on health value"""
        if value >= error_threshold:
            return self.config.error_color
        elif value >= warning_threshold:
            return self.config.warning_color
        else:
            return self.config.success_color
            
    def _get_decision_color(self, decision_type: str) -> Tuple[int, int, int]:
        """Get color for decision type"""
        if decision_type == 'allow':
            return self.config.success_color
        elif decision_type == 'deny':
            return self.config.error_color
        elif decision_type == 'limit':
            return self.config.warning_color
        else:
            return self.config.info_color
            
    def _get_severity_color(self, severity: int) -> Tuple[int, int, int]:
        """Get color for severity level"""
        if severity >= 8:
            return self.config.error_color
        elif severity >= 5:
            return self.config.warning_color
        else:
            return self.config.success_color
            
    def _get_asil_color(self, asil_level: AsilSafetyLevel) -> Tuple[int, int, int]:
        """Get color for ASIL level"""
        if asil_level == AsilSafetyLevel.ASIL_D:
            return self.config.success_color
        elif asil_level == AsilSafetyLevel.ASIL_C:
            return self.config.info_color
        elif asil_level == AsilSafetyLevel.ASIL_B:
            return self.config.warning_color
        else:
            return self.config.error_color


class SafetyLogger:
    """
    Safety decision and event logger
    Provides structured logging for safety analysis
    """
    
    def __init__(self, log_file: str = "/data/safety_log.jsonl"):
        self.log_file = log_file
        self.log_lock = threading.Lock()
        
    def log_safety_decision(self, decision: SafetyDecision):
        """Log a safety decision"""
        log_entry = {
            'timestamp': decision.timestamp,
            'event_type': 'safety_decision',
            'decision_type': decision.decision_type,
            'reason': decision.reason,
            'severity': decision.severity,
            'parameters': decision.parameters,
            'response_time_ms': decision.response_time_ms
        }
        self._write_log_entry(log_entry)
        
    def log_safety_status_change(self, old_status: Tc275SafetyStatus, new_status: Tc275SafetyStatus):
        """Log safety status change"""
        log_entry = {
            'timestamp': time.time(),
            'event_type': 'status_change',
            'old_status': old_status.name,
            'new_status': new_status.name
        }
        self._write_log_entry(log_entry)
        
    def log_health_alert(self, alert_type: str, alerts: List[str]):
        """Log health alerts"""
        log_entry = {
            'timestamp': time.time(),
            'event_type': 'health_alert',
            'alert_type': alert_type,
            'alerts': alerts
        }
        self._write_log_entry(log_entry)
        
    def _write_log_entry(self, entry: Dict):
        """Write log entry to file"""
        with self.log_lock:
            try:
                with open(self.log_file, 'a') as f:
                    json.dump(entry, f)
                    f.write('\n')
            except Exception as e:
                print(f"Error writing safety log: {e}")


def main():
    """Main function for standalone visualization testing"""
    from selfdrive.safety.tc275_safety_monitor import main as monitor_main
    
    # Create safety monitor
    monitor = Tc275SafetyMonitor()
    
    # Create visualizer
    visualizer = SafetyVisualizer()
    
    # Create logger
    logger = SafetyLogger()
    
    # Connect logger to monitor
    monitor.add_decision_callback(logger.log_safety_decision)
    monitor.add_alert_callback(logger.log_health_alert)
    
    try:
        # Start monitoring
        monitor.start_monitoring()
        
        # Start visualization
        visualizer.start_visualization(monitor)
        
        print("Safety monitoring and visualization started. Press Ctrl+C to stop.")
        
        # Keep running
        while True:
            time.sleep(1)
            
    except KeyboardInterrupt:
        print("\nStopping safety monitoring and visualization...")
    finally:
        monitor.stop_monitoring()
        visualizer.stop_visualization()


if __name__ == "__main__":
    main()