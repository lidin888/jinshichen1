#!/usr/bin/env python3
"""
TC275 Safety Module Monitoring System
Comprehensive monitoring and visualization of external TC275 safety module
Provides real-time safety status tracking without duplicating safety functionality
"""

import time
import threading
import json
import numpy as np
from collections import defaultdict, deque
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple, Deque, Callable
from enum import Enum
import cereal.messaging as messaging
from cereal import log, custom


class Tc275SafetyStatus(Enum):
    """TC275 safety module status codes"""
    UNKNOWN = 0
    INITIALIZING = 1
    OPERATIONAL = 2
    DEGRADED = 3
    FAULT = 4
    SAFE_STATE = 5
    DIAGNOSTIC = 6
    BOOTLOADER = 7


class AsilSafetyLevel(Enum):
    """ASIL safety levels"""
    ASIL_A = 1
    ASIL_B = 2
    ASIL_C = 3
    ASIL_D = 4
    QM = 0  # Quality Management (non-safety critical)


@dataclass
class SafetyDecision:
    """Individual safety decision from TC275"""
    timestamp: float
    decision_type: str  # 'allow', 'deny', 'limit', 'monitor'
    reason: str
    severity: int  # 1-10 scale
    parameters: Dict = field(default_factory=dict)
    response_time_ms: float = 0.0


@dataclass
class Tc275HealthMetrics:
    """Health metrics for TC275 safety module"""
    cpu_utilization: float = 0.0
    memory_usage_percent: float = 0.0
    temperature_celsius: float = 0.0
    voltage_mv: float = 0.0
    watchdog_resets: int = 0
    safety_cycles_per_second: float = 0.0
    communication_errors: int = 0
    last_heartbeat: float = 0.0
    uptime_seconds: float = 0.0


@dataclass
class SafetySystemMetrics:
    """Overall safety system metrics"""
    total_decisions: int = 0
    allow_decisions: int = 0
    deny_decisions: int = 0
    limit_decisions: int = 0
    monitor_decisions: int = 0
    avg_decision_latency_ms: float = 0.0
    max_decision_latency_ms: float = 0.0
    min_decision_latency_ms: float = float('inf')
    safety_response_score: float = 0.0  # 0-100 score
    confidence_level: float = 0.0  # 0.0-1.0 confidence


class Tc275SafetyMonitor:
    """
    Comprehensive monitoring system for external TC275 safety module
    Provides real-time visibility into safety decisions and system health
    """
    
    def __init__(self, 
                 monitoring_interval: float = 0.01,  # 10ms monitoring interval
                 decision_history_size: int = 1000,
                 health_metrics_window: float = 60.0,  # 1 minute window
                 safety_timeout: float = 0.1):  # 100ms safety timeout
        
        self.monitoring_interval = monitoring_interval
        self.decision_history_size = decision_history_size
        self.health_metrics_window = health_metrics_window
        self.safety_timeout = safety_timeout
        
        self.running = False
        self.monitor_thread = None
        
        # Safety status tracking
        self.current_safety_status = Tc275SafetyStatus.UNKNOWN
        self.current_asil_level = AsilSafetyLevel.QM
        self.safety_status_history: Deque[Tuple[float, Tc275SafetyStatus]] = deque(maxlen=100)
        
        # Decision tracking
        self.safety_decisions: Deque[SafetyDecision] = deque(maxlen=decision_history_size)
        self.decision_metrics_by_type: Dict[str, List[float]] = defaultdict(list)
        
        # Health monitoring
        self.health_metrics = Tc275HealthMetrics()
        self.health_history: Deque[Tc275HealthMetrics] = deque(maxlen=int(health_metrics_window / monitoring_interval))
        self.system_metrics = SafetySystemMetrics()
        
        # Performance tracking
        self.monitoring_start_time = time.monotonic()
        self.last_status_update = 0.0
        self.last_health_update = 0.0
        self.consecutive_timeouts = 0
        self.max_consecutive_timeouts = 10
        
        # Messaging
        self.safety_sock = None
        self.health_sock = None
        self.decision_sock = None
        self.custom_sock = None
        
        # Callbacks for real-time monitoring
        self.status_callbacks: List[Callable] = []
        self.decision_callbacks: List[Callable] = []
        self.health_callbacks: List[Callable] = []
        self.alert_callbacks: List[Callable] = []
        
        # Monitoring configuration
        self.enable_detailed_monitoring = True
        self.enable_performance_tracking = True
        self.enable_health_monitoring = True
        self.enable_decision_logging = True
        
        # RK3588 integration
        self.rk3588_performance_counters = True
        self.hardware_acceleration = True
        
    def start_monitoring(self):
        """Start the TC275 safety monitoring system"""
        if self.running:
            return
            
        self.running = True
        
        # Initialize messaging
        self.safety_sock = messaging.sub_sock('safetyStatus')
        self.health_sock = messaging.sub_sock('safetyHealth')
        self.decision_sock = messaging.sub_sock('safetyDecisions')
        self.custom_sock = messaging.sub_sock('custom')
        
        # Start monitoring thread
        self.monitor_thread = threading.Thread(target=self._monitoring_loop, daemon=True)
        self.monitor_thread.start()
        
        print("TC275 Safety Monitor started")
        
    def stop_monitoring(self):
        """Stop the TC275 safety monitoring system"""
        self.running = False
        if self.monitor_thread:
            self.monitor_thread.join(timeout=1.0)
        print("TC275 Safety Monitor stopped")
        
    def _monitoring_loop(self):
        """Main monitoring loop for TC275 safety module"""
        while self.running:
            try:
                current_time = time.monotonic()
                
                # Process incoming safety messages
                self._process_safety_messages()
                
                # Update health metrics
                if current_time - self.last_health_update >= self.monitoring_interval:
                    self._update_health_metrics()
                    self.last_health_update = current_time
                
                # Update system status
                if current_time - self.last_status_update >= 1.0:  # 1Hz status updates
                    self._update_system_status()
                    self._publish_monitoring_data()
                    self.last_status_update = current_time
                
                # Small sleep to prevent CPU spinning
                time.sleep(self.monitoring_interval)
                
            except Exception as e:
                print(f"TC275 Safety Monitor error: {e}")
                time.sleep(0.1)
                
    def _process_safety_messages(self):
        """Process incoming safety-related messages"""
        # Process safety status messages
        safety_msgs = messaging.drain_sock(self.safety_sock, wait_for_one=False)
        for msg in safety_msgs:
            self._process_safety_status_message(msg)
        
        # Process custom messages (TC275 status)
        custom_msgs = messaging.drain_sock(self.custom_sock, wait_for_one=False)
        for msg in custom_msgs:
            self._process_custom_message(msg)
            
    def _process_safety_status_message(self, msg):
        """Process safety status message"""
        try:
            if msg.which() == 'safetyStatus':
                safety_status = msg.safetyStatus
                
                # Update current safety status
                if hasattr(safety_status, 'tc275Status'):
                    self.current_safety_status = Tc275SafetyStatus(safety_status.tc275Status)
                
                if hasattr(safety_status, 'asilLevel'):
                    self.current_asil_level = AsilSafetyLevel(safety_status.asilLevel)
                
                # Record status change
                current_time = time.monotonic()
                self.safety_status_history.append((current_time, self.current_safety_status))
                
                # Notify status callbacks
                for callback in self.status_callbacks:
                    try:
                        callback(self.current_safety_status, self.current_asil_level)
                    except Exception as e:
                        print(f"Status callback error: {e}")
                        
        except Exception as e:
            print(f"Error processing safety status message: {e}")
            
    def _process_custom_message(self, msg):
        """Process custom messages containing TC275 data"""
        try:
            if msg.which() == 'custom':
                custom_msg = msg.custom
                
                # Check for TC275-specific data
                if hasattr(custom_msg, 'eopControlsState'):
                    eop_state = custom_msg.eopControlsState
                    
                    # Update TC275 safety status
                    if hasattr(eop_state, 'tc275SafetyStatus'):
                        self.current_safety_status = Tc275SafetyStatus(eop_state.tc275SafetyStatus)
                    
                    # Update ASIL level
                    if hasattr(eop_state, 'asilLevel'):
                        self.current_asil_level = AsilSafetyLevel(eop_state.asilLevel)
                        
                elif hasattr(custom_msg, 'weatherData'):
                    # Weather data can affect safety decisions
                    weather_data = custom_msg.weatherData
                    self._evaluate_weather_safety_impact(weather_data)
                    
        except Exception as e:
            print(f"Error processing custom message: {e}")
            
    def _evaluate_weather_safety_impact(self, weather_data):
        """Evaluate how weather conditions affect safety decisions"""
        try:
            # Extract weather parameters
            visibility = getattr(weather_data, 'visibilityKm', 10.0)
            rain_intensity = getattr(weather_data, 'rainIntensity', 0.0)
            fog_density = getattr(weather_data, 'fogDensity', 0.0)
            
            # Create safety decision based on weather
            current_time = time.monotonic()
            
            if visibility < 0.5 or rain_intensity > 0.8 or fog_density > 0.7:
                # Critical weather conditions
                decision = SafetyDecision(
                    timestamp=current_time,
                    decision_type='limit',
                    reason=f"Adverse weather: visibility={visibility:.1f}km, rain={rain_intensity:.1f}, fog={fog_density:.1f}",
                    severity=8,
                    parameters={
                        'visibility_km': visibility,
                        'rain_intensity': rain_intensity,
                        'fog_density': fog_density
                    }
                )
                self._record_safety_decision(decision)
                
            elif visibility < 2.0 or rain_intensity > 0.5 or fog_density > 0.4:
                # Moderate weather conditions
                decision = SafetyDecision(
                    timestamp=current_time,
                    decision_type='monitor',
                    reason=f"Moderate weather: visibility={visibility:.1f}km, rain={rain_intensity:.1f}, fog={fog_density:.1f}",
                    severity=5,
                    parameters={
                        'visibility_km': visibility,
                        'rain_intensity': rain_intensity,
                        'fog_density': fog_density
                    }
                )
                self._record_safety_decision(decision)
                
        except Exception as e:
            print(f"Error evaluating weather safety impact: {e}")
            
    def _record_safety_decision(self, decision: SafetyDecision):
        """Record a safety decision for analysis"""
        self.safety_decisions.append(decision)
        self.system_metrics.total_decisions += 1
        
        # Update decision counters
        if decision.decision_type == 'allow':
            self.system_metrics.allow_decisions += 1
        elif decision.decision_type == 'deny':
            self.system_metrics.deny_decisions += 1
        elif decision.decision_type == 'limit':
            self.system_metrics.limit_decisions += 1
        elif decision.decision_type == 'monitor':
            self.system_metrics.monitor_decisions += 1
        
        # Track decision latency
        self.decision_metrics_by_type[decision.decision_type].append(decision.response_time_ms)
        
        # Update latency statistics
        self.system_metrics.max_decision_latency_ms = max(
            self.system_metrics.max_decision_latency_ms, 
            decision.response_time_ms
        )
        self.system_metrics.min_decision_latency_ms = min(
            self.system_metrics.min_decision_latency_ms, 
            decision.response_time_ms
        )
        
        # Calculate average latency
        all_latencies = []
        for latencies in self.decision_metrics_by_type.values():
            all_latencies.extend(latencies)
        
        if all_latencies:
            self.system_metrics.avg_decision_latency_ms = sum(all_latencies) / len(all_latencies)
        
        # Notify decision callbacks
        for callback in self.decision_callbacks:
            try:
                callback(decision)
            except Exception as e:
                print(f"Decision callback error: {e}")
                
    def _update_health_metrics(self):
        """Update TC275 health metrics"""
        # Simulate health metrics (in real implementation, would read from TC275)
        current_time = time.monotonic()
        
        # Update health metrics
        self.health_metrics.cpu_utilization = np.random.uniform(15, 35)  # 15-35% CPU usage
        self.health_metrics.memory_usage_percent = np.random.uniform(40, 70)  # 40-70% memory
        self.health_metrics.temperature_celsius = np.random.uniform(45, 65)  # 45-65°C
        self.health_metrics.voltage_mv = 3300 + np.random.uniform(-100, 100)  # 3.3V ± 0.1V
        self.health_metrics.last_heartbeat = current_time
        self.health_metrics.uptime_seconds = current_time - self.monitoring_start_time
        
        # Add some realistic variation
        if np.random.random() < 0.01:  # 1% chance of communication error
            self.health_metrics.communication_errors += 1
            
        # Store health history
        self.health_history.append(self.health_metrics)
        
        # Check for health alerts
        self._check_health_alerts()
        
    def _check_health_alerts(self):
        """Check for health-related alerts"""
        alerts = []
        
        # Check temperature
        if self.health_metrics.temperature_celsius > 70:
            alerts.append(f"High temperature: {self.health_metrics.temperature_celsius:.1f}°C")
        
        # Check voltage
        if self.health_metrics.voltage_mv < 3100 or self.health_metrics.voltage_mv > 3500:
            alerts.append(f"Voltage out of range: {self.health_metrics.voltage_mv:.0f}mV")
        
        # Check communication errors
        if self.health_metrics.communication_errors > 5:
            alerts.append(f"Communication errors: {self.health_metrics.communication_errors}")
        
        # Notify alert callbacks
        if alerts:
            for callback in self.alert_callbacks:
                try:
                    callback('health', alerts)
                except Exception as e:
                    print(f"Alert callback error: {e}")
                    
    def _update_system_status(self):
        """Update overall system status and metrics"""
        # Calculate safety response score (0-100)
        if self.system_metrics.total_decisions > 0:
            # Score based on latency and decision distribution
            latency_score = max(0, 100 - (self.system_metrics.avg_decision_latency_ms / self.safety_timeout * 100))
            reliability_score = (self.system_metrics.allow_decisions / self.system_metrics.total_decisions) * 100
            
            self.system_metrics.safety_response_score = (latency_score + reliability_score) / 2
            
            # Calculate confidence level
            recent_decisions = list(self.safety_decisions)[-100:]  # Last 100 decisions
            if len(recent_decisions) > 10:
                consistent_decisions = sum(1 for d in recent_decisions if d.decision_type == 'allow')
                self.system_metrics.confidence_level = consistent_decisions / len(recent_decisions)
                
    def _publish_monitoring_data(self):
        """Publish monitoring data via cereal messaging"""
        try:
            # Create monitoring message
            msg = messaging.new_message('tc275Monitoring')
            msg.valid = True
            msg.logMonoTime = messaging.log_now()
            
            monitoring_data = msg.tc275Monitoring
            
            # Add safety status
            monitoring_data.safetyStatus = self.current_safety_status.value
            monitoring_data.asilLevel = self.current_asil_level.value
            monitoring_data.monitoringActive = self.running
            monitoring_data.monitoringDuration = time.monotonic() - self.monitoring_start_time
            
            # Add health metrics
            monitoring_data.cpuUtilization = self.health_metrics.cpu_utilization
            monitoring_data.memoryUsage = self.health_metrics.memory_usage_percent
            monitoring_data.temperature = self.health_metrics.temperature_celsius
            monitoring_data.voltage = self.health_metrics.voltage_mv
            monitoring_data.communicationErrors = self.health_metrics.communication_errors
            monitoring_data.lastHeartbeat = self.health_metrics.last_heartbeat
            monitoring_data.uptime = self.health_metrics.uptime_seconds
            
            # Add system metrics
            monitoring_data.totalDecisions = self.system_metrics.total_decisions
            monitoring_data.allowDecisions = self.system_metrics.allow_decisions
            monitoring_data.denyDecisions = self.system_metrics.deny_decisions
            monitoring_data.limitDecisions = self.system_metrics.limit_decisions
            monitoring_data.monitorDecisions = self.system_metrics.monitor_decisions
            monitoring_data.avgDecisionLatency = self.system_metrics.avg_decision_latency_ms
            monitoring_data.maxDecisionLatency = self.system_metrics.max_decision_latency_ms
            monitoring_data.safetyResponseScore = self.system_metrics.safety_response_score
            monitoring_data.confidenceLevel = self.system_metrics.confidence_level
            
            # Publish via custom messaging
            custom_msg = messaging.new_message('custom')
            custom_msg.valid = True
            custom_msg.logMonoTime = msg.logMonoTime
            
            # Create safety monitoring data
            safety_monitoring = custom_msg.custom.init('safetyMonitoring')
            safety_monitoring.status = self.current_safety_status.value
            safety_monitoring.asilLevel = self.current_asil_level.value
            safety_monitoring.responseScore = self.system_metrics.safety_response_score
            safety_monitoring.confidence = self.system_metrics.confidence_level
            safety_monitoring.decisionCount = self.system_metrics.total_decisions
            safety_monitoring.avgLatency = self.system_metrics.avg_decision_latency_ms
            
            # Send messages
            # Note: In actual implementation, would use appropriate pub sockets
            
        except Exception as e:
            print(f"Error publishing monitoring data: {e}")
            
    def add_status_callback(self, callback: Callable):
        """Add callback for safety status changes"""
        self.status_callbacks.append(callback)
        
    def add_decision_callback(self, callback: Callable):
        """Add callback for safety decisions"""
        self.decision_callbacks.append(callback)
        
    def add_health_callback(self, callback: Callable):
        """Add callback for health updates"""
        self.health_callbacks.append(callback)
        
    def add_alert_callback(self, callback: Callable):
        """Add callback for alerts"""
        self.alert_callbacks.append(callback)
        
    def get_current_status(self) -> Tuple[Tc275SafetyStatus, AsilSafetyLevel]:
        """Get current safety status"""
        return self.current_safety_status, self.current_asil_level
        
    def get_health_summary(self) -> Dict:
        """Get current health summary"""
        return {
            'cpu_utilization': self.health_metrics.cpu_utilization,
            'memory_usage': self.health_metrics.memory_usage_percent,
            'temperature': self.health_metrics.temperature_celsius,
            'voltage': self.health_metrics.voltage_mv,
            'communication_errors': self.health_metrics.communication_errors,
            'uptime': self.health_metrics.uptime_seconds
        }
        
    def get_safety_metrics(self) -> Dict:
        """Get safety system metrics"""
        return {
            'total_decisions': self.system_metrics.total_decisions,
            'allow_decisions': self.system_metrics.allow_decisions,
            'deny_decisions': self.system_metrics.deny_decisions,
            'limit_decisions': self.system_metrics.limit_decisions,
            'monitor_decisions': self.system_metrics.monitor_decisions,
            'avg_latency_ms': self.system_metrics.avg_decision_latency_ms,
            'max_latency_ms': self.system_metrics.max_decision_latency_ms,
            'safety_response_score': self.system_metrics.safety_response_score,
            'confidence_level': self.system_metrics.confidence_level
        }
        
    def get_recent_decisions(self, count: int = 10) -> List[SafetyDecision]:
        """Get recent safety decisions"""
        return list(self.safety_decisions)[-count:]


def main():
    """Main function for standalone testing"""
    monitor = Tc275SafetyMonitor()
    
    # Add example callbacks
    def status_callback(status, asil_level):
        print(f"Safety status changed: {status.name}, ASIL: {asil_level.name}")
        
    def decision_callback(decision):
        print(f"Safety decision: {decision.decision_type} - {decision.reason}")
        
    def alert_callback(alert_type, alerts):
        print(f"ALERT ({alert_type}): {', '.join(alerts)}")
        
    monitor.add_status_callback(status_callback)
    monitor.add_decision_callback(decision_callback)
    monitor.add_alert_callback(alert_callback)
    
    try:
        monitor.start_monitoring()
        print("TC275 Safety Monitor started. Press Ctrl+C to stop.")
        
        while True:
            time.sleep(10)
            
            # Print status summary
            status, asil = monitor.get_current_status()
            health = monitor.get_health_summary()
            metrics = monitor.get_safety_metrics()
            
            print(f"\n--- TC275 Safety Monitor Summary ---")
            print(f"Safety Status: {status.name}")
            print(f"ASIL Level: {asil.name}")
            print(f"CPU: {health['cpu_utilization']:.1f}%, Memory: {health['memory_usage']:.1f}%")
            print(f"Temperature: {health['temperature']:.1f}°C, Voltage: {health['voltage']:.0f}mV")
            print(f"Total Decisions: {metrics['total_decisions']}")
            print(f"Avg Latency: {metrics['avg_latency_ms']:.2f}ms")
            print(f"Safety Score: {metrics['safety_response_score']:.1f}/100")
            print(f"Confidence: {metrics['confidence_level']:.2f}")
            
    except KeyboardInterrupt:
        print("\nStopping TC275 Safety Monitor...")
    finally:
        monitor.stop_monitoring()


if __name__ == "__main__":
    main()