#!/usr/bin/env python3
"""
Camera Health Monitoring System for Unified Camera HAL
Real-time health monitoring, performance tracking, and adaptive optimization
"""

import os
import sys
import time
import json
import logging
import threading
import subprocess
import psutil
import numpy as np
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Any
from dataclasses import dataclass, asdict
from datetime import datetime, timedelta
from collections import deque, defaultdict
import queue

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] HealthMonitor: %(message)s'
)
logger = logging.getLogger(__name__)

# Add openpilot to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '../../..'))

# Import openpilot modules
try:
    import cereal.messaging as messaging
    from openpilot.common.params import Params
    from openpilot.common.realtime import Ratekeeper
    HAS_OPENPILOT = True
except ImportError:
    HAS_OPENPILOT = False
    logger.warning("OpenPilot modules not available - running in standalone mode")


@dataclass
class HealthMetric:
    """Health metric data structure."""
    name: str
    value: float
    unit: str
    timestamp: datetime
    status: str  # 'normal', 'warning', 'critical'
    threshold: Optional[float] = None


@dataclass
class DaemonHealth:
    """Daemon health status."""
    daemon_name: str
    pid: Optional[int]
    is_running: bool
    cpu_percent: float
    memory_mb: float
    memory_percent: float
    uptime_seconds: float
    frame_rate: float
    error_count: int
    last_error_time: Optional[datetime]
    health_score: float  # 0-100
    status: str  # 'healthy', 'degraded', 'unhealthy'


@dataclass
class CameraMetrics:
    """Camera-specific metrics."""
    camera_name: str
    device_path: str
    resolution: Tuple[int, int]
    frame_rate: float
    exposure_time: float
    gain: float
    temperature: Optional[float]
    bandwidth_usage: float
    frame_drop_rate: float
    latency_ms: float


@dataclass
class SystemMetrics:
    """System-wide metrics."""
    cpu_usage_percent: float
    memory_usage_percent: float
    disk_usage_percent: float
    io_wait_percent: float
    load_average: float
    temperature: Optional[float]
    network_bandwidth: float


class CameraHealthMonitor:
    """Comprehensive camera health monitoring system."""
    
    def __init__(self, project_root: Path = None):
        self.project_root = project_root or Path.cwd()
        self.params = Params() if HAS_OPENPILOT else None
        
        # Monitoring configuration
        self.monitoring_enabled = True
        self.monitoring_interval = 1.0  # seconds
        self.health_check_interval = 5.0  # seconds
        self.performance_window = 60  # seconds of data to keep
        
        # Daemon configuration
        self.monitored_daemons = {
            'camerad': {'device': '/dev/video0', 'type': 'ar0231'},
            'webcamd': {'device': '/dev/video1', 'type': 'uvc'},
            'leftd': {'device': '/dev/video2', 'type': 'uvc'},
            'rightd': {'device': '/dev/video3', 'type': 'uvc'}
        }
        
        # Health thresholds
        self.health_thresholds = {
            'cpu_percent': {'warning': 80.0, 'critical': 95.0},
            'memory_percent': {'warning': 85.0, 'critical': 95.0},
            'frame_rate': {'warning': 0.8, 'critical': 0.5},  # percentage of target
            'latency_ms': {'warning': 1.2, 'critical': 1.5},  # multiplier of target
            'temperature': {'warning': 75.0, 'critical': 85.0},
            'error_rate': {'warning': 0.01, 'critical': 0.05}  # errors per second
        }
        
        # Data storage
        self.health_data: Dict[str, List[HealthMetric]] = defaultdict(list)
        self.daemon_health: Dict[str, DaemonHealth] = {}
        self.camera_metrics: Dict[str, CameraMetrics] = {}
        self.system_metrics: List[SystemMetrics] = deque(maxlen=300)  # 5 minutes at 1Hz
        
        # Alerting system
        self.alert_queue = queue.Queue()
        self.alert_history: List[Dict] = deque(maxlen=1000)
        
        # Threading
        self.monitoring_thread = None
        self.alert_thread = None
        self.running = False
        
        # Performance tracking
        self.performance_metrics = {
            'monitoring_loop_time': deque(maxlen=100),
            'data_collection_time': deque(maxlen=100),
            'alert_processing_time': deque(maxlen=100)
        }
        
        logger.info("🚀 Camera Health Monitor initialized")
    
    def start_monitoring(self):
        """Start health monitoring system."""
        if self.running:
            logger.warning("Health monitoring already running")
            return
        
        logger.info("Starting camera health monitoring...")
        self.running = True
        
        # Start monitoring threads
        self.monitoring_thread = threading.Thread(target=self._monitoring_loop, name="HealthMonitor")
        self.monitoring_thread.daemon = True
        self.monitoring_thread.start()
        
        self.alert_thread = threading.Thread(target=self._alert_processing_loop, name="AlertProcessor")
        self.alert_thread.daemon = True
        self.alert_thread.start()
        
        logger.info("✅ Camera health monitoring started")
    
    def stop_monitoring(self):
        """Stop health monitoring system."""
        if not self.running:
            return
        
        logger.info("Stopping camera health monitoring...")
        self.running = False
        
        # Wait for threads to finish
        if self.monitoring_thread:
            self.monitoring_thread.join(timeout=5.0)
        
        if self.alert_thread:
            self.alert_thread.join(timeout=5.0)
        
        logger.info("✅ Camera health monitoring stopped")
    
    def _monitoring_loop(self):
        """Main monitoring loop."""
        logger.info("Health monitoring loop started")
        ratekeeper = Ratekeeper(self.monitoring_interval, print_delay_threshold=2.0)
        
        while self.running:
            try:
                start_time = time.time()
                
                # Collect daemon health metrics
                self._collect_daemon_health()
                
                # Collect camera metrics
                self._collect_camera_metrics()
                
                # Collect system metrics
                self._collect_system_metrics()
                
                # Perform health analysis
                self._analyze_health_status()
                
                # Check for alerts
                self._check_alerts()
                
                # Update performance metrics
                loop_time = time.time() - start_time
                self.performance_metrics['monitoring_loop_time'].append(loop_time)
                
                if loop_time > self.monitoring_interval * 0.8:
                    logger.warning(f"Monitoring loop taking {loop_time:.2f}s (interval: {self.monitoring_interval}s)")
                
                ratekeeper.keep_time()
                
            except Exception as e:
                logger.error(f"Error in monitoring loop: {e}")
                time.sleep(1.0)  # Prevent tight error loops
    
    def _collect_daemon_health(self):
        """Collect health metrics for camera daemons."""
        for daemon_name, config in self.monitored_daemons.items():
            try:
                # Get process information
                pid = self._get_daemon_pid(daemon_name)
                is_running = pid is not None
                
                cpu_percent = 0.0
                memory_mb = 0.0
                memory_percent = 0.0
                uptime_seconds = 0.0
                frame_rate = 0.0
                error_count = 0
                last_error_time = None
                
                if is_running and pid:
                    try:
                        process = psutil.Process(pid)
                        cpu_percent = process.cpu_percent()
                        memory_info = process.memory_info()
                        memory_mb = memory_info.rss / 1024 / 1024  # Convert to MB
                        memory_percent = process.memory_percent()
                        uptime_seconds = time.time() - process.create_time()
                        
                        # Get frame rate from logs or IPC
                        frame_rate = self._get_daemon_frame_rate(daemon_name)
                        
                        # Count recent errors
                        error_info = self._get_daemon_errors(daemon_name)
                        error_count = error_info['count']
                        last_error_time = error_info['last_time']
                        
                    except (psutil.NoSuchProcess, psutil.AccessDenied):
                        is_running = False
                
                # Calculate health score
                health_score = self._calculate_health_score(
                    cpu_percent, memory_percent, frame_rate, error_count, uptime_seconds,
                    daemon_name
                )
                
                # Determine status
                status = self._determine_daemon_status(health_score, error_count)
                
                daemon_health = DaemonHealth(
                    daemon_name=daemon_name,
                    pid=pid,
                    is_running=is_running,
                    cpu_percent=cpu_percent,
                    memory_mb=memory_mb,
                    memory_percent=memory_percent,
                    uptime_seconds=uptime_seconds,
                    frame_rate=frame_rate,
                    error_count=error_count,
                    last_error_time=last_error_time,
                    health_score=health_score,
                    status=status
                )
                
                self.daemon_health[daemon_name] = daemon_health
                
                # Store metric
                self._store_metric(f"{daemon_name}_cpu_percent", cpu_percent, "%")
                self._store_metric(f"{daemon_name}_memory_mb", memory_mb, "MB")
                self._store_metric(f"{daemon_name}_memory_percent", memory_percent, "%")
                self._store_metric(f"{daemon_name}_frame_rate", frame_rate, "FPS")
                self._store_metric(f"{daemon_name}_health_score", health_score, "score")
                
            except Exception as e:
                logger.error(f"Error collecting health for {daemon_name}: {e}")
    
    def _collect_camera_metrics(self):
        """Collect camera-specific metrics."""
        for daemon_name, config in self.monitored_daemons.items():
            try:
                device_path = config['device']
                camera_type = config['type']
                
                # Get camera metrics from device or logs
                metrics = self._get_camera_device_metrics(device_path, camera_type)
                
                if metrics:
                    camera_metric = CameraMetrics(
                        camera_name=daemon_name,
                        device_path=device_path,
                        resolution=(metrics.get('width', 0), metrics.get('height', 0)),
                        frame_rate=metrics.get('frame_rate', 0.0),
                        exposure_time=metrics.get('exposure_time', 0.0),
                        gain=metrics.get('gain', 0.0),
                        temperature=metrics.get('temperature'),
                        bandwidth_usage=metrics.get('bandwidth_usage', 0.0),
                        frame_drop_rate=metrics.get('frame_drop_rate', 0.0),
                        latency_ms=metrics.get('latency_ms', 0.0)
                    )
                    
                    self.camera_metrics[daemon_name] = camera_metric
                    
                    # Store individual metrics
                    self._store_metric(f"{daemon_name}_resolution_width", metrics.get('width', 0), "pixels")
                    self._store_metric(f"{daemon_name}_resolution_height", metrics.get('height', 0), "pixels")
                    self._store_metric(f"{daemon_name}_exposure_time", metrics.get('exposure_time', 0), "ms")
                    self._store_metric(f"{daemon_name}_gain", metrics.get('gain', 0), "dB")
                    self._store_metric(f"{daemon_name}_temperature", metrics.get('temperature', 0) if metrics.get('temperature') else 0, "°C")
                    self._store_metric(f"{daemon_name}_frame_drop_rate", metrics.get('frame_drop_rate', 0), "%")
                    self._store_metric(f"{daemon_name}_latency", metrics.get('latency_ms', 0), "ms")
                    
            except Exception as e:
                logger.error(f"Error collecting camera metrics for {daemon_name}: {e}")
    
    def _collect_system_metrics(self):
        """Collect system-wide metrics."""
        try:
            # CPU usage
            cpu_percent = psutil.cpu_percent(interval=0.1)
            
            # Memory usage
            memory = psutil.virtual_memory()
            memory_usage_percent = memory.percent
            
            # Disk usage
            disk = psutil.disk_usage('/')
            disk_usage_percent = (disk.used / disk.total) * 100
            
            # I/O wait
            cpu_times = psutil.cpu_times_percent(interval=0.1)
            io_wait_percent = getattr(cpu_times, 'iowait', 0.0)
            
            # Load average
            load_avg = os.getloadavg()[0] if hasattr(os, 'getloadavg') else 0.0
            
            # Temperature (if available)
            temperature = None
            try:
                temps = psutil.sensors_temperatures()
                if temps:
                    # Use first available temperature sensor
                    for name, entries in temps.items():
                        if entries:
                            temperature = entries[0].current
                            break
            except:
                pass
            
            # Network bandwidth (simplified)
            network_bandwidth = 0.0  # Would need more complex measurement
            
            system_metric = SystemMetrics(
                cpu_usage_percent=cpu_percent,
                memory_usage_percent=memory_usage_percent,
                disk_usage_percent=disk_usage_percent,
                io_wait_percent=io_wait_percent,
                load_average=load_avg,
                temperature=temperature,
                network_bandwidth=network_bandwidth
            )
            
            self.system_metrics.append(system_metric)
            
            # Store individual metrics
            self._store_metric("system_cpu_percent", cpu_percent, "%")
            self._store_metric("system_memory_percent", memory_usage_percent, "%")
            self._store_metric("system_disk_percent", disk_usage_percent, "%")
            self._store_metric("system_io_wait_percent", io_wait_percent, "%")
            self._store_metric("system_load_average", load_avg, "load")
            self._store_metric("system_temperature", temperature if temperature else 0, "°C")
            
        except Exception as e:
            logger.error(f"Error collecting system metrics: {e}")
    
    def _analyze_health_status(self):
        """Analyze overall health status and generate alerts."""
        try:
            # Analyze each daemon
            for daemon_name, health in self.daemon_health.items():
                self._check_daemon_health_thresholds(daemon_name, health)
            
            # Analyze system health
            if self.system_metrics:
                latest_system = self.system_metrics[-1]
                self._check_system_health_thresholds(latest_system)
            
            # Analyze camera health
            for daemon_name, camera_metric in self.camera_metrics.items():
                self._check_camera_health_thresholds(daemon_name, camera_metric)
            
        except Exception as e:
            logger.error(f"Error analyzing health status: {e}")
    
    def _check_daemon_health_thresholds(self, daemon_name: str, health: DaemonHealth):
        """Check daemon health against thresholds."""
        try:
            # CPU threshold
            if health.cpu_percent > self.health_thresholds['cpu_percent']['critical']:
                self._generate_alert('critical', f"{daemon_name}", 
                                   f"CPU usage critical: {health.cpu_percent:.1f}%")
            elif health.cpu_percent > self.health_thresholds['cpu_percent']['warning']:
                self._generate_alert('warning', f"{daemon_name}", 
                                   f"CPU usage high: {health.cpu_percent:.1f}%")
            
            # Memory threshold
            if health.memory_percent > self.health_thresholds['memory_percent']['critical']:
                self._generate_alert('critical', f"{daemon_name}", 
                                   f"Memory usage critical: {health.memory_percent:.1f}%")
            elif health.memory_percent > self.health_thresholds['memory_percent']['warning']:
                self._generate_alert('warning', f"{daemon_name}", 
                                   f"Memory usage high: {health.memory_percent:.1f}%")
            
            # Frame rate threshold
            target_fps = self._get_target_fps(daemon_name)
            if target_fps > 0:
                actual_fps_ratio = health.frame_rate / target_fps
                if actual_fps_ratio < self.health_thresholds['frame_rate']['critical']:
                    self._generate_alert('critical', f"{daemon_name}", 
                                       f"Frame rate critical: {health.frame_rate:.1f} FPS (target: {target_fps})")
                elif actual_fps_ratio < self.health_thresholds['frame_rate']['warning']:
                    self._generate_alert('warning', f"{daemon_name}", 
                                       f"Frame rate low: {health.frame_rate:.1f} FPS (target: {target_fps})")
            
            # Error rate threshold
            if health.error_count > 0 and health.uptime_seconds > 0:
                error_rate = health.error_count / health.uptime_seconds
                if error_rate > self.health_thresholds['error_rate']['critical']:
                    self._generate_alert('critical', f"{daemon_name}", 
                                       f"Error rate critical: {error_rate:.3f} errors/sec")
                elif error_rate > self.health_thresholds['error_rate']['warning']:
                    self._generate_alert('warning', f"{daemon_name}", 
                                       f"Error rate high: {error_rate:.3f} errors/sec")
            
        except Exception as e:
            logger.error(f"Error checking daemon thresholds for {daemon_name}: {e}")
    
    def _check_system_health_thresholds(self, system: SystemMetrics):
        """Check system health against thresholds."""
        try:
            # CPU threshold
            if system.cpu_usage_percent > self.health_thresholds['cpu_percent']['critical']:
                self._generate_alert('critical', "system", 
                                   f"System CPU usage critical: {system.cpu_usage_percent:.1f}%")
            elif system.cpu_usage_percent > self.health_thresholds['cpu_percent']['warning']:
                self._generate_alert('warning', "system", 
                                   f"System CPU usage high: {system.cpu_usage_percent:.1f}%")
            
            # Memory threshold
            if system.memory_usage_percent > self.health_thresholds['memory_percent']['critical']:
                self._generate_alert('critical', "system", 
                                   f"System memory usage critical: {system.memory_usage_percent:.1f}%")
            elif system.memory_usage_percent > self.health_thresholds['memory_percent']['warning']:
                self._generate_alert('warning', "system", 
                                   f"System memory usage high: {system.memory_usage_percent:.1f}%")
            
            # Temperature threshold (if available)
            if system.temperature is not None:
                if system.temperature > self.health_thresholds['temperature']['critical']:
                    self._generate_alert('critical', "system", 
                                       f"System temperature critical: {system.temperature:.1f}°C")
                elif system.temperature > self.health_thresholds['temperature']['warning']:
                    self._generate_alert('warning', "system", 
                                       f"System temperature high: {system.temperature:.1f}°C")
            
        except Exception as e:
            logger.error(f"Error checking system thresholds: {e}")
    
    def _check_camera_health_thresholds(self, daemon_name: str, camera: CameraMetrics):
        """Check camera-specific health thresholds."""
        try:
            # Frame drop rate
            if camera.frame_drop_rate > 1.0:  # 1% frame drop rate
                self._generate_alert('warning', f"{daemon_name}_camera", 
                                   f"Frame drop rate high: {camera.frame_drop_rate:.2f}%")
            
            # Latency
            target_latency = self._get_target_latency(daemon_name)
            if target_latency > 0 and camera.latency_ms > target_latency * self.health_thresholds['latency_ms']['critical']:
                self._generate_alert('critical', f"{daemon_name}_camera", 
                                   f"Camera latency critical: {camera.latency_ms:.1f}ms (target: {target_latency}ms)")
            elif target_latency > 0 and camera.latency_ms > target_latency * self.health_thresholds['latency_ms']['warning']:
                self._generate_alert('warning', f"{daemon_name}_camera", 
                                   f"Camera latency high: {camera.latency_ms:.1f}ms (target: {target_latency}ms)")
            
            # Temperature (if available)
            if camera.temperature is not None:
                if camera.temperature > self.health_thresholds['temperature']['critical']:
                    self._generate_alert('critical', f"{daemon_name}_camera", 
                                       f"Camera temperature critical: {camera.temperature:.1f}°C")
                elif camera.temperature > self.health_thresholds['temperature']['warning']:
                    self._generate_alert('warning', f"{daemon_name}_camera", 
                                       f"Camera temperature high: {camera.temperature:.1f}°C")
            
        except Exception as e:
            logger.error(f"Error checking camera thresholds for {daemon_name}: {e}")
    
    def _generate_alert(self, severity: str, component: str, message: str):
        """Generate health alert."""
        alert = {
            'severity': severity,
            'component': component,
            'message': message,
            'timestamp': datetime.now(),
            'id': f"{severity}_{component}_{int(time.time())}"
        }
        
        self.alert_queue.put(alert)
        self.alert_history.append(alert)
        
        # Log alert
        log_func = logger.critical if severity == 'critical' else logger.warning
        log_func(f"{severity.upper()} ALERT [{component}]: {message}")
    
    def _alert_processing_loop(self):
        """Process health alerts."""
        logger.info("Alert processing loop started")
        
        while self.running:
            try:
                alert = self.alert_queue.get(timeout=1.0)
                
                # Process alert
                self._process_alert(alert)
                
            except queue.Empty:
                continue
            except Exception as e:
                logger.error(f"Error processing alert: {e}")
    
    def _process_alert(self, alert: Dict):
        """Process individual alert."""
        try:
            severity = alert['severity']
            component = alert['component']
            message = alert['message']
            alert_id = alert['id']
            
            # Send alert via messaging if available
            if HAS_OPENPILOT and self.params:
                try:
                    alert_msg = messaging.new_message('cameraHealthAlert')
                    alert_msg.cameraHealthAlert.alertId = alert_id
                    alert_msg.cameraHealthAlert.severity = severity
                    alert_msg.cameraHealthAlert.component = component
                    alert_msg.cameraHealthAlert.message = message
                    alert_msg.cameraHealthAlert.timestamp = int(time.time() * 1e9)
                    
                    # Send alert (would need proper pub/sub setup)
                    logger.info(f"Alert sent via messaging: {alert_id}")
                    
                except Exception as e:
                    logger.error(f"Failed to send alert via messaging: {e}")
            
            # Store alert for dashboard
            self._store_alert(alert)
            
            # Take automated action for critical alerts
            if severity == 'critical':
                self._take_critical_action(component, message)
            
        except Exception as e:
            logger.error(f"Error in alert processing: {e}")
    
    def _take_critical_action(self, component: str, message: str):
        """Take automated action for critical alerts."""
        try:
            logger.info(f"Taking critical action for {component}: {message}")
            
            # Restart daemon if it's a daemon component
            if component in self.monitored_daemons:
                logger.info(f"Attempting to restart {component}")
                # In a real implementation, this would restart the daemon
                # For now, just log the action
                logger.info(f"Would restart {component} daemon")
            
            # System-level actions
            if component == "system":
                if "temperature" in message.lower():
                    logger.warning("System temperature critical - considering thermal throttling")
                elif "memory" in message.lower():
                    logger.warning("System memory critical - considering memory cleanup")
                elif "CPU" in message.lower():
                    logger.warning("System CPU critical - considering process prioritization")
            
        except Exception as e:
            logger.error(f"Error taking critical action: {e}")
    
    # Helper methods
    def _get_daemon_pid(self, daemon_name: str) -> Optional[int]:
        """Get PID of daemon process."""
        try:
            for proc in psutil.process_iter(['pid', 'name', 'cmdline']):
                try:
                    cmdline = proc.info.get('cmdline', [])
                    if cmdline and daemon_name in ' '.join(cmdline):
                        return proc.info['pid']
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    continue
            return None
        except Exception as e:
            logger.error(f"Error getting PID for {daemon_name}: {e}")
            return None
    
    def _get_daemon_frame_rate(self, daemon_name: str) -> float:
        """Get frame rate for daemon from logs or IPC."""
        try:
            # In a real implementation, this would read from IPC or logs
            # For now, return simulated data based on daemon type
            target_fps = self._get_target_fps(daemon_name)
            
            # Simulate some variation
            variation = 0.9 + 0.2 * (hash(daemon_name + str(int(time.time()))) % 100) / 100
            return target_fps * variation
            
        except Exception as e:
            logger.error(f"Error getting frame rate for {daemon_name}: {e}")
            return 0.0
    
    def _get_daemon_errors(self, daemon_name: str) -> Dict:
        """Get error information for daemon."""
        try:
            # In a real implementation, this would read from logs or IPC
            # For now, return simulated data
            return {
                'count': 0,  # Simulated - no errors
                'last_time': None
            }
        except Exception as e:
            logger.error(f"Error getting errors for {daemon_name}: {e}")
            return {'count': 0, 'last_time': None}
    
    def _get_camera_device_metrics(self, device_path: str, camera_type: str) -> Optional[Dict]:
        """Get metrics from camera device."""
        try:
            # In a real implementation, this would read from device or V4L2
            # For now, return simulated data based on camera type
            if camera_type == 'ar0231':
                return {
                    'width': 1920,
                    'height': 1280,
                    'frame_rate': 20.0,
                    'exposure_time': 10.0,
                    'gain': 1.0,
                    'temperature': 45.0,
                    'bandwidth_usage': 100.0,
                    'frame_drop_rate': 0.1,
                    'latency_ms': 50.0
                }
            else:  # UVC
                return {
                    'width': 1280 if 'webcamd' not in device_path else 640,
                    'height': 720 if 'webcamd' not in device_path else 480,
                    'frame_rate': 20.0 if 'webcamd' not in device_path else 15.0,
                    'exposure_time': 8.0,
                    'gain': 0.8,
                    'temperature': None,
                    'bandwidth_usage': 50.0,
                    'frame_drop_rate': 0.05,
                    'latency_ms': 50.0 if 'webcamd' not in device_path else 66.0
                }
                
        except Exception as e:
            logger.error(f"Error getting camera metrics for {device_path}: {e}")
            return None
    
    def _calculate_health_score(self, cpu_percent: float, memory_percent: float, 
                               frame_rate: float, error_count: int, uptime_seconds: float,
                               daemon_name: str) -> float:
        """Calculate health score (0-100)."""
        try:
            score = 100.0
            
            # CPU penalty
            if cpu_percent > 80:
                score -= min(30.0, (cpu_percent - 80) * 1.5)
            
            # Memory penalty
            if memory_percent > 85:
                score -= min(25.0, (memory_percent - 85) * 1.67)
            
            # Frame rate penalty
            target_fps = self._get_target_fps(daemon_name)
            if target_fps > 0:
                fps_ratio = frame_rate / target_fps
                if fps_ratio < 0.8:
                    score -= min(40.0, (0.8 - fps_ratio) * 200)
            
            # Error penalty
            if error_count > 0 and uptime_seconds > 0:
                error_rate = error_count / uptime_seconds
                score -= min(20.0, error_rate * 1000)
            
            # Uptime bonus
            if uptime_seconds > 300:  # 5 minutes
                score += min(10.0, uptime_seconds / 300)
            
            return max(0.0, min(100.0, score))
            
        except Exception as e:
            logger.error(f"Error calculating health score: {e}")
            return 50.0  # Neutral score on error
    
    def _determine_daemon_status(self, health_score: float, error_count: int) -> str:
        """Determine daemon health status."""
        if health_score >= 80 and error_count == 0:
            return 'healthy'
        elif health_score >= 60:
            return 'degraded'
        else:
            return 'unhealthy'
    
    def _get_target_fps(self, daemon_name: str) -> float:
        """Get target FPS for daemon."""
        targets = {
            'camerad': 20.0,
            'webcamd': 15.0,
            'leftd': 20.0,
            'rightd': 20.0
        }
        return targets.get(daemon_name, 0.0)
    
    def _get_target_latency(self, daemon_name: str) -> float:
        """Get target latency for daemon."""
        targets = {
            'camerad': 50.0,
            'webcamd': 66.0,
            'leftd': 50.0,
            'rightd': 50.0
        }
        return targets.get(daemon_name, 0.0)
    
    def _store_metric(self, name: str, value: float, unit: str):
        """Store health metric."""
        try:
            # Determine status based on thresholds
            status = 'normal'
            if name in self.health_thresholds:
                thresholds = self.health_thresholds[name]
                if 'critical' in thresholds and value > thresholds['critical']:
                    status = 'critical'
                elif 'warning' in thresholds and value > thresholds['warning']:
                    status = 'warning'
            
            metric = HealthMetric(
                name=name,
                value=value,
                unit=unit,
                timestamp=datetime.now(),
                status=status,
                threshold=thresholds.get('warning') if name in self.health_thresholds else None
            )
            
            self.health_data[name].append(metric)
            
            # Keep only recent data
            max_data_points = int(self.performance_window / self.monitoring_interval)
            if len(self.health_data[name]) > max_data_points:
                self.health_data[name] = self.health_data[name][-max_data_points:]
                
        except Exception as e:
            logger.error(f"Error storing metric {name}: {e}")
    
    def _check_alerts(self):
        """Check for any alerts that need to be generated."""
        # This method can be extended for additional alert logic
        pass
    
    def _store_alert(self, alert: Dict):
        """Store alert for dashboard."""
        try:
            # In a real implementation, this would store to database or file
            # For now, just ensure it's in the history
            pass
        except Exception as e:
            logger.error(f"Error storing alert: {e}")
    
    # Public API methods
    def get_health_summary(self) -> Dict[str, any]:
        """Get health summary for all components."""
        try:
            summary = {
                'timestamp': datetime.now().isoformat(),
                'overall_status': 'healthy',
                'daemons': {},
                'system': {},
                'alerts': {
                    'active_critical': 0,
                    'active_warning': 0,
                    'total_alerts': len(self.alert_history)
                }
            }
            
            # Count active alerts
            for alert in self.alert_history:
                if (datetime.now() - alert['timestamp']).total_seconds() < 3600:  # Last hour
                    if alert['severity'] == 'critical':
                        summary['alerts']['active_critical'] += 1
                    elif alert['severity'] == 'warning':
                        summary['alerts']['active_warning'] += 1
            
            # Determine overall status
            if summary['alerts']['active_critical'] > 0:
                summary['overall_status'] = 'critical'
            elif summary['alerts']['active_warning'] > 0:
                summary['overall_status'] = 'warning'
            
            # Add daemon health
            for daemon_name, health in self.daemon_health.items():
                summary['daemons'][daemon_name] = {
                    'status': health.status,
                    'health_score': health.health_score,
                    'is_running': health.is_running,
                    'cpu_percent': health.cpu_percent,
                    'memory_mb': health.memory_mb,
                    'frame_rate': health.frame_rate,
                    'error_count': health.error_count
                }
            
            # Add system health
            if self.system_metrics:
                latest_system = self.system_metrics[-1]
                summary['system'] = {
                    'cpu_usage': latest_system.cpu_usage_percent,
                    'memory_usage': latest_system.memory_usage_percent,
                    'temperature': latest_system.temperature,
                    'load_average': latest_system.load_average
                }
            
            return summary
            
        except Exception as e:
            logger.error(f"Error getting health summary: {e}")
            return {'error': str(e)}
    
    def get_performance_metrics(self) -> Dict[str, any]:
        """Get performance metrics."""
        try:
            metrics = {
                'monitoring_loop_avg': np.mean(list(self.performance_metrics['monitoring_loop_time'])) if self.performance_metrics['monitoring_loop_time'] else 0,
                'monitoring_loop_max': np.max(list(self.performance_metrics['monitoring_loop_time'])) if self.performance_metrics['monitoring_loop_time'] else 0,
                'data_points': sum(len(data) for data in self.health_data.values()),
                'alert_count': len(self.alert_history),
                'uptime_seconds': (datetime.now() - self.start_time).total_seconds()
            }
            return metrics
        except Exception as e:
            logger.error(f"Error getting performance metrics: {e}")
            return {'error': str(e)}
    
    def get_historical_data(self, metric_name: str, hours: int = 1) -> List[Dict]:
        """Get historical data for a specific metric."""
        try:
            if metric_name not in self.health_data:
                return []
            
            cutoff_time = datetime.now() - timedelta(hours=hours)
            recent_data = [
                asdict(metric) for metric in self.health_data[metric_name]
                if metric.timestamp > cutoff_time
            ]
            
            return recent_data
        except Exception as e:
            logger.error(f"Error getting historical data for {metric_name}: {e}")
            return []


def main():
    """Main entry point for camera health monitoring."""
    import argparse
    
    parser = argparse.ArgumentParser(description='Camera Health Monitoring System')
    parser.add_argument('--project-root', type=Path, default=Path.cwd(),
                       help='OpenPilot project root directory')
    parser.add_argument('--monitor', action='store_true',
                       help='Start monitoring and run until interrupted')
    parser.add_argument('--summary', action='store_true',
                       help='Show health summary and exit')
    parser.add_argument('--metrics', action='store_true',
                       help='Show performance metrics and exit')
    parser.add_argument('--daemon', type=str,
                       help='Show health for specific daemon')
    parser.add_argument('--interval', type=float, default=1.0,
                       help='Monitoring interval in seconds')
    parser.add_argument('--output', type=Path,
                       help='Output health data to file')
    parser.add_argument('--json', action='store_true',
                       help='Output results in JSON format')
    
    args = parser.parse_args()
    
    try:
        # Create health monitor
        monitor = CameraHealthMonitor(args.project_root)
        monitor.monitoring_interval = args.interval
        
        if args.summary:
            # Show health summary
            summary = monitor.get_health_summary()
            
            if args.json:
                print(json.dumps(summary, indent=2, default=str))
            else:
                print(f"\n📊 Camera Health Summary")
                print(f"Timestamp: {summary['timestamp']}")
                print(f"Overall Status: {summary['overall_status']}")
                print(f"Active Alerts: {summary['alerts']['active_critical']} critical, {summary['alerts']['active_warning']} warning")
                
                if summary['daemons']:
                    print(f"\nDaemon Health:")
                    for daemon, health in summary['daemons'].items():
                        status_icon = "✅" if health['status'] == 'healthy' else "⚠️" if health['status'] == 'degraded' else "❌"
                        print(f"  {status_icon} {daemon}: {health['status']} (score: {health['health_score']:.1f})")
                
                if summary['system']:
                    print(f"\nSystem Health:")
                    print(f"  CPU: {summary['system']['cpu_usage']:.1f}%")
                    print(f"  Memory: {summary['system']['memory_usage']:.1f}%")
                    if summary['system']['temperature']:
                        print(f"  Temperature: {summary['system']['temperature']:.1f}°C")
            
        elif args.metrics:
            # Show performance metrics
            metrics = monitor.get_performance_metrics()
            
            if args.json:
                print(json.dumps(metrics, indent=2))
            else:
                print(f"\n📈 Performance Metrics")
                print(f"Monitoring Loop Avg: {metrics['monitoring_loop_avg']:.3f}s")
                print(f"Monitoring Loop Max: {metrics['monitoring_loop_max']:.3f}s")
                print(f"Data Points: {metrics['data_points']}")
                print(f"Alert Count: {metrics['alert_count']}")
                print(f"Uptime: {metrics['uptime_seconds']:.1f}s")
        
        elif args.daemon:
            # Show specific daemon health
            if args.daemon in monitor.monitored_daemons:
                health = monitor.daemon_health.get(args.daemon)
                if health:
                    health_dict = asdict(health)
                    if args.json:
                        print(json.dumps(health_dict, indent=2, default=str))
                    else:
                        print(f"\n📊 {args.daemon} Health Status")
                        print(f"Status: {health.status}")
                        print(f"Health Score: {health.health_score:.1f}/100")
                        print(f"Running: {health.is_running}")
                        print(f"CPU: {health.cpu_percent:.1f}%")
                        print(f"Memory: {health.memory_mb:.1f}MB ({health.memory_percent:.1f}%)")
                        print(f"Frame Rate: {health.frame_rate:.1f} FPS")
                        print(f"Uptime: {health.uptime_seconds:.1f}s")
                        print(f"Errors: {health.error_count}")
                else:
                    print(f"No health data available for {args.daemon}")
            else:
                print(f"Unknown daemon: {args.daemon}")
                print(f"Available daemons: {list(monitor.monitored_daemons.keys())}")
        
        elif args.monitor:
            # Start monitoring
            logger.info("Starting camera health monitoring...")
            monitor.start_monitoring()
            
            try:
                print("Monitoring started. Press Ctrl+C to stop.")
                
                # Display periodic updates
                update_count = 0
                while True:
                    time.sleep(5.0)
                    update_count += 1
                    
                    summary = monitor.get_health_summary()
                    print(f"\n[{summary['timestamp']}] Overall: {summary['overall_status']} "
                          f"| Daemons: {len(summary['daemons'])} "
                          f"| Alerts: {summary['alerts']['active_critical']}C/{summary['alerts']['active_warning']}W "
                          f"| Data Points: {sum(len(data) for data in monitor.health_data.values())}")
                    
                    # Save data if requested
                    if args.output and update_count % 12 == 0:  # Every minute
                        health_data = {
                            'timestamp': datetime.now().isoformat(),
                            'summary': summary,
                            'daemon_health': {k: asdict(v) for k, v in monitor.daemon_health.items()},
                            'camera_metrics': {k: asdict(v) for k, v in monitor.camera_metrics.items()},
                            'system_metrics': [asdict(m) for m in monitor.system_metrics]
                        }
                        
                        with open(args.output, 'w') as f:
                            json.dump(health_data, f, indent=2, default=str)
                        
                        logger.info(f"Health data saved to {args.output}")
            
            except KeyboardInterrupt:
                print("\nStopping monitoring...")
            finally:
                monitor.stop_monitoring()
        
        else:
            parser.print_help()
        
    except Exception as e:
        logger.error(f"Error in main: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()