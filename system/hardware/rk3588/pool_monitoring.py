"""
RK3588 GPU/NPU Pool Performance Monitoring
Integrated with existing RK3588 monitoring infrastructure following lubancat patterns
"""

import time
import threading
import json
import psutil
from typing import Dict, List, Optional, Any, Tuple
from dataclasses import dataclass, field, asdict
from pathlib import Path
import numpy as np
from collections import deque

from .gpu_npu_pool import RK3588ComputePool, ComputeTask, TaskStatus, ComputeDeviceType
from .npu_scheduler import RK3588NPUScheduler
from .dmabuf_integration import RK3588DMABufIntegration

@dataclass
class PoolPerformanceMetrics:
    """Comprehensive pool performance metrics"""
    timestamp: float
    
    # Task processing metrics
    total_tasks_processed: int
    tasks_by_device: Dict[str, int]
    task_queue_depth: int
    average_task_latency_ms: float
    task_success_rate: float
    
    # Device utilization metrics
    gpu_utilization_percent: float
    npu_core_utilization: List[float]  # Per-core utilization
    cpu_fallback_rate: float
    
    # Memory metrics
    gpu_memory_used_mb: int
    gpu_memory_total_mb: int
    npu_memory_used_mb: int
    npu_memory_total_mb: int
    system_memory_percent: float
    
    # Thermal metrics
    gpu_temperature: float
    npu_temperature: float
    cpu_temperature: float
    thermal_throttle_events: int
    
    # DMA-BUF metrics
    zero_copy_transfers: int
    zero_copy_efficiency: float
    dma_buf_memory_usage_mb: float
    
    # Performance counters
    throughput_tasks_per_sec: float
    peak_throughput: float
    efficiency_score: float  # Overall efficiency 0-100

@dataclass
class DeviceHealthMetrics:
    """Device health and status metrics"""
    device_id: str
    device_type: str
    status: str
    utilization_percent: float
    temperature: float
    memory_used_mb: int
    memory_total_mb: int
    error_count: int
    last_error_time: Optional[float]
    uptime_seconds: float
    health_score: float  # 0-100 health score

@dataclass
class ThermalManagementMetrics:
    """Thermal management metrics"""
    timestamp: float
    gpu_temp: float
    npu_temp: float
    cpu_temp: float
    ambient_temp: Optional[float]
    thermal_zones: Dict[str, float]
    throttle_events: Dict[str, int]
    cooling_actions: List[str]
    thermal_status: str  # 'normal', 'warning', 'critical'

class RK3588PoolPerformanceMonitor:
    """Performance monitor for GPU/NPU compute pool"""
    
    def __init__(self, pool: RK3588ComputePool, 
                 npu_scheduler: Optional[RK3588NPUScheduler] = None,
                 dmabuf_integration: Optional[RK3588DMABufIntegration] = None):
        self.pool = pool
        self.npu_scheduler = npu_scheduler
        self.dmabuf_integration = dmabuf_integration
        
        # Monitoring state
        self.monitoring_active = False
        self.monitor_thread = None
        self.metrics_history = deque(maxlen=3600)  # Keep 1 hour at 1Hz
        
        # Performance tracking
        self.performance_counters = {
            'task_start_times': {},
            'task_latencies': deque(maxlen=1000),
            'device_utilization_history': {},
            'thermal_history': deque(maxlen=300),
            'throughput_window': deque(maxlen=60)  # 1-minute window
        }
        
        # Health tracking
        self.device_health = {}
        self.error_log = deque(maxlen=100)
        
        # Metrics collection interval
        self.collection_interval = 1.0  # 1 second
        
        print("📊 RK3588 Pool Performance Monitor initialized")
    
    def start_monitoring(self):
        """Start performance monitoring"""
        if self.monitoring_active:
            print("⚠️ Performance monitoring already active")
            return
        
        self.monitoring_active = True
        self.monitor_thread = threading.Thread(
            target=self._monitoring_loop,
            name="pool_performance_monitor",
            daemon=True
        )
        self.monitor_thread.start()
        
        print("✅ Pool performance monitoring started")
    
    def stop_monitoring(self):
        """Stop performance monitoring"""
        if not self.monitoring_active:
            return
        
        print("🛑 Stopping pool performance monitoring...")
        self.monitoring_active = False
        
        if self.monitor_thread:
            self.monitor_thread.join(timeout=5.0)
        
        print("✅ Pool performance monitoring stopped")
    
    def _monitoring_loop(self):
        """Main monitoring loop"""
        print("🚀 Pool performance monitoring loop started")
        
        while self.monitoring_active:
            try:
                # Collect comprehensive metrics
                metrics = self._collect_metrics()
                
                # Store in history
                self.metrics_history.append(metrics)
                
                # Update performance counters
                self._update_performance_counters(metrics)
                
                # Check for thermal issues
                self._check_thermal_status(metrics)
                
                # Log any performance issues
                self._log_performance_issues(metrics)
                
                time.sleep(self.collection_interval)
                
            except Exception as e:
                print(f"⚠️ Performance monitoring error: {e}")
                time.sleep(5.0)  # Back off on errors
        
        print("🏁 Pool performance monitoring loop stopped")
    
    def _collect_metrics(self) -> PoolPerformanceMetrics:
        """Collect comprehensive performance metrics"""
        timestamp = time.time()
        
        # Get pool metrics
        pool_metrics = self.pool.get_pool_metrics()
        
        # Get device utilization
        gpu_util, npu_utils = self._get_device_utilization()
        
        # Get memory usage
        gpu_mem, npu_mem = self._get_memory_usage()
        
        # Get thermal data
        thermal_data = self._get_thermal_data()
        
        # Get DMA-BUF metrics
        dmabuf_metrics = self._get_dmabuf_metrics()
        
        # Calculate throughput
        throughput = self._calculate_throughput()
        
        # Calculate efficiency score
        efficiency = self._calculate_efficiency_score(pool_metrics, thermal_data)
        
        return PoolPerformanceMetrics(
            timestamp=timestamp,
            total_tasks_processed=pool_metrics.total_tasks_processed,
            tasks_by_device=pool_metrics.tasks_by_device,
            task_queue_depth=pool_metrics.current_queue_depth,
            average_task_latency_ms=pool_metrics.average_latency_ms,
            task_success_rate=self._calculate_success_rate(),
            gpu_utilization_percent=gpu_util,
            npu_core_utilization=npu_utils,
            cpu_fallback_rate=self._calculate_cpu_fallback_rate(),
            gpu_memory_used_mb=gpu_mem[0],
            gpu_memory_total_mb=gpu_mem[1],
            npu_memory_used_mb=npu_mem[0],
            npu_memory_total_mb=npu_mem[1],
            system_memory_percent=psutil.virtual_memory().percent,
            gpu_temperature=thermal_data.get('gpu_temp', 0.0),
            npu_temperature=thermal_data.get('npu_temp', 0.0),
            cpu_temperature=thermal_data.get('cpu_temp', 0.0),
            thermal_throttle_events=self._count_thermal_throttles(),
            zero_copy_transfers=dmabuf_metrics.get('zero_copy_transfers', 0),
            zero_copy_efficiency=dmabuf_metrics.get('zero_copy_efficiency', 0.0),
            dma_buf_memory_usage_mb=dmabuf_metrics.get('current_memory_usage', 0) / (1024**2),
            throughput_tasks_per_sec=throughput,
            peak_throughput=pool_metrics.peak_throughput,
            efficiency_score=efficiency
        )
    
    def _get_device_utilization(self) -> Tuple[float, List[float]]:
        """Get GPU and NPU utilization"""
        gpu_util = 0.0
        npu_utils = [0.0, 0.0, 0.0]
        
        try:
            # Get from pool metrics
            pool_metrics = self.pool.get_pool_metrics()
            device_util = pool_metrics.device_utilization
            
            # Extract GPU utilization
            if 'gpu_0' in device_util:
                gpu_util = device_util['gpu_0']
            
            # Extract NPU per-core utilization
            for i in range(3):
                core_id = f'npu_core_{i}'
                if core_id in device_util:
                    npu_utils[i] = device_util[core_id]
            
        except Exception as e:
            print(f"⚠️ Error getting device utilization: {e}")
        
        return gpu_util, npu_utils
    
    def _get_memory_usage(self) -> Tuple[Tuple[int, int], Tuple[int, int]]:
        """Get GPU and NPU memory usage"""
        gpu_mem = (0, 1024)  # Default values
        npu_mem = (0, 512)   # Default values
        
        try:
            # Get from pool devices
            devices = self.pool.devices
            
            # GPU memory
            if 'gpu_0' in devices:
                gpu_device = devices['gpu_0']
                gpu_mem = (gpu_device.memory_used_mb, gpu_device.memory_total_mb)
            
            # NPU memory (aggregate across cores)
            total_npu_used = 0
            total_npu_total = 0
            for i in range(3):
                core_id = f'npu_core_{i}'
                if core_id in devices:
                    core_device = devices[core_id]
                    total_npu_used += core_device.memory_used_mb
                    total_npu_total += core_device.memory_total_mb
            
            if total_npu_total > 0:
                npu_mem = (total_npu_used, total_npu_total)
        
        except Exception as e:
            print(f"⚠️ Error getting memory usage: {e}")
        
        return gpu_mem, npu_mem
    
    def _get_thermal_data(self) -> Dict[str, float]:
        """Get thermal data from devices"""
        thermal_data = {}
        
        try:
            # Get from pool metrics
            pool_metrics = self.pool.get_pool_metrics()
            thermal_status = pool_metrics.thermal_status
            
            # Extract temperatures
            for zone, temp in thermal_status.items():
                if 'gpu' in zone.lower():
                    thermal_data['gpu_temp'] = temp
                elif 'npu' in zone.lower():
                    thermal_data['npu_temp'] = temp
                elif 'cpu' in zone.lower() or 'thermal' in zone.lower():
                    thermal_data['cpu_temp'] = temp
            
            # Fallback to system thermal zones
            if not thermal_data:
                thermal_data = self._read_system_thermal_zones()
        
        except Exception as e:
            print(f"⚠️ Error getting thermal data: {e}")
            thermal_data = self._read_system_thermal_zones()
        
        return thermal_data
    
    def _read_system_thermal_zones(self) -> Dict[str, float]:
        """Read thermal zones from system"""
        thermal_data = {}
        
        try:
            thermal_zones = [
                '/sys/class/thermal/thermal_zone0/temp',
                '/sys/class/thermal/thermal_zone1/temp',
                '/sys/class/thermal/thermal_zone2/temp'
            ]
            
            for i, zone_path in enumerate(thermal_zones):
                zone_file = Path(zone_path)
                if zone_file.exists():
                    try:
                        with open(zone_file) as f:
                            temp_c = int(f.read().strip()) / 1000.0
                            if i == 0:
                                thermal_data['cpu_temp'] = temp_c
                            elif i == 1:
                                thermal_data['gpu_temp'] = temp_c
                            else:
                                thermal_data['npu_temp'] = temp_c
                    except:
                        pass
        
        except Exception as e:
            print(f"⚠️ Error reading thermal zones: {e}")
        
        return thermal_data
    
    def _get_dmabuf_metrics(self) -> Dict[str, Any]:
        """Get DMA-BUF integration metrics"""
        if self.dmabuf_integration is None:
            return {}
        
        try:
            dmabuf_metrics = self.dmabuf_integration.get_metrics()
            return {
                'zero_copy_transfers': dmabuf_metrics.get('transfer_metrics', {}).get('total_transfers', 0),
                'zero_copy_efficiency': dmabuf_metrics.get('transfer_metrics', {}).get('zero_copy_efficiency', 0.0),
                'current_memory_usage': dmabuf_metrics.get('current_memory_usage', 0)
            }
        except Exception as e:
            print(f"⚠️ Error getting DMA-BUF metrics: {e}")
            return {}
    
    def _calculate_throughput(self) -> float:
        """Calculate current throughput (tasks per second)"""
        try:
            # Get recent task completions
            current_time = time.time()
            recent_completions = []
            
            # Get from completed tasks in pool
            completed_tasks = list(self.pool.completed_tasks.values())
            for task in completed_tasks:
                if task.completed_time and (current_time - task.completed_time) < 60:  # Last minute
                    recent_completions.append(task.completed_time)
            
            # Calculate throughput
            if len(recent_completions) >= 2:
                time_span = max(recent_completions) - min(recent_completions)
                if time_span > 0:
                    return len(recent_completions) / time_span
            
            return 0.0
            
        except Exception as e:
            print(f"⚠️ Error calculating throughput: {e}")
            return 0.0
    
    def _calculate_success_rate(self) -> float:
        """Calculate task success rate"""
        try:
            completed_tasks = self.pool.completed_tasks
            if not completed_tasks:
                return 100.0
            
            successful = sum(1 for task in completed_tasks.values() 
                           if task.status == TaskStatus.COMPLETED)
            
            return (successful / len(completed_tasks)) * 100.0
            
        except Exception as e:
            print(f"⚠️ Error calculating success rate: {e}")
            return 100.0
    
    def _calculate_cpu_fallback_rate(self) -> float:
        """Calculate CPU fallback rate"""
        try:
            completed_tasks = self.pool.completed_tasks
            if not completed_tasks:
                return 0.0
            
            cpu_tasks = sum(1 for task in completed_tasks.values() 
                          if task.assigned_device and 'cpu' in task.assigned_device)
            
            return (cpu_tasks / len(completed_tasks)) * 100.0
            
        except Exception as e:
            print(f"⚠️ Error calculating CPU fallback rate: {e}")
            return 0.0
    
    def _count_thermal_throttles(self) -> int:
        """Count thermal throttle events"""
        # This would be implemented by tracking thermal events
        # For now, return a placeholder
        return 0
    
    def _calculate_efficiency_score(self, pool_metrics, thermal_data) -> float:
        """Calculate overall efficiency score (0-100)"""
        try:
            score = 100.0
            
            # Penalize high temperatures
            max_temp = max(thermal_data.values()) if thermal_data else 0
            if max_temp > 80:
                score -= (max_temp - 80) * 2.0  # -2 points per degree above 80°C
            
            # Penalize low utilization
            total_tasks = pool_metrics.total_tasks_processed
            if total_tasks > 0:
                avg_util = sum(pool_metrics.device_utilization.values()) / len(pool_metrics.device_utilization)
                if avg_util < 50:  # Less than 50% utilization
                    score -= (50 - avg_util) * 0.5  # -0.5 points per percent below 50%
            
            # Penalize high CPU fallback
            cpu_fallback = self._calculate_cpu_fallback_rate()
            if cpu_fallback > 10:  # More than 10% CPU fallback
                score -= (cpu_fallback - 10) * 0.3  # -0.3 points per percent above 10%
            
            return max(0.0, min(100.0, score))
            
        except Exception as e:
            print(f"⚠️ Error calculating efficiency score: {e}")
            return 0.0
    
    def _update_performance_counters(self, metrics: PoolPerformanceMetrics):
        """Update internal performance counters"""
        # Update throughput window
        self.performance_counters['throughput_window'].append(metrics.throughput_tasks_per_sec)
        
        # Update thermal history
        self.performance_counters['thermal_history'].append({
            'timestamp': metrics.timestamp,
            'gpu_temp': metrics.gpu_temperature,
            'npu_temp': metrics.npu_temperature,
            'cpu_temp': metrics.cpu_temperature
        })
    
    def _check_thermal_status(self, metrics: PoolPerformanceMetrics):
        """Check for thermal issues"""
        try:
            max_temp = max(metrics.gpu_temperature, metrics.npu_temperature, metrics.cpu_temperature)
            
            if max_temp > 85:
                print(f"🔥 CRITICAL TEMPERATURE WARNING: {max_temp:.1f}°C")
                # Could trigger thermal throttling here
            elif max_temp > 75:
                print(f"🌡️  High temperature warning: {max_temp:.1f}°C")
        
        except Exception as e:
            print(f"⚠️ Error checking thermal status: {e}")
    
    def _log_performance_issues(self, metrics: PoolPerformanceMetrics):
        """Log any performance issues"""
        try:
            # Check for low efficiency
            if metrics.efficiency_score < 50:
                self.error_log.append({
                    'timestamp': metrics.timestamp,
                    'type': 'low_efficiency',
                    'value': metrics.efficiency_score,
                    'message': f"Low efficiency score: {metrics.efficiency_score:.1f}"
                })
            
            # Check for high CPU fallback
            if metrics.cpu_fallback_rate > 20:
                self.error_log.append({
                    'timestamp': metrics.timestamp,
                    'type': 'high_cpu_fallback',
                    'value': metrics.cpu_fallback_rate,
                    'message': f"High CPU fallback rate: {metrics.cpu_fallback_rate:.1f}%"
                })
            
            # Check for thermal issues
            max_temp = max(metrics.gpu_temperature, metrics.npu_temperature, metrics.cpu_temperature)
            if max_temp > 80:
                self.error_log.append({
                    'timestamp': metrics.timestamp,
                    'type': 'thermal_warning',
                    'value': max_temp,
                    'message': f"High temperature: {max_temp:.1f}°C"
                })
        
        except Exception as e:
            print(f"⚠️ Error logging performance issues: {e}")
    
    def get_current_metrics(self) -> Optional[PoolPerformanceMetrics]:
        """Get current performance metrics"""
        if not self.metrics_history:
            return None
        return self.metrics_history[-1]
    
    def get_metrics_history(self, duration_seconds: int = 300) -> List[PoolPerformanceMetrics]:
        """Get metrics history for specified duration"""
        if not self.metrics_history:
            return []
        
        current_time = time.time()
        cutoff_time = current_time - duration_seconds
        
        return [m for m in self.metrics_history if m.timestamp >= cutoff_time]
    
    def get_device_health_report(self) -> List[DeviceHealthMetrics]:
        """Get device health report"""
        health_report = []
        
        try:
            for device_id, device in self.pool.devices.items():
                # Calculate health score based on various factors
                health_score = self._calculate_device_health_score(device)
                
                health_metrics = DeviceHealthMetrics(
                    device_id=device_id,
                    device_type=device.device_type.value,
                    status='healthy' if device.is_available else 'unavailable',
                    utilization_percent=device.utilization_percent,
                    temperature=self._get_device_temperature(device_id),
                    memory_used_mb=device.memory_used_mb,
                    memory_total_mb=device.memory_total_mb,
                    error_count=self._get_device_error_count(device_id),
                    last_error_time=self._get_device_last_error(device_id),
                    uptime_seconds=time.time() - device.last_used if device.last_used > 0 else 0,
                    health_score=health_score
                )
                
                health_report.append(health_metrics)
        
        except Exception as e:
            print(f"⚠️ Error generating health report: {e}")
        
        return health_report
    
    def _calculate_device_health_score(self, device) -> float:
        """Calculate device health score (0-100)"""
        try:
            score = 100.0
            
            # Penalize high utilization
            if device.utilization_percent > 90:
                score -= (device.utilization_percent - 90) * 2.0
            
            # Penalize high memory usage
            memory_usage_percent = (device.memory_used_mb / max(1, device.memory_total_mb)) * 100
            if memory_usage_percent > 85:
                score -= (memory_usage_percent - 85) * 1.5
            
            # Penalize errors
            error_count = self._get_device_error_count(device.device_id)
            score -= error_count * 5.0
            
            return max(0.0, min(100.0, score))
            
        except Exception as e:
            print(f"⚠️ Error calculating device health score: {e}")
            return 0.0
    
    def _get_device_temperature(self, device_id: str) -> float:
        """Get device temperature"""
        try:
            # Get from current metrics
            current_metrics = self.get_current_metrics()
            if current_metrics:
                if 'gpu' in device_id:
                    return current_metrics.gpu_temperature
                elif 'npu' in device_id:
                    core_index = 0  # Default to first core
                    if 'core_' in device_id:
                        try:
                            core_index = int(device_id.split('core_')[1])
                        except:
                            pass
                    npu_utils = current_metrics.npu_core_utilization
                    if core_index < len(npu_utils):
                        return current_metrics.npu_temperature
            
            return 0.0
            
        except Exception as e:
            print(f"⚠️ Error getting device temperature: {e}")
            return 0.0
    
    def _get_device_error_count(self, device_id: str) -> int:
        """Get device error count"""
        # This would be implemented by tracking device-specific errors
        # For now, return a placeholder
        return 0
    
    def _get_device_last_error(self, device_id: str) -> Optional[float]:
        """Get device last error time"""
        # This would be implemented by tracking device-specific errors
        # For now, return None
        return None
    
    def get_performance_report(self) -> Dict[str, Any]:
        """Get comprehensive performance report"""
        try:
            current_metrics = self.get_current_metrics()
            if not current_metrics:
                return {'error': 'No performance data available'}
            
            # Get recent history (last 5 minutes)
            recent_history = self.get_metrics_history(300)
            
            # Calculate trends
            if len(recent_history) >= 2:
                temp_trend = self._calculate_temperature_trend(recent_history)
                utilization_trend = self._calculate_utilization_trend(recent_history)
                throughput_trend = self._calculate_throughput_trend(recent_history)
            else:
                temp_trend = 'stable'
                utilization_trend = 'stable'
                throughput_trend = 'stable'
            
            # Device health
            device_health = self.get_device_health_report()
            
            # Generate recommendations
            recommendations = self._generate_recommendations(current_metrics, recent_history)
            
            return {
                'timestamp': current_metrics.timestamp,
                'current_performance': asdict(current_metrics),
                'trends': {
                    'temperature': temp_trend,
                    'utilization': utilization_trend,
                    'throughput': throughput_trend
                },
                'device_health': [asdict(h) for h in device_health],
                'recommendations': recommendations,
                'system_status': self._get_system_status(current_metrics)
            }
            
        except Exception as e:
            print(f"⚠️ Error generating performance report: {e}")
            return {'error': str(e)}
    
    def _calculate_temperature_trend(self, history: List[PoolPerformanceMetrics]) -> str:
        """Calculate temperature trend"""
        try:
            if len(history) < 2:
                return 'stable'
            
            recent_temps = [max(h.gpu_temperature, h.npu_temperature, h.cpu_temperature) 
                           for h in history[-10:]]
            older_temps = [max(h.gpu_temperature, h.npu_temperature, h.cpu_temperature) 
                          for h in history[:10]]
            
            if not recent_temps or not older_temps:
                return 'stable'
            
            recent_avg = sum(recent_temps) / len(recent_temps)
            older_avg = sum(older_temps) / len(older_temps)
            
            if recent_avg > older_avg + 2:
                return 'increasing'
            elif recent_avg < older_avg - 2:
                return 'decreasing'
            else:
                return 'stable'
                
        except Exception:
            return 'stable'
    
    def _calculate_utilization_trend(self, history: List[PoolPerformanceMetrics]) -> str:
        """Calculate utilization trend"""
        try:
            if len(history) < 2:
                return 'stable'
            
            recent_util = [h.gpu_utilization_percent + sum(h.npu_core_utilization) 
                          for h in history[-10:]]
            older_util = [h.gpu_utilization_percent + sum(h.npu_core_utilization) 
                         for h in history[:10]]
            
            if not recent_util or not older_util:
                return 'stable'
            
            recent_avg = sum(recent_util) / len(recent_util)
            older_avg = sum(older_util) / len(older_util)
            
            if recent_avg > older_avg + 5:
                return 'increasing'
            elif recent_avg < older_avg - 5:
                return 'decreasing'
            else:
                return 'stable'
                
        except Exception:
            return 'stable'
    
    def _calculate_throughput_trend(self, history: List[PoolPerformanceMetrics]) -> str:
        """Calculate throughput trend"""
        try:
            if len(history) < 2:
                return 'stable'
            
            recent_throughput = [h.throughput_tasks_per_sec for h in history[-10:]]
            older_throughput = [h.throughput_tasks_per_sec for h in history[:10]]
            
            if not recent_throughput or not older_throughput:
                return 'stable'
            
            recent_avg = sum(recent_throughput) / len(recent_throughput)
            older_avg = sum(older_throughput) / len(older_throughput)
            
            if recent_avg > older_avg * 1.1:
                return 'increasing'
            elif recent_avg < older_avg * 0.9:
                return 'decreasing'
            else:
                return 'stable'
                
        except Exception:
            return 'stable'
    
    def _generate_recommendations(self, current_metrics: PoolPerformanceMetrics, 
                                 history: List[PoolPerformanceMetrics]) -> List[str]:
        """Generate performance recommendations"""
        recommendations = []
        
        try:
            # Thermal recommendations
            max_temp = max(current_metrics.gpu_temperature, current_metrics.npu_temperature, 
                          current_metrics.cpu_temperature)
            if max_temp > 80:
                recommendations.append("🔥 Temperature critical - consider thermal throttling or cooling")
            elif max_temp > 70:
                recommendations.append("🌡️ Temperature elevated - monitor thermal performance")
            
            # Utilization recommendations
            avg_npu_util = sum(current_metrics.npu_core_utilization) / max(1, len(current_metrics.npu_core_utilization))
            if current_metrics.gpu_utilization_percent < 20 and avg_npu_util < 20:
                recommendations.append("📉 Low device utilization - consider batching more tasks")
            elif current_metrics.gpu_utilization_percent > 90 or max(current_metrics.npu_core_utilization) > 90:
                recommendations.append("📈 High device utilization - consider load balancing")
            
            # CPU fallback recommendations
            if current_metrics.cpu_fallback_rate > 15:
                recommendations.append("⚠️ High CPU fallback rate - check device availability")
            
            # Memory recommendations
            if current_metrics.system_memory_percent > 85:
                recommendations.append("💾 High system memory usage - consider memory optimization")
            
            # Efficiency recommendations
            if current_metrics.efficiency_score < 70:
                recommendations.append("⚡ Low efficiency score - review task scheduling and device allocation")
            
            # DMA-BUF recommendations
            if current_metrics.zero_copy_efficiency < 80:
                recommendations.append("📋 Low zero-copy efficiency - check DMA-BUF configuration")
            
        except Exception as e:
            print(f"⚠️ Error generating recommendations: {e}")
            recommendations.append("❓ Unable to generate recommendations due to data issues")
        
        return recommendations if recommendations else ["✅ System operating within normal parameters"]
    
    def _get_system_status(self, metrics: PoolPerformanceMetrics) -> str:
        """Get overall system status"""
        try:
            # Determine status based on multiple factors
            max_temp = max(metrics.gpu_temperature, metrics.npu_temperature, metrics.cpu_temperature)
            avg_npu_util = sum(metrics.npu_core_utilization) / max(1, len(metrics.npu_core_utilization))
            
            if max_temp > 85:
                return 'THERMAL_CRITICAL'
            elif max_temp > 75:
                return 'THERMAL_WARNING'
            elif metrics.efficiency_score < 50:
                return 'PERFORMANCE_ISSUE'
            elif metrics.cpu_fallback_rate > 25:
                return 'DEVICE_SHORTAGE'
            elif metrics.zero_copy_efficiency < 60:
                return 'DMA_BUF_ISSUE'
            elif max_temp > 65 or avg_npu_util > 80 or metrics.gpu_utilization_percent > 80:
                return 'HIGH_LOAD'
            else:
                return 'OPTIMAL'
                
        except Exception:
            return 'UNKNOWN'
    
    def save_performance_log(self, filepath: str, duration_minutes: int = 60):
        """Save performance log to file"""
        try:
            # Get recent history
            duration_seconds = duration_minutes * 60
            recent_history = self.get_metrics_history(duration_seconds)
            
            if not recent_history:
                print("❌ No performance data to save")
                return False
            
            # Create log data
            log_data = {
                'metadata': {
                    'generated_at': time.time(),
                    'monitoring_duration': duration_seconds,
                    'sample_count': len(recent_history),
                    'sample_interval': self.collection_interval
                },
                'performance_metrics': [asdict(m) for m in recent_history],
                'device_health': [asdict(h) for h in self.get_device_health_report()],
                'error_log': list(self.error_log)
            }
            
            # Save to file
            with open(filepath, 'w') as f:
                json.dump(log_data, f, indent=2)
            
            print(f"✅ Performance log saved: {filepath}")
            return True
            
        except Exception as e:
            print(f"❌ Error saving performance log: {e}")
            return False
    
    def print_live_status(self):
        """Print live status report"""
        current_metrics = self.get_current_metrics()
        if not current_metrics:
            print("❌ No performance data available")
            return
        
        print("\n" + "="*60)
        print("📊 RK3588 POOL PERFORMANCE STATUS")
        print("="*60)
        
        # Current metrics
        print(f"System Status: {self._get_system_status(current_metrics)}")
        print(f"Tasks Processed: {current_metrics.total_tasks_processed}")
        print(f"Queue Depth: {current_metrics.task_queue_depth}")
        print(f"Average Latency: {current_metrics.average_task_latency_ms:.1f}ms")
        print(f"Throughput: {current_metrics.throughput_tasks_per_sec:.1f} tasks/sec")
        print(f"Efficiency Score: {current_metrics.efficiency_score:.1f}/100")
        
        # Device utilization
        print(f"\n🖥️  Device Utilization:")
        print(f"  GPU: {current_metrics.gpu_utilization_percent:.1f}%")
        print(f"  NPU Cores: ", end="")
        for i, util in enumerate(current_metrics.npu_core_utilization):
            print(f"Core{i}:{util:.1f}% ", end="")
        print()
        
        # Memory usage
        print(f"\n💾 Memory Usage:")
        print(f"  GPU: {current_metrics.gpu_memory_used_mb}/{current_metrics.gpu_memory_total_mb}MB "
              f"({current_metrics.gpu_memory_used_mb/max(1,current_metrics.gpu_memory_total_mb)*100:.1f}%)")
        print(f"  NPU: {current_metrics.npu_memory_used_mb}/{current_metrics.npu_memory_total_mb}MB "
              f"({current_metrics.npu_memory_used_mb/max(1,current_metrics.npu_memory_total_mb)*100:.1f}%)")
        print(f"  System: {current_metrics.system_memory_percent:.1f}%")
        
        # Thermal status
        print(f"\n🌡️  Thermal Status:")
        print(f"  GPU: {current_metrics.gpu_temperature:.1f}°C")
        print(f"  NPU: {current_metrics.npu_temperature:.1f}°C")
        print(f"  CPU: {current_metrics.cpu_temperature:.1f}°C")
        
        # DMA-BUF status
        print(f"\n📋 DMA-BUF Status:")
        print(f"  Zero-copy Transfers: {current_metrics.zero_copy_transfers}")
        print(f"  Zero-copy Efficiency: {current_metrics.zero_copy_efficiency:.1f}%")
        print(f"  DMA-BUF Memory: {current_metrics.dma_buf_memory_usage_mb:.1f}MB")
        
        print("="*60)

# Global monitor instance
_pool_monitor = None

def get_pool_monitor(pool: RK3588ComputePool, 
                    npu_scheduler: Optional[RK3588NPUScheduler] = None,
                    dmabuf_integration: Optional[RK3588DMABufIntegration] = None) -> RK3588PoolPerformanceMonitor:
    """Get global pool monitor instance"""
    global _pool_monitor
    if _pool_monitor is None:
        _pool_monitor = RK3588PoolPerformanceMonitor(pool, npu_scheduler, dmabuf_integration)
    return _pool_monitor

def initialize_pool_monitoring(pool: RK3588ComputePool,
                              npu_scheduler: Optional[RK3588NPUScheduler] = None,
                              dmabuf_integration: Optional[RK3588DMABufIntegration] = None) -> RK3588PoolPerformanceMonitor:
    """Initialize and start pool monitoring"""
    global _pool_monitor
    _pool_monitor = RK3588PoolPerformanceMonitor(pool, npu_scheduler, dmabuf_integration)
    _pool_monitor.start_monitoring()
    return _pool_monitor

def stop_pool_monitoring():
    """Stop pool monitoring"""
    global _pool_monitor
    if _pool_monitor is not None:
        _pool_monitor.stop_monitoring()
        _pool_monitor = None

if __name__ == "__main__":
    # Test the performance monitor
    print("📊 Testing RK3588 Pool Performance Monitor...")
    
    # Import required modules (would normally be done at module level)
    from .gpu_npu_pool import initialize_compute_pool
    from .npu_scheduler import initialize_npu_scheduler
    from .dmabuf_integration import initialize_dmabuf_integration
    
    # Initialize components
    pool = initialize_compute_pool(num_workers=2)
    npu_scheduler = initialize_npu_scheduler()
    dmabuf_integration = initialize_dmabuf_integration()
    
    # Initialize monitoring
    monitor = initialize_pool_monitoring(pool, npu_scheduler, dmabuf_integration)
    
    # Create some test activity
    import numpy as np
    
    def task_callback(task):
        print(f"📢 Task completed: {task.task_id}")
    
    # Submit test tasks
    for i in range(10):
        task = ComputeTask(
            task_id=f"monitor_test_{i}",
            task_type="inference",
            priority=TaskPriority.NORMAL,
            device_preference=ComputeDeviceType.NPU,
            input_data=np.random.randn(224, 224, 3).astype(np.float32),
            callback=task_callback
        )
        pool.submit_task(task)
    
    # Wait for some activity
    time.sleep(15)
    
    # Print status
    monitor.print_live_status()
    
    # Get performance report
    report = monitor.get_performance_report()
    print(f"\n📊 Performance Report:")
    print(f"System Status: {report['system_status']}")
    print(f"Recommendations: {report['recommendations']}")
    
    # Save log
    monitor.save_performance_log("/tmp/rk3588_pool_performance.json", duration_minutes=1)
    
    # Cleanup
    stop_pool_monitoring()
    print("✅ Pool monitoring test completed")