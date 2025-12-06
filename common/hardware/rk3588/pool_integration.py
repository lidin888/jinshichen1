"""
RK3588 GPU/NPU Pool Central Infrastructure Integration
Main integration module that ties together all components following lubancat patterns
"""

import time
import threading
import signal
import sys
from typing import Optional, Dict, Any, List
from pathlib import Path

# Import all pool components
from .gpu_npu_pool import (
    RK3588ComputePool, initialize_compute_pool, shutdown_compute_pool,
    ComputeTask, TaskPriority, ComputeDeviceType, TaskStatus
)
from .npu_scheduler import (
    RK3588NPUScheduler, initialize_npu_scheduler, shutdown_npu_scheduler,
    NPUWorkloadType, NPUCoreStatus
)
from .dmabuf_integration import (
    RK3588DMABufIntegration, initialize_dmabuf_integration, shutdown_dmabuf_integration,
    DMABufHeapType, DMABufFlags
)
from .pool_monitoring import (
    RK3588PoolPerformanceMonitor, initialize_pool_monitoring, stop_pool_monitoring
)

class RK3588PoolInfrastructure:
    """Main RK3588 GPU/NPU Pool Infrastructure Manager"""
    
    def __init__(self, config: Optional[Dict[str, Any]] = None):
        # Default configuration
        self.config = {
            'pool_workers': 4,
            'max_queue_size': 100,
            'enable_npu_scheduler': True,
            'enable_dmabuf': True,
            'enable_monitoring': True,
            'monitoring_interval': 1.0,
            'performance_logging': True,
            'auto_optimization': True,
            'thermal_management': True,
            'frequency_scaling': True
        }
        
        # Override with user config
        if config:
            self.config.update(config)
        
        # Component instances
        self.compute_pool: Optional[RK3588ComputePool] = None
        self.npu_scheduler: Optional[RK3588NPUScheduler] = None
        self.dmabuf_integration: Optional[RK3588DMABufIntegration] = None
        self.performance_monitor: Optional[RK3588PoolPerformanceMonitor] = None
        
        # Infrastructure state
        self.infrastructure_active = False
        self.management_thread = None
        self.shutdown_event = threading.Event()
        
        # Performance tracking
        self.start_time = 0.0
        self.total_tasks_processed = 0
        
        print("🔧 RK3588 GPU/NPU Pool Infrastructure initialized")
        print(f"📋 Configuration: {self.config}")
    
    def start_infrastructure(self):
        """Start the complete infrastructure"""
        if self.infrastructure_active:
            print("⚠️ Infrastructure already active")
            return False
        
        print("🚀 Starting RK3588 GPU/NPU Pool Infrastructure...")
        
        try:
            # Step 1: Initialize compute pool
            print("🔧 Initializing compute pool...")
            self.compute_pool = initialize_compute_pool(
                max_queue_size=self.config['max_queue_size'],
                num_workers=self.config['pool_workers']
            )
            
            # Step 2: Initialize NPU scheduler
            if self.config['enable_npu_scheduler']:
                print("🔧 Initializing NPU scheduler...")
                self.npu_scheduler = initialize_npu_scheduler()
            
            # Step 3: Initialize DMA-BUF integration
            if self.config['enable_dmabuf']:
                print("🔧 Initializing DMA-BUF integration...")
                self.dmabuf_integration = initialize_dmabuf_integration()
            
            # Step 4: Initialize performance monitoring
            if self.config['enable_monitoring']:
                print("🔧 Initializing performance monitoring...")
                self.performance_monitor = initialize_pool_monitoring(
                    self.compute_pool, self.npu_scheduler, self.dmabuf_integration
                )
            
            # Step 5: Start infrastructure management
            self.infrastructure_active = True
            self.start_time = time.time()
            
            self.management_thread = threading.Thread(
                target=self._infrastructure_management_loop,
                name="infrastructure_manager",
                daemon=True
            )
            self.management_thread.start()
            
            # Step 6: Set up signal handlers for graceful shutdown
            signal.signal(signal.SIGINT, self._signal_handler)
            signal.signal(signal.SIGTERM, self._signal_handler)
            
            print("✅ RK3588 GPU/NPU Pool Infrastructure started successfully")
            self._print_infrastructure_status()
            return True
            
        except Exception as e:
            print(f"❌ Failed to start infrastructure: {e}")
            self._shutdown_components()
            return False
    
    def stop_infrastructure(self):
        """Stop the complete infrastructure"""
        if not self.infrastructure_active:
            return
        
        print("🛑 Stopping RK3588 GPU/NPU Pool Infrastructure...")
        self.infrastructure_active = False
        self.shutdown_event.set()
        
        # Wait for management thread
        if self.management_thread:
            self.management_thread.join(timeout=10.0)
        
        # Shutdown all components
        self._shutdown_components()
        
        print("✅ RK3588 GPU/NPU Pool Infrastructure stopped")
    
    def _shutdown_components(self):
        """Shutdown all infrastructure components"""
        # Stop monitoring first
        if self.performance_monitor:
            stop_pool_monitoring()
            self.performance_monitor = None
        
        # Stop DMA-BUF integration
        if self.dmabuf_integration:
            shutdown_dmabuf_integration()
            self.dmabuf_integration = None
        
        # Stop NPU scheduler
        if self.npu_scheduler:
            shutdown_npu_scheduler()
            self.npu_scheduler = None
        
        # Stop compute pool last
        if self.compute_pool:
            shutdown_compute_pool()
            self.compute_pool = None
    
    def _signal_handler(self, signum, frame):
        """Handle shutdown signals"""
        print(f"\n🛑 Received signal {signum}, shutting down infrastructure...")
        self.stop_infrastructure()
        sys.exit(0)
    
    def _infrastructure_management_loop(self):
        """Main infrastructure management loop"""
        print("🚀 Infrastructure management loop started")
        
        while self.infrastructure_active and not self.shutdown_event.is_set():
            try:
                # Perform periodic maintenance
                self._perform_maintenance()
                
                # Auto-optimization if enabled
                if self.config['auto_optimization']:
                    self._auto_optimize()
                
                # Thermal management if enabled
                if self.config['thermal_management']:
                    self._thermal_management()
                
                # Performance logging if enabled
                if self.config['performance_logging']:
                    self._log_performance()
                
                # Sleep for management interval
                self.shutdown_event.wait(5.0)  # Check every 5 seconds
                
            except Exception as e:
                print(f"⚠️ Infrastructure management error: {e}")
                time.sleep(10.0)  # Back off on errors
        
        print("🏁 Infrastructure management loop stopped")
    
    def _perform_maintenance(self):
        """Perform periodic maintenance tasks"""
        try:
            # Update total tasks processed
            if self.compute_pool:
                pool_metrics = self.compute_pool.get_pool_metrics()
                self.total_tasks_processed = pool_metrics.total_tasks_processed
            
            # Clean up old completed tasks
            if self.compute_pool and len(self.compute_pool.completed_tasks) > 200:
                # Keep only most recent 100 completed tasks
                sorted_tasks = sorted(
                    self.compute_pool.completed_tasks.items(),
                    key=lambda x: x[1].completed_time or 0,
                    reverse=True
                )
                keep_tasks = dict(sorted_tasks[:100])
                self.compute_pool.completed_tasks.clear()
                self.compute_pool.completed_tasks.update(keep_tasks)
            
        except Exception as e:
            print(f"⚠️ Maintenance error: {e}")
    
    def _auto_optimize(self):
        """Perform automatic optimization"""
        try:
            # Get current performance metrics
            if not self.performance_monitor:
                return
            
            current_metrics = self.performance_monitor.get_current_metrics()
            if not current_metrics:
                return
            
            # Optimize based on metrics
            self._optimize_task_scheduling(current_metrics)
            self._optimize_device_allocation(current_metrics)
            self._optimize_memory_usage(current_metrics)
            
        except Exception as e:
            print(f"⚠️ Auto-optimization error: {e}")
    
    def _optimize_task_scheduling(self, metrics):
        """Optimize task scheduling based on performance"""
        # Implementation would adjust task priorities, batching, etc.
        pass
    
    def _optimize_device_allocation(self, metrics):
        """Optimize device allocation based on utilization"""
        # Implementation would adjust device preferences, load balancing, etc.
        pass
    
    def _optimize_memory_usage(self, metrics):
        """Optimize memory usage"""
        # Implementation would adjust buffer sizes, caching strategies, etc.
        pass
    
    def _thermal_management(self):
        """Perform thermal management"""
        try:
            if not self.performance_monitor:
                return
            
            current_metrics = self.performance_monitor.get_current_metrics()
            if not current_metrics:
                return
            
            # Check temperatures
            max_temp = max(
                current_metrics.gpu_temperature,
                current_metrics.npu_temperature,
                current_metrics.cpu_temperature
            )
            
            # Thermal throttling if needed
            if max_temp > 85:
                self._apply_thermal_throttling()
            elif max_temp < 75:
                self._release_thermal_throttling()
            
        except Exception as e:
            print(f"⚠️ Thermal management error: {e}")
    
    def _apply_thermal_throttling(self):
        """Apply thermal throttling"""
        print("🌡️ Applying thermal throttling...")
        
        try:
            # Reduce device frequencies
            if self.compute_pool and self.compute_pool.gpu_device:
                self.compute_pool.gpu_device.set_frequency(400)  # Reduce to 400MHz
            
            if self.compute_pool and self.compute_pool.npu_device:
                self.compute_pool.npu_device.set_frequency(500)  # Reduce to 500MHz
            
            # Could also reduce task scheduling rate
            
        except Exception as e:
            print(f"⚠️ Thermal throttling error: {e}")
    
    def _release_thermal_throttling(self):
        """Release thermal throttling"""
        print("✅ Releasing thermal throttling...")
        
        try:
            # Restore normal frequencies
            if self.compute_pool and self.compute_pool.gpu_device:
                self.compute_pool.gpu_device.set_frequency(800)  # Restore to 800MHz
            
            if self.compute_pool and self.compute_pool.npu_device:
                self.compute_pool.npu_device.set_frequency(1000)  # Restore to 1GHz
            
        except Exception as e:
            print(f"⚠️ Thermal throttling release error: {e}")
    
    def _log_performance(self):
        """Log performance data"""
        try:
            if not self.performance_monitor:
                return
            
            # Get performance report
            report = self.performance_monitor.get_performance_report()
            
            # Log to file (would be implemented with proper logging)
            # For now, just print key metrics
            if 'current_performance' in report:
                perf = report['current_performance']
                print(f"📊 Performance: Tasks={perf.get('total_tasks_processed', 0)}, "
                      f"Efficiency={perf.get('efficiency_score', 0):.1f}, "
                      f"Throughput={perf.get('throughput_tasks_per_sec', 0):.1f} tasks/s")
            
        except Exception as e:
            print(f"⚠️ Performance logging error: {e}")
    
    def submit_task(self, task: ComputeTask) -> bool:
        """Submit a compute task to the infrastructure"""
        if not self.infrastructure_active or not self.compute_pool:
            print("❌ Infrastructure not active, cannot submit task")
            return False
        
        try:
            # Submit to compute pool
            success = self.compute_pool.submit_task(task)
            
            if success:
                print(f"📋 Task submitted to infrastructure: {task.task_id}")
            else:
                print(f"❌ Failed to submit task: {task.task_id}")
            
            return success
            
        except Exception as e:
            print(f"❌ Task submission error: {e}")
            return False
    
    def get_task_status(self, task_id: str) -> Optional[ComputeTask]:
        """Get task status from the infrastructure"""
        if not self.compute_pool:
            return None
        
        return self.compute_pool.get_task_status(task_id)
    
    def get_infrastructure_status(self) -> Dict[str, Any]:
        """Get comprehensive infrastructure status"""
        status = {
            'infrastructure_active': self.infrastructure_active,
            'uptime_seconds': time.time() - self.start_time if self.start_time > 0 else 0,
            'total_tasks_processed': self.total_tasks_processed,
            'configuration': self.config.copy()
        }
        
        # Add component status
        if self.compute_pool:
            pool_metrics = self.compute_pool.get_pool_metrics()
            status['compute_pool'] = {
                'active': True,
                'queue_depth': pool_metrics.current_queue_depth,
                'total_tasks': pool_metrics.total_tasks_processed,
                'available_devices': list(self.compute_pool.devices.keys())
            }
        else:
            status['compute_pool'] = {'active': False}
        
        if self.npu_scheduler:
            npu_metrics = self.npu_scheduler.get_scheduler_metrics()
            status['npu_scheduler'] = {
                'active': True,
                'active_tasks': npu_metrics.get('active_tasks', 0),
                'queue_depth': npu_metrics.get('queue_depth', 0)
            }
        else:
            status['npu_scheduler'] = {'active': False}
        
        if self.dmabuf_integration:
            dmabuf_metrics = self.dmabuf_integration.get_metrics()
            status['dmabuf_integration'] = {
                'active': True,
                'active_buffers': dmabuf_metrics.get('active_buffers', 0),
                'zero_copy_efficiency': dmabuf_metrics.get('allocation_efficiency', 0.0)
            }
        else:
            status['dmabuf_integration'] = {'active': False}
        
        if self.performance_monitor:
            current_metrics = self.performance_monitor.get_current_metrics()
            status['performance_monitor'] = {
                'active': True,
                'has_data': current_metrics is not None
            }
            if current_metrics:
                status['performance_monitor']['efficiency_score'] = current_metrics.efficiency_score
                status['performance_monitor']['throughput'] = current_metrics.throughput_tasks_per_sec
        else:
            status['performance_monitor'] = {'active': False}
        
        return status
    
    def _print_infrastructure_status(self):
        """Print infrastructure status"""
        status = self.get_infrastructure_status()
        
        print("\n" + "="*60)
        print("🏗️  RK3588 GPU/NPU INFRASTRUCTURE STATUS")
        print("="*60)
        
        # Overall status
        uptime = status['uptime_seconds']
        hours = int(uptime // 3600)
        minutes = int((uptime % 3600) // 60)
        seconds = int(uptime % 60)
        
        print(f"Infrastructure Status: {'🟢 ACTIVE' if status['infrastructure_active'] else '🔴 INACTIVE'}")
        print(f"Uptime: {hours:02d}:{minutes:02d}:{seconds:02d}")
        print(f"Total Tasks Processed: {status['total_tasks_processed']}")
        
        # Component status
        components = ['compute_pool', 'npu_scheduler', 'dmabuf_integration', 'performance_monitor']
        for component in components:
            component_status = status.get(component, {})
            active = component_status.get('active', False)
            status_icon = "🟢" if active else "🔴"
            print(f"{status_icon} {component.replace('_', ' ').title()}: {'Active' if active else 'Inactive'}")
            
            # Additional details for active components
            if active and 'queue_depth' in component_status:
                print(f"   Queue Depth: {component_status['queue_depth']}")
            if active and 'available_devices' in component_status:
                print(f"   Available Devices: {len(component_status['available_devices'])}")
            if active and 'efficiency_score' in component_status:
                print(f"   Efficiency Score: {component_status['efficiency_score']:.1f}")
        
        print("="*60)
    
    def print_detailed_status(self):
        """Print detailed status from all components"""
        self._print_infrastructure_status()
        
        # Print component-specific status
        if self.compute_pool:
            self.compute_pool.print_pool_status()
        
        if self.npu_scheduler:
            self.npu_scheduler.print_scheduler_status()
        
        if self.dmabuf_integration:
            self.dmabuf_integration.print_integration_status()
        
        if self.performance_monitor:
            self.performance_monitor.print_live_status()
    
    def save_performance_report(self, filepath: str, duration_minutes: int = 60):
        """Save comprehensive performance report"""
        if not self.performance_monitor:
            print("❌ Performance monitoring not available")
            return False
        
        return self.performance_monitor.save_performance_log(filepath, duration_minutes)
    
    def get_performance_report(self) -> Dict[str, Any]:
        """Get comprehensive performance report"""
        if not self.performance_monitor:
            return {'error': 'Performance monitoring not available'}
        
        return self.performance_monitor.get_performance_report()

# Global infrastructure instance
_infrastructure = None

def get_infrastructure(config: Optional[Dict[str, Any]] = None) -> RK3588PoolInfrastructure:
    """Get global infrastructure instance"""
    global _infrastructure
    if _infrastructure is None:
        _infrastructure = RK3588PoolInfrastructure(config)
    return _infrastructure

def initialize_infrastructure(config: Optional[Dict[str, Any]] = None) -> RK3588PoolInfrastructure:
    """Initialize and start the infrastructure"""
    global _infrastructure
    _infrastructure = RK3588PoolInfrastructure(config)
    
    if _infrastructure.start_infrastructure():
        return _infrastructure
    else:
        _infrastructure = None
        raise RuntimeError("Failed to initialize RK3588 infrastructure")

def shutdown_infrastructure():
    """Shutdown the infrastructure"""
    global _infrastructure
    if _infrastructure is not None:
        _infrastructure.stop_infrastructure()
        _infrastructure = None

if __name__ == "__main__":
    # Test the complete infrastructure
    print("🏗️ Testing RK3588 GPU/NPU Pool Infrastructure...")
    
    # Configuration for testing
    test_config = {
        'pool_workers': 2,
        'max_queue_size': 50,
        'enable_npu_scheduler': True,
        'enable_dmabuf': True,
        'enable_monitoring': True,
        'performance_logging': True,
        'auto_optimization': True,
        'thermal_management': True
    }
    
    # Initialize infrastructure
    infrastructure = initialize_infrastructure(test_config)
    
    # Create test tasks
    import numpy as np
    
    def task_callback(task):
        print(f"📢 Task completed: {task.task_id} on {task.assigned_device}")
    
    # Submit test tasks with different characteristics
    test_tasks = [
        ("cnn_test_1", "cnn_inference", ComputeDeviceType.NPU, TaskPriority.HIGH),
        ("gpu_test_1", "image_processing", ComputeDeviceType.GPU, TaskPriority.NORMAL),
        ("npu_test_1", "dnn_inference", ComputeDeviceType.NPU, TaskPriority.NORMAL),
        ("matrix_test_1", "matrix_operations", ComputeDeviceType.NPU, TaskPriority.LOW),
        ("vector_test_1", "vector_operations", ComputeDeviceType.GPU, TaskPriority.NORMAL),
    ]
    
    print("📋 Submitting test tasks...")
    for task_id, task_type, device_pref, priority in test_tasks:
        task = ComputeTask(
            task_id=task_id,
            task_type=task_type,
            priority=priority,
            device_preference=device_pref,
            input_data=np.random.randn(224, 224, 3).astype(np.float32),
            callback=task_callback
        )
        infrastructure.submit_task(task)
    
    # Wait for processing
    print("⏳ Waiting for task processing...")
    time.sleep(20)
    
    # Print detailed status
    infrastructure.print_detailed_status()
    
    # Get performance report
    report = infrastructure.get_performance_report()
    print(f"\n📊 Infrastructure Performance Report:")
    print(f"System Status: {report.get('system_status', 'UNKNOWN')}")
    print(f"Recommendations: {report.get('recommendations', [])}")
    
    # Save performance log
    infrastructure.save_performance_report("/tmp/rk3588_infrastructure_performance.json", duration_minutes=1)
    
    # Cleanup
    print("\n🛑 Shutting down infrastructure...")
    shutdown_infrastructure()
    print("✅ Infrastructure test completed")