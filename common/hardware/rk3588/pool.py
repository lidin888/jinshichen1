"""⚠️ DEPRECATED: RK3588 GPU/NPU Central Pool Infrastructure

This complex pooling infrastructure is deprecated and will be removed.
Use the simplified RKNN runtime instead (common/hardware/rk3588/rknn.py).

MIGRATION GUIDE:
  # Old approach (deprecated):
  from common.hardware.rk3588.pool import RK3588ComputePool
  pool = RK3588ComputePool()
  # ... complex task setup ...

  # New approach (recommended):
  from openpilot.common.hardware.rk3588.rknn import RKNNRuntime
  runtime = RKNNRuntime("/path/to/model.rknn", cores="0,1")
  outputs = runtime.infer(image)
  runtime.release()

See: docs/RK3588_HARDWARE_REVIEW.md for details.
See: common/hardware/rk3588/rknn.py for simple lubancat-pattern runtime.
"""

import warnings
warnings.warn(
    "common.hardware.rk3588.pool is deprecated. "
    "Use common.hardware.rk3588.rknn.RKNNRuntime instead.",
    DeprecationWarning,
    stacklevel=2
)

import os
import time
import threading
import queue
import subprocess
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Any, Callable
from dataclasses import dataclass, field
from enum import Enum
import json
import numpy as np

class ComputeDeviceType(Enum):
    """RK3588 compute device types"""
    GPU = "gpu"          # Mali-G610 GPU
    NPU = "npu"          # RK3588 NPU (6 TOPS)
    CPU = "cpu"          # CPU fallback

class TaskPriority(Enum):
    """Task priority levels for the pool"""
    CRITICAL = 0     # Safety-critical tasks
    HIGH = 1         # Real-time inference
    NORMAL = 2       # Standard processing
    LOW = 3          # Background tasks

class TaskStatus(Enum):
    """Task execution status"""
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"

@dataclass
class ComputeTask:
    """Compute task definition for GPU/NPU pool"""
    task_id: str
    task_type: str
    priority: TaskPriority
    device_preference: ComputeDeviceType
    input_data: Any
    output_buffer: Optional[Any] = None
    callback: Optional[Callable] = None
    created_time: float = field(default_factory=time.time)
    started_time: Optional[float] = None
    completed_time: Optional[float] = None
    status: TaskStatus = TaskStatus.PENDING
    assigned_device: Optional[str] = None
    error_message: Optional[str] = None
    dma_buf_fd: Optional[int] = None  # DMA-BUF file descriptor for zero-copy

@dataclass
class ComputeDevice:
    """Compute device information"""
    device_id: str
    device_type: ComputeDeviceType
    device_path: str
    max_frequency: int
    current_frequency: int
    utilization_percent: float
    memory_used_mb: int
    memory_total_mb: int
    is_available: bool
    last_used: float
    core_count: int = 1
    supported_formats: List[str] = field(default_factory=list)

@dataclass
class PoolMetrics:
    """Pool performance metrics"""
    total_tasks_processed: int = 0
    tasks_by_device: Dict[str, int] = field(default_factory=dict)
    average_latency_ms: float = 0.0
    peak_throughput: float = 0.0
    current_queue_depth: int = 0
    device_utilization: Dict[str, float] = field(default_factory=dict)
    thermal_status: Dict[str, float] = field(default_factory=dict)
    dma_buf_transfers: int = 0
    zero_copy_efficiency: float = 0.0

class RK3588GPUDevice:
    """RK3588 Mali-G610 GPU device wrapper"""
    
    def __init__(self, device_path: str = "/dev/mali0"):
        self.device_path = device_path
        self.device_fd = None
        self.available = False
        self._init_device()
        
    def _init_device(self):
        """Initialize GPU device following lubancat patterns"""
        try:
            if Path(self.device_path).exists():
                # Check GPU frequency control
                gpu_freq_path = Path("/sys/class/devfreq/fb000000.gpu")
                if gpu_freq_path.exists():
                    self.available = True
                    print(f"✅ GPU device initialized: {self.device_path}")
                else:
                    print(f"⚠️ GPU device found but frequency control unavailable")
            else:
                print(f"❌ GPU device not found: {self.device_path}")
        except Exception as e:
            print(f"❌ GPU initialization error: {e}")
            self.available = False
    
    def get_utilization(self) -> float:
        """Get GPU utilization percentage"""
        try:
            # Mali GPU utilization via sysfs if available
            util_path = Path("/sys/class/devfreq/fb000000.gpu/load")
            if util_path.exists():
                with open(util_path) as f:
                    return float(f.read().strip()) / 100.0  # Convert to percentage
        except Exception:
            pass
        return 0.0
    
    def get_memory_info(self) -> Tuple[int, int]:
        """Get GPU memory usage (used, total) in MB"""
        try:
            # Try to read from Mali memory statistics
            mem_path = Path("/sys/class/misc/mali0/device/memory")
            if mem_path.exists():
                # Parse memory information
                with open(mem_path) as f:
                    mem_info = f.read().strip()
                    # Extract used/total memory (implementation specific)
                    return (100, 1024)  # Placeholder values
        except Exception:
            pass
        return (0, 1024)  # Default values
    
    def set_frequency(self, freq_mhz: int) -> bool:
        """Set GPU frequency"""
        try:
            freq_path = Path("/sys/class/devfreq/fb000000.gpu/userspace/set_freq")
            if freq_path.exists():
                self._write_sys_file(str(freq_path), str(freq_mhz * 1000000))
                return True
        except Exception as e:
            print(f"⚠️ GPU frequency setting error: {e}")
        return False
    
    def _write_sys_file(self, path: str, value: str):
        """Safely write to sysfs files"""
        try:
            with open(path, 'w') as f:
                f.write(value)
        except Exception:
            pass

class RK3588NPUDevice:
    """RK3588 NPU device wrapper with multi-core support"""
    
    def __init__(self, device_path: str = "/dev/rknpu"):
        self.device_path = device_path
        self.available = False
        self.core_count = 3  # RK3588 has 3 NPU cores
        self._init_device()
        
    def _init_device(self):
        """Initialize NPU device following lubancat patterns"""
        try:
            if Path(self.device_path).exists():
                # Check NPU frequency control
                npu_freq_path = Path("/sys/class/devfreq/fdab0000.npu")
                if npu_freq_path.exists():
                    self.available = True
                    print(f"✅ NPU device initialized: {self.device_path} ({self.core_count} cores)")
                else:
                    print(f"⚠️ NPU device found but frequency control unavailable")
            else:
                print(f"❌ NPU device not found: {self.device_path}")
        except Exception as e:
            print(f"❌ NPU initialization error: {e}")
            self.available = False
    
    def get_utilization(self) -> float:
        """Get NPU utilization percentage"""
        try:
            util_path = Path("/sys/class/devfreq/fdab0000.npu/load")
            if util_path.exists():
                with open(util_path) as f:
                    return float(f.read().strip()) / 100.0  # Convert to percentage
        except Exception:
            pass
        return 0.0
    
    def get_memory_info(self) -> Tuple[int, int]:
        """Get NPU memory usage (used, total) in MB"""
        # NPU typically uses system memory, return estimated values
        try:
            # Estimate based on current utilization and typical NPU memory patterns
            util = self.get_utilization()
            estimated_used = int(util * 512)  # Assume 512MB max for NPU workloads
            return (estimated_used, 512)
        except Exception:
            return (0, 512)
    
    def set_frequency(self, freq_mhz: int) -> bool:
        """Set NPU frequency"""
        try:
            freq_path = Path("/sys/class/devfreq/fdab0000.npu/userspace/set_freq")
            if freq_path.exists():
                self._write_sys_file(str(freq_path), str(freq_mhz * 1000000))
                return True
        except Exception as e:
            print(f"⚠️ NPU frequency setting error: {e}")
        return False
    
    def get_core_utilization(self) -> List[float]:
        """Get per-core NPU utilization (lubancat multi-core pattern)"""
        # For RK3588, we estimate core utilization based on total utilization
        total_util = self.get_utilization()
        # Distribute utilization across 3 cores
        core_utils = []
        for i in range(self.core_count):
            # Simple distribution - in real implementation, this would come from driver
            core_utils.append(min(100.0, total_util * 0.8))  # 80% of total per core
        return core_utils
    
    def _write_sys_file(self, path: str, value: str):
        """Safely write to sysfs files"""
        try:
            with open(path, 'w') as f:
                f.write(value)
        except Exception:
            pass

class DMABufManager:
    """DMA-BUF zero-copy memory manager"""
    
    def __init__(self):
        self.active_buffers: Dict[str, int] = {}  # buffer_id -> fd mapping
        self.buffer_refs: Dict[int, int] = {}     # fd -> reference count
        self._init_dma_buf_support()
    
    def _init_dma_buf_support(self):
        """Initialize DMA-BUF support"""
        try:
            # Check if DMA-BUF is supported
            dma_buf_path = Path("/dev/dma_heap/system")
            if dma_buf_path.exists():
                print("✅ DMA-BUF support detected")
                return True
            else:
                print("⚠️ DMA-BUF not available, falling back to shared memory")
                return False
        except Exception as e:
            print(f"⚠️ DMA-BUF initialization error: {e}")
            return False
    
    def allocate_buffer(self, size: int, buffer_id: str) -> Optional[int]:
        """Allocate DMA-BUF buffer"""
        try:
            # In a real implementation, this would use ion_alloc or similar
            # For now, we'll simulate with shared memory
            import mmap
            import tempfile
            
            # Create temporary file for buffer
            with tempfile.NamedTemporaryFile(delete=False) as tmp:
                tmp.write(b'\x00' * size)
                tmp_path = tmp.name
            
            # Open and map the file
            fd = os.open(tmp_path, os.O_RDWR)
            self.active_buffers[buffer_id] = fd
            self.buffer_refs[fd] = 1
            
            print(f"✅ DMA-BUF allocated: {buffer_id} (size: {size} bytes)")
            return fd
            
        except Exception as e:
            print(f"❌ DMA-BUF allocation error: {e}")
            return None
    
    def import_buffer(self, fd: int, buffer_id: str) -> bool:
        """Import existing DMA-BUF"""
        try:
            if fd in self.buffer_refs:
                self.buffer_refs[fd] += 1
            else:
                self.buffer_refs[fd] = 1
            
            self.active_buffers[buffer_id] = fd
            return True
        except Exception as e:
            print(f"❌ DMA-BUF import error: {e}")
            return False
    
    def release_buffer(self, buffer_id: str) -> bool:
        """Release DMA-BUF buffer"""
        try:
            if buffer_id not in self.active_buffers:
                return False
            
            fd = self.active_buffers[buffer_id]
            self.buffer_refs[fd] -= 1
            
            if self.buffer_refs[fd] <= 0:
                # Close file descriptor
                try:
                    os.close(fd)
                except:
                    pass
                del self.buffer_refs[fd]
            
            del self.active_buffers[buffer_id]
            return True
        except Exception as e:
            print(f"❌ DMA-BUF release error: {e}")
            return False

class RK3588ComputePool:
    """Central GPU/NPU compute pool manager"""
    
    def __init__(self, max_queue_size: int = 100):
        self.max_queue_size = max_queue_size
        self.task_queue = queue.PriorityQueue(maxsize=max_queue_size)
        self.completed_tasks = {}
        self.active_tasks = {}
        
        # Device management
        self.gpu_device = RK3588GPUDevice()
        self.npu_device = RK3588NPUDevice()
        self.dma_buf_manager = DMABufManager()
        
        # Device registry
        self.devices: Dict[str, ComputeDevice] = {}
        self._initialize_devices()
        
        # Pool metrics
        self.metrics = PoolMetrics()
        self.metrics_lock = threading.Lock()
        
        # Threading control
        self.pool_active = False
        self.worker_threads = []
        self.metrics_thread = None
        self.monitor_thread = None
        
        # Performance monitoring
        self.performance_stats = {
            'task_latencies': [],
            'device_utilization': {},
            'thermal_history': []
        }
        
        print("🔧 RK3588 GPU/NPU Compute Pool initialized")
    
    def _initialize_devices(self):
        """Initialize compute devices"""
        # GPU device
        if self.gpu_device.available:
            used_mem, total_mem = self.gpu_device.get_memory_info()
            self.devices['gpu_0'] = ComputeDevice(
                device_id='gpu_0',
                device_type=ComputeDeviceType.GPU,
                device_path='/dev/mali0',
                max_frequency=1000,  # 1GHz
                current_frequency=800,
                utilization_percent=self.gpu_device.get_utilization(),
                memory_used_mb=used_mem,
                memory_total_mb=total_mem,
                is_available=True,
                last_used=0.0,
                core_count=1,
                supported_formats=['float32', 'float16', 'uint8']
            )
        
        # NPU device with multi-core support
        if self.npu_device.available:
            used_mem, total_mem = self.npu_device.get_memory_info()
            core_utils = self.npu_device.get_core_utilization()
            
            for core_id in range(self.npu_device.core_count):
                device_id = f'npu_core_{core_id}'
                self.devices[device_id] = ComputeDevice(
                    device_id=device_id,
                    device_type=ComputeDeviceType.NPU,
                    device_path='/dev/rknpu',
                    max_frequency=1000,  # 1GHz
                    current_frequency=1000,
                    utilization_percent=core_utils[core_id] if core_id < len(core_utils) else 0.0,
                    memory_used_mb=used_mem // self.npu_device.core_count,
                    memory_total_mb=total_mem // self.npu_device.core_count,
                    is_available=True,
                    last_used=0.0,
                    core_count=1,
                    supported_formats=['int8', 'uint8', 'float16']
                )
    
    def start_pool(self, num_workers: int = 4):
        """Start the compute pool"""
        if self.pool_active:
            print("⚠️ Compute pool already active")
            return
        
        self.pool_active = True
        
        # Start worker threads
        for i in range(num_workers):
            worker = threading.Thread(
                target=self._worker_loop,
                name=f"compute_worker_{i}",
                daemon=True
            )
            worker.start()
            self.worker_threads.append(worker)
        
        # Start metrics collection thread
        self.metrics_thread = threading.Thread(
            target=self._metrics_loop,
            name="metrics_collector",
            daemon=True
        )
        self.metrics_thread.start()
        
        # Start device monitor thread
        self.monitor_thread = threading.Thread(
            target=self._monitor_loop,
            name="device_monitor",
            daemon=True
        )
        self.monitor_thread.start()
        
        print(f"✅ Compute pool started with {num_workers} workers")
        print(f"📊 Available devices: {list(self.devices.keys())}")
    
    def stop_pool(self):
        """Stop the compute pool"""
        if not self.pool_active:
            return
        
        print("🛑 Stopping compute pool...")
        self.pool_active = False
        
        # Signal all threads to stop
        for _ in self.worker_threads:
            try:
                self.task_queue.put(None, timeout=1.0)  # Sentinel value
            except queue.Full:
                pass
        
        # Wait for threads to finish
        for thread in self.worker_threads:
            thread.join(timeout=5.0)
        
        if self.metrics_thread:
            self.metrics_thread.join(timeout=5.0)
        
        if self.monitor_thread:
            self.monitor_thread.join(timeout=5.0)
        
        self.worker_threads.clear()
        print("✅ Compute pool stopped")
    
    def submit_task(self, task: ComputeTask) -> bool:
        """Submit a compute task to the pool"""
        try:
            # Priority queue uses (priority, timestamp, task) tuple
            priority_value = (task.priority.value, time.time())
            self.task_queue.put((priority_value, task), timeout=1.0)
            
            with self.metrics_lock:
                self.metrics.current_queue_depth += 1
            
            print(f"📋 Task submitted: {task.task_id} (priority: {task.priority.name})")
            return True
            
        except queue.Full:
            print(f"❌ Task queue full, rejecting task: {task.task_id}")
            return False
        except Exception as e:
            print(f"❌ Task submission error: {e}")
            return False
    
    def get_task_status(self, task_id: str) -> Optional[ComputeTask]:
        """Get task status"""
        # Check completed tasks
        if task_id in self.completed_tasks:
            return self.completed_tasks[task_id]
        
        # Check active tasks
        if task_id in self.active_tasks:
            return self.active_tasks[task_id]
        
        return None
    
    def get_pool_metrics(self) -> PoolMetrics:
        """Get current pool metrics"""
        with self.metrics_lock:
            return PoolMetrics(
                total_tasks_processed=self.metrics.total_tasks_processed,
                tasks_by_device=self.metrics.tasks_by_device.copy(),
                average_latency_ms=self.metrics.average_latency_ms,
                peak_throughput=self.metrics.peak_throughput,
                current_queue_depth=self.task_queue.qsize(),
                device_utilization=self._get_device_utilization(),
                thermal_status=self._get_thermal_status(),
                dma_buf_transfers=self.metrics.dma_buf_transfers,
                zero_copy_efficiency=self.metrics.zero_copy_efficiency
            )
    
    def _worker_loop(self):
        """Main worker thread loop"""
        thread_name = threading.current_thread().name
        print(f"🚀 Worker started: {thread_name}")
        
        while self.pool_active:
            try:
                # Get task from queue (timeout to allow periodic checks)
                queue_item = self.task_queue.get(timeout=1.0)
                if queue_item is None:  # Sentinel value
                    break
                
                _, task = queue_item
                
                # Update metrics
                with self.metrics_lock:
                    self.metrics.current_queue_depth -= 1
                
                # Process the task
                self._process_task(task, thread_name)
                
            except queue.Empty:
                continue
            except Exception as e:
                print(f"❌ Worker error ({thread_name}): {e}")
        
        print(f"🏁 Worker stopped: {thread_name}")
    
    def _process_task(self, task: ComputeTask, worker_name: str):
        """Process a compute task"""
        task.status = TaskStatus.RUNNING
        task.started_time = time.time()
        self.active_tasks[task.task_id] = task
        
        try:
            # Select optimal device
            device = self._select_device(task)
            if device is None:
                raise RuntimeError("No available compute device")
            
            task.assigned_device = device.device_id
            
            # Execute task on selected device
            result = self._execute_on_device(task, device)
            
            # Update task status
            task.status = TaskStatus.COMPLETED
            task.completed_time = time.time()
            task.output_buffer = result
            
            # Update metrics
            latency_ms = (task.completed_time - task.started_time) * 1000
            self._update_metrics(task, device, latency_ms)
            
            # Execute callback if provided
            if task.callback:
                try:
                    task.callback(task)
                except Exception as e:
                    print(f"⚠️ Task callback error: {e}")
            
            print(f"✅ Task completed: {task.task_id} on {device.device_id} ({latency_ms:.1f}ms)")
            
        except Exception as e:
            task.status = TaskStatus.FAILED
            task.completed_time = time.time()
            task.error_message = str(e)
            print(f"❌ Task failed: {task.task_id} - {e}")
        
        finally:
            # Move to completed tasks
            del self.active_tasks[task.task_id]
            self.completed_tasks[task.task_id] = task
            
            # Clean up old completed tasks (keep last 100)
            if len(self.completed_tasks) > 100:
                oldest_task_id = min(self.completed_tasks.keys(), 
                                   key=lambda x: self.completed_tasks[x].completed_time)
                del self.completed_tasks[oldest_task_id]
    
    def _select_device(self, task: ComputeTask) -> Optional[ComputeDevice]:
        """Select optimal device for task"""
        available_devices = [d for d in self.devices.values() if d.is_available]
        
        if not available_devices:
            return None
        
        # Filter by device preference
        if task.device_preference != ComputeDeviceType.CPU:
            preferred_devices = [d for d in available_devices 
                               if d.device_type == task.device_preference]
            if preferred_devices:
                available_devices = preferred_devices
        
        # Select device with lowest utilization
        best_device = min(available_devices, key=lambda d: d.utilization_percent)
        
        # Update device availability
        best_device.is_available = False
        best_device.last_used = time.time()
        
        return best_device
    
    def _execute_on_device(self, task: ComputeTask, device: ComputeDevice) -> Any:
        """Execute task on selected device"""
        device_type = device.device_type
        
        if device_type == ComputeDeviceType.GPU:
            return self._execute_on_gpu(task)
        elif device_type == ComputeDeviceType.NPU:
            return self._execute_on_npu(task, device)
        else:
            return self._execute_on_cpu(task)
    
    def _execute_on_gpu(self, task: ComputeTask) -> Any:
        """Execute task on GPU"""
        # Simulate GPU computation
        print(f"🎮 Executing on GPU: {task.task_id}")
        
        # In a real implementation, this would use OpenCL/Vulkan compute shaders
        # For now, simulate with CPU computation
        if isinstance(task.input_data, np.ndarray):
            # Simulate GPU processing
            time.sleep(0.01)  # 10ms GPU processing time
            return task.input_data * 2.0  # Simple processing simulation
        
        return task.input_data
    
    def _execute_on_npu(self, task: ComputeTask, device: ComputeDevice) -> Any:
        """Execute task on NPU with multi-core support"""
        print(f"🧠 Executing on NPU {device.device_id}: {task.task_id}")
        
        # In a real implementation, this would use RKNN or NPU SDK
        # Simulate NPU computation
        if isinstance(task.input_data, np.ndarray):
            # Simulate NPU inference (typically faster than GPU for neural networks)
            time.sleep(0.005)  # 5ms NPU processing time
            return task.input_data * 1.5  # Simple processing simulation
        
        return task.input_data
    
    def _execute_on_cpu(self, task: ComputeTask) -> Any:
        """Execute task on CPU (fallback)"""
        print(f"💻 Executing on CPU: {task.task_id}")
        
        # Basic CPU processing
        if isinstance(task.input_data, np.ndarray):
            time.sleep(0.02)  # 20ms CPU processing time
            return task.input_data * 1.1
        
        return task.input_data
    
    def _update_metrics(self, task: ComputeTask, device: ComputeDevice, latency_ms: float):
        """Update pool metrics"""
        with self.metrics_lock:
            self.metrics.total_tasks_processed += 1
            
            # Update device task count
            if device.device_id not in self.metrics.tasks_by_device:
                self.metrics.tasks_by_device[device.device_id] = 0
            self.metrics.tasks_by_device[device.device_id] += 1
            
            # Update average latency (moving average)
            n = self.metrics.total_tasks_processed
            self.metrics.average_latency_ms = (
                (self.metrics.average_latency_ms * (n - 1) + latency_ms) / n
            )
            
            # Update peak throughput
            current_throughput = 1000.0 / latency_ms  # tasks per second
            self.metrics.peak_throughput = max(
                self.metrics.peak_throughput, current_throughput
            )
            
            # Mark device as available again
            device.is_available = True
    
    def _metrics_loop(self):
        """Metrics collection loop"""
        while self.pool_active:
            try:
                # Collect device utilization
                utilization = self._get_device_utilization()
                
                # Update device metrics
                for device_id, util in utilization.items():
                    if device_id in self.devices:
                        self.devices[device_id].utilization_percent = util
                
                # Collect thermal data
                thermal_status = self._get_thermal_status()
                
                with self.metrics_lock:
                    self.metrics.device_utilization = utilization
                    self.metrics.thermal_status = thermal_status
                
                time.sleep(1.0)  # Update every second
                
            except Exception as e:
                print(f"⚠️ Metrics collection error: {e}")
                time.sleep(5.0)
    
    def _monitor_loop(self):
        """Device monitoring loop"""
        while self.pool_active:
            try:
                # Monitor device health
                self._check_device_health()
                
                # Dynamic frequency scaling based on utilization
                self._dynamic_frequency_scaling()
                
                time.sleep(5.0)  # Monitor every 5 seconds
                
            except Exception as e:
                print(f"⚠️ Device monitoring error: {e}")
                time.sleep(10.0)
    
    def _get_device_utilization(self) -> Dict[str, float]:
        """Get current device utilization"""
        utilization = {}
        
        # GPU utilization
        if 'gpu_0' in self.devices and self.gpu_device.available:
            utilization['gpu_0'] = self.gpu_device.get_utilization()
        
        # NPU per-core utilization
        if self.npu_device.available:
            core_utils = self.npu_device.get_core_utilization()
            for i, util in enumerate(core_utils):
                device_id = f'npu_core_{i}'
                if device_id in self.devices:
                    utilization[device_id] = util
        
        return utilization
    
    def _get_thermal_status(self) -> Dict[str, float]:
        """Get thermal status"""
        thermal_status = {}
        
        try:
            # Read thermal zones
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
                            thermal_status[f'thermal_zone_{i}'] = temp_c
                    except:
                        pass
            
        except Exception as e:
            print(f"⚠️ Thermal monitoring error: {e}")
        
        return thermal_status
    
    def _check_device_health(self):
        """Check device health and availability"""
        # Check GPU health
        if self.gpu_device.available:
            gpu_util = self.gpu_device.get_utilization()
            if gpu_util > 95.0:  # Over-utilization warning
                print(f"🌡️ GPU over-utilization: {gpu_util:.1f}%")
        
        # Check NPU health
        if self.npu_device.available:
            npu_util = self.npu_device.get_utilization()
            if npu_util > 95.0:  # Over-utilization warning
                print(f"🌡️ NPU over-utilization: {npu_util:.1f}%")
    
    def _dynamic_frequency_scaling(self):
        """Dynamic frequency scaling based on utilization"""
        try:
            # GPU frequency scaling
            if 'gpu_0' in self.devices:
                gpu_util = self.devices['gpu_0'].utilization_percent
                if gpu_util > 80.0:
                    # Scale up frequency
                    self.gpu_device.set_frequency(1000)  # 1GHz
                elif gpu_util < 20.0:
                    # Scale down frequency
                    self.gpu_device.set_frequency(400)   # 400MHz
            
            # NPU frequency scaling
            npu_devices = [d for d in self.devices.values() 
                          if d.device_type == ComputeDeviceType.NPU]
            if npu_devices:
                avg_npu_util = sum(d.utilization_percent for d in npu_devices) / len(npu_devices)
                if avg_npu_util > 80.0:
                    self.npu_device.set_frequency(1000)  # 1GHz
                elif avg_npu_util < 20.0:
                    self.npu_device.set_frequency(500)   # 500MHz
        
        except Exception as e:
            print(f"⚠️ Frequency scaling error: {e}")
    
    def print_pool_status(self):
        """Print comprehensive pool status"""
        metrics = self.get_pool_metrics()
        
        print("\n" + "="*60)
        print("🖥️  RK3588 GPU/NPU COMPUTE POOL STATUS")
        print("="*60)
        
        # Pool overview
        print(f"Pool Status: {'🟢 ACTIVE' if self.pool_active else '🔴 INACTIVE'}")
        print(f"Total Tasks Processed: {metrics.total_tasks_processed}")
        print(f"Current Queue Depth: {metrics.current_queue_depth}")
        print(f"Average Latency: {metrics.average_latency_ms:.1f}ms")
        print(f"Peak Throughput: {metrics.peak_throughput:.1f} tasks/sec")
        
        # Device status
        print(f"\n📊 Device Status:")
        for device_id, device in self.devices.items():
            status = "🟢" if device.is_available else "🔴"
            util = metrics.device_utilization.get(device_id, 0.0)
            print(f"  {status} {device_id}: {util:.1f}% utilization")
        
        # Thermal status
        if metrics.thermal_status:
            print(f"\n🌡️  Thermal Status:")
            for zone, temp in metrics.thermal_status.items():
                temp_icon = "🔥" if temp > 80 else "🌡️" if temp > 70 else "✅"
                print(f"  {temp_icon} {zone}: {temp:.1f}°C")
        
        # DMA-BUF status
        print(f"\n📋 DMA-BUF Status:")
        print(f"  Transfers: {metrics.dma_buf_transfers}")
        print(f"  Zero-copy Efficiency: {metrics.zero_copy_efficiency:.1f}%")
        
        print("="*60)

# Global pool instance
_compute_pool = None

def get_compute_pool() -> RK3588ComputePool:
    """Get global compute pool instance"""
    global _compute_pool
    if _compute_pool is None:
        _compute_pool = RK3588ComputePool()
    return _compute_pool

def initialize_compute_pool(max_queue_size: int = 100, num_workers: int = 4) -> RK3588ComputePool:
    """Initialize and start the compute pool"""
    global _compute_pool
    _compute_pool = RK3588ComputePool(max_queue_size)
    _compute_pool.start_pool(num_workers)
    return _compute_pool

def shutdown_compute_pool():
    """Shutdown the compute pool"""
    global _compute_pool
    if _compute_pool is not None:
        _compute_pool.stop_pool()
        _compute_pool = None

if __name__ == "__main__":
    # Test the compute pool
    print("🚀 Testing RK3588 GPU/NPU Compute Pool...")
    
    # Initialize pool
    pool = initialize_compute_pool(num_workers=2)
    
    # Create test tasks
    import numpy as np
    
    def task_callback(task):
        print(f"📢 Task callback: {task.task_id} completed")
    
    # Submit test tasks
    for i in range(5):
        task = ComputeTask(
            task_id=f"test_task_{i}",
            task_type="inference",
            priority=TaskPriority.NORMAL,
            device_preference=ComputeDeviceType.NPU if i % 2 == 0 else ComputeDeviceType.GPU,
            input_data=np.random.randn(224, 224, 3).astype(np.float32),
            callback=task_callback
        )
        pool.submit_task(task)
    
    # Wait for completion
    time.sleep(10)
    
    # Print final status
    pool.print_pool_status()
    
    # Shutdown
    shutdown_compute_pool()
    print("✅ Compute pool test completed")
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
"""
RK3588 Multi-Core NPU Scheduler
Optimized for the 3-core NPU architecture following lubancat patterns
"""

import threading
import time
import queue
from typing import Dict, List, Optional, Tuple, Any
from dataclasses import dataclass, field
from enum import Enum
import numpy as np

from .gpu_npu_pool import ComputeTask, ComputeDevice, TaskPriority, TaskStatus, ComputeDeviceType

class NPUCoreStatus(Enum):
    """NPU core status"""
    IDLE = "idle"
    BUSY = "busy"
    THERMAL_THROTTLE = "thermal_throttle"
    ERROR = "error"

class NPUWorkloadType(Enum):
    """NPU workload classification"""
    CNN_INFERENCE = "cnn_inference"      # Convolutional neural networks
    DNN_INFERENCE = "dnn_inference"      # Deep neural networks
    MATRIX_OPS = "matrix_ops"            # Matrix operations
    IMAGE_PROCESSING = "image_processing" # Image preprocessing
    VECTOR_OPS = "vector_ops"             # Vector operations

@dataclass
class NPUCore:
    """NPU core information and state"""
    core_id: int
    status: NPUCoreStatus = NPUCoreStatus.IDLE
    current_task: Optional[ComputeTask] = None
    utilization_percent: float = 0.0
    temperature: float = 0.0
    frequency_mhz: int = 1000
    last_task_time: float = 0.0
    task_count: int = 0
    error_count: int = 0
    supported_ops: List[str] = field(default_factory=lambda: [
        'conv2d', 'depthwise_conv2d', 'fully_connected', 'pooling',
        'activation', 'normalization', 'elementwise', 'softmax'
    ])

@dataclass
class NPUWorkloadProfile:
    """NPU workload characteristics for optimal scheduling"""
    workload_type: NPUWorkloadType
    estimated_compute_time: float  # seconds
    memory_requirement_mb: int
    parallelism_level: int  # 1-3 for RK3588 cores
    thermal_impact: float  # 0.0-1.0 thermal impact score
    preferred_cores: List[int] = field(default_factory=list)
    can_split: bool = True  # Can workload be split across cores

class NPUCoreBalancer:
    """NPU core load balancer following lubancat patterns"""
    
    def __init__(self):
        self.cores: Dict[int, NPUCore] = {}
        self._initialize_cores()
        self.load_history = []
        self.balance_lock = threading.Lock()
    
    def _initialize_cores(self):
        """Initialize 3 NPU cores"""
        for core_id in range(3):
            self.cores[core_id] = NPUCore(
                core_id=core_id,
                frequency_mhz=1000  # Default 1GHz per core
            )
    
    def get_optimal_core(self, workload: NPUWorkloadProfile) -> Optional[int]:
        """Select optimal core for workload"""
        with self.balance_lock:
            # Filter available cores
            available_cores = [
                core for core in self.cores.values()
                if core.status == NPUCoreStatus.IDLE and 
                   core.temperature < 85.0  # Thermal threshold
            ]
            
            if not available_cores:
                return None
            
            # Score cores based on multiple factors
            core_scores = {}
            for core in available_cores:
                score = self._calculate_core_score(core, workload)
                core_scores[core.core_id] = score
            
            # Select core with highest score
            best_core_id = max(core_scores.keys(), key=lambda x: core_scores[x])
            return best_core_id
    
    def _calculate_core_score(self, core: NPUCore, workload: NPUWorkloadProfile) -> float:
        """Calculate suitability score for core"""
        score = 0.0
        
        # Utilization factor (lower is better)
        utilization_score = (100.0 - core.utilization_percent) / 100.0
        score += utilization_score * 0.4
        
        # Temperature factor (lower is better)
        temp_score = max(0.0, (85.0 - core.temperature) / 85.0)
        score += temp_score * 0.3
        
        # Recency factor (longer idle is better)
        idle_time = time.time() - core.last_task_time
        recency_score = min(1.0, idle_time / 60.0)  # Max score after 60s idle
        score += recency_score * 0.2
        
        # Preferred cores factor
        if core.core_id in workload.preferred_cores:
            score += 0.1
        
        return score
    
    def update_core_status(self, core_id: int, status: NPUCoreStatus, 
                          utilization: float = 0.0, temperature: float = 0.0):
        """Update core status and metrics"""
        with self.balance_lock:
            if core_id in self.cores:
                core = self.cores[core_id]
                core.status = status
                core.utilization_percent = utilization
                core.temperature = temperature
                
                if status == NPUCoreStatus.IDLE:
                    core.last_task_time = time.time()
    
    def get_balance_metrics(self) -> Dict[str, Any]:
        """Get core balancing metrics"""
        with self.balance_lock:
            total_utilization = sum(core.utilization_percent for core in self.cores.values())
            avg_utilization = total_utilization / len(self.cores) if self.cores else 0
            
            max_temp = max(core.temperature for core in self.cores.values()) if self.cores else 0
            
            idle_cores = sum(1 for core in self.cores.values() if core.status == NPUCoreStatus.IDLE)
            busy_cores = sum(1 for core in self.cores.values() if core.status == NPUCoreStatus.BUSY)
            
            return {
                'average_utilization': avg_utilization,
                'max_temperature': max_temp,
                'idle_cores': idle_cores,
                'busy_cores': busy_cores,
                'thermal_throttled': sum(1 for core in self.cores.values() 
                                       if core.status == NPUCoreStatus.THERMAL_THROTTLE),
                'core_details': {
                    core_id: {
                        'status': core.status.value,
                        'utilization': core.utilization_percent,
                        'temperature': core.temperature,
                        'task_count': core.task_count,
                        'error_count': core.error_count
                    }
                    for core_id, core in self.cores.items()
                }
            }

class NPUWorkloadAnalyzer:
    """Analyze workloads for optimal NPU scheduling"""
    
    def __init__(self):
        self.workload_cache = {}
        self.analysis_stats = {
            'cnn_inferences': 0,
            'dnn_inferences': 0,
            'matrix_ops': 0,
            'image_processing': 0,
            'vector_ops': 0
        }
    
    def analyze_task(self, task: ComputeTask) -> NPUWorkloadProfile:
        """Analyze task and create workload profile"""
        # Determine workload type based on task characteristics
        workload_type = self._classify_workload(task)
        
        # Estimate compute requirements
        compute_time = self._estimate_compute_time(task, workload_type)
        memory_req = self._estimate_memory_requirement(task)
        
        # Determine parallelism level
        parallelism = self._determine_parallelism(task, workload_type)
        
        # Estimate thermal impact
        thermal_impact = self._estimate_thermal_impact(task, workload_type)
        
        # Determine preferred cores
        preferred_cores = self._determine_preferred_cores(task, workload_type)
        
        # Check if workload can be split
        can_split = self._can_split_workload(task, workload_type)
        
        profile = NPUWorkloadProfile(
            workload_type=workload_type,
            estimated_compute_time=compute_time,
            memory_requirement_mb=memory_req,
            parallelism_level=parallelism,
            thermal_impact=thermal_impact,
            preferred_cores=preferred_cores,
            can_split=can_split
        )
        
        # Update statistics
        self.analysis_stats[f'{workload_type.value}s'] += 1
        
        return profile
    
    def _classify_workload(self, task: ComputeTask) -> NPUWorkloadType:
        """Classify task workload type"""
        task_type_lower = task.task_type.lower()
        
        if 'cnn' in task_type_lower or 'conv' in task_type_lower:
            return NPUWorkloadType.CNN_INFERENCE
        elif 'dnn' in task_type_lower or 'neural' in task_type_lower:
            return NPUWorkloadType.DNN_INFERENCE
        elif 'matrix' in task_type_lower or 'gemm' in task_type_lower:
            return NPUWorkloadType.MATRIX_OPS
        elif 'image' in task_type_lower or 'preprocess' in task_type_lower:
            return NPUWorkloadType.IMAGE_PROCESSING
        else:
            return NPUWorkloadType.VECTOR_OPS
    
    def _estimate_compute_time(self, task: ComputeTask, workload_type: NPUWorkloadType) -> float:
        """Estimate compute time in seconds"""
        # Base estimates for RK3588 NPU (6 TOPS total, 2 TOPS per core)
        base_times = {
            NPUWorkloadType.CNN_INFERENCE: 0.010,     # 10ms for typical CNN
            NPUWorkloadType.DNN_INFERENCE: 0.015,     # 15ms for deep networks
            NPUWorkloadType.MATRIX_OPS: 0.005,        # 5ms for matrix operations
            NPUWorkloadType.IMAGE_PROCESSING: 0.008,  # 8ms for image preprocessing
            NPUWorkloadType.VECTOR_OPS: 0.003         # 3ms for vector operations
        }
        
        base_time = base_times.get(workload_type, 0.010)
        
        # Adjust based on input data size
        if hasattr(task.input_data, 'size'):
            size_factor = max(0.5, min(2.0, task.input_data.size / (224 * 224 * 3)))
            base_time *= size_factor
        
        return base_time
    
    def _estimate_memory_requirement(self, task: ComputeTask) -> int:
        """Estimate memory requirement in MB"""
        if hasattr(task.input_data, 'nbytes'):
            # Estimate 3x input size for intermediate buffers
            return max(1, (task.input_data.nbytes * 3) // (1024 * 1024))
        return 4  # Default 4MB
    
    def _determine_parallelism(self, task: ComputeTask, workload_type: NPUWorkloadType) -> int:
        """Determine optimal parallelism level (1-3 cores)"""
        # RK3588 has 3 NPU cores
        parallelism_map = {
            NPUWorkloadType.CNN_INFERENCE: 2,      # CNNs benefit from 2 cores
            NPUWorkloadType.DNN_INFERENCE: 3,      # Deep networks use all 3 cores
            NPUWorkloadType.MATRIX_OPS: 3,         # Matrix ops parallelize well
            NPUWorkloadType.IMAGE_PROCESSING: 1,   # Image processing typically single-core
            NPUWorkloadType.VECTOR_OPS: 1          # Vector ops single-core
        }
        
        return parallelism_map.get(workload_type, 1)
    
    def _estimate_thermal_impact(self, task: ComputeTask, workload_type: NPUWorkloadType) -> float:
        """Estimate thermal impact (0.0-1.0)"""
        # Higher for compute-intensive workloads
        thermal_map = {
            NPUWorkloadType.CNN_INFERENCE: 0.6,
            NPUWorkloadType.DNN_INFERENCE: 0.8,
            NPUWorkloadType.MATRIX_OPS: 0.7,
            NPUWorkloadType.IMAGE_PROCESSING: 0.4,
            NPUWorkloadType.VECTOR_OPS: 0.3
        }
        
        return thermal_map.get(workload_type, 0.5)
    
    def _determine_preferred_cores(self, task: ComputeTask, workload_type: NPUWorkloadType) -> List[int]:
        """Determine preferred cores based on workload history"""
        # Simple heuristic: rotate cores for load balancing
        task_hash = hash(task.task_id) % 3
        
        if workload_type == NPUWorkloadType.DNN_INFERENCE:
            # Use all cores for deep networks
            return [0, 1, 2]
        elif workload_type == NPUWorkloadType.CNN_INFERENCE:
            # Use 2 cores for CNNs
            return [(task_hash + i) % 3 for i in range(2)]
        else:
            # Single core for other workloads
            return [task_hash]
    
    def _can_split_workload(self, task: ComputeTask, workload_type: NPUWorkloadType) -> bool:
        """Determine if workload can be split across cores"""
        # Most neural network workloads can be split
        split_map = {
            NPUWorkloadType.CNN_INFERENCE: True,
            NPUWorkloadType.DNN_INFERENCE: True,
            NPUWorkloadType.MATRIX_OPS: True,
            NPUWorkloadType.IMAGE_PROCESSING: False,
            NPUWorkloadType.VECTOR_OPS: False
        }
        
        return split_map.get(workload_type, False)

class RK3588NPUScheduler:
    """Main NPU scheduler with multi-core support"""
    
    def __init__(self):
        self.core_balancer = NPUCoreBalancer()
        self.workload_analyzer = NPUWorkloadAnalyzer()
        self.scheduler_lock = threading.Lock()
        self.active_tasks = {}
        self.task_queue = queue.PriorityQueue()
        self.scheduler_active = False
        self.scheduler_thread = None
        
        # Performance metrics
        self.metrics = {
            'total_scheduled': 0,
            'total_completed': 0,
            'total_failed': 0,
            'average_latency': 0.0,
            'core_efficiency': {},
            'thermal_events': 0
        }
        
        print("🧠 RK3588 Multi-Core NPU Scheduler initialized")
    
    def start_scheduler(self):
        """Start the NPU scheduler"""
        if self.scheduler_active:
            return
        
        self.scheduler_active = True
        self.scheduler_thread = threading.Thread(
            target=self._scheduler_loop,
            name="npu_scheduler",
            daemon=True
        )
        self.scheduler_thread.start()
        
        print("✅ NPU scheduler started")
    
    def stop_scheduler(self):
        """Stop the NPU scheduler"""
        self.scheduler_active = False
        if self.scheduler_thread:
            self.scheduler_thread.join(timeout=5.0)
        print("🛑 NPU scheduler stopped")
    
    def schedule_task(self, task: ComputeTask) -> bool:
        """Schedule a task for NPU execution"""
        try:
            # Analyze workload
            workload_profile = self.workload_analyzer.analyze_task(task)
            
            # Add to queue with priority
            priority = (task.priority.value, time.time())
            self.task_queue.put((priority, task, workload_profile))
            
            print(f"📋 NPU task scheduled: {task.task_id} "
                  f"(type: {workload_profile.workload_type.value}, "
                  f"cores: {workload_profile.parallelism_level})")
            
            return True
            
        except Exception as e:
            print(f"❌ NPU scheduling error: {e}")
            return False
    
    def _scheduler_loop(self):
        """Main scheduler loop"""
        print("🚀 NPU scheduler loop started")
        
        while self.scheduler_active:
            try:
                # Get next task from queue
                try:
                    priority_item = self.task_queue.get(timeout=1.0)
                    if priority_item is None:  # Sentinel
                        break
                    
                    _, task, workload_profile = priority_item
                    
                    # Schedule task on appropriate cores
                    self._schedule_on_cores(task, workload_profile)
                    
                except queue.Empty:
                    continue
                
            except Exception as e:
                print(f"❌ Scheduler loop error: {e}")
                time.sleep(1.0)
        
        print("🏁 NPU scheduler loop stopped")
    
    def _schedule_on_cores(self, task: ComputeTask, workload_profile: NPUWorkloadProfile):
        """Schedule task on optimal cores"""
        with self.scheduler_lock:
            try:
                # Determine core allocation strategy
                if workload_profile.parallelism_level == 1:
                    # Single core execution
                    core_id = self.core_balancer.get_optimal_core(workload_profile)
                    if core_id is not None:
                        self._execute_on_single_core(task, workload_profile, core_id)
                    else:
                        # No available cores, requeue
                        self._requeue_task(task, workload_profile)
                
                elif workload_profile.can_split:
                    # Multi-core parallel execution
                    available_cores = self._get_available_cores(workload_profile.parallelism_level)
                    if len(available_cores) >= workload_profile.parallelism_level:
                        self._execute_on_multiple_cores(task, workload_profile, available_cores)
                    else:
                        # Not enough cores available, requeue
                        self._requeue_task(task, workload_profile)
                
                else:
                    # Sequential multi-core execution
                    core_id = self.core_balancer.get_optimal_core(workload_profile)
                    if core_id is not None:
                        self._execute_on_single_core(task, workload_profile, core_id)
                    else:
                        self._requeue_task(task, workload_profile)
                
                self.metrics['total_scheduled'] += 1
                
            except Exception as e:
                print(f"❌ Core scheduling error: {e}")
                task.status = TaskStatus.FAILED
                task.error_message = str(e)
                self.metrics['total_failed'] += 1
    
    def _execute_on_single_core(self, task: ComputeTask, workload_profile: NPUWorkloadProfile, core_id: int):
        """Execute task on single NPU core"""
        # Mark core as busy
        self.core_balancer.update_core_status(core_id, NPUCoreStatus.BUSY)
        
        # Track task
        self.active_tasks[task.task_id] = {
            'task': task,
            'core_id': core_id,
            'start_time': time.time(),
            'workload': workload_profile
        }
        
        # Start execution thread
        execution_thread = threading.Thread(
            target=self._single_core_execution,
            args=(task, workload_profile, core_id),
            name=f"npu_core_{core_id}_execution",
            daemon=True
        )
        execution_thread.start()
        
        print(f"🧠 Executing on NPU core {core_id}: {task.task_id}")
    
    def _execute_on_multiple_cores(self, task: ComputeTask, workload_profile: NPUWorkloadProfile, core_ids: List[int]):
        """Execute task across multiple NPU cores"""
        # Mark cores as busy
        for core_id in core_ids:
            self.core_balancer.update_core_status(core_id, NPUCoreStatus.BUSY)
        
        # Track task
        self.active_tasks[task.task_id] = {
            'task': task,
            'core_ids': core_ids,
            'start_time': time.time(),
            'workload': workload_profile
        }
        
        # Start parallel execution thread
        execution_thread = threading.Thread(
            target=self._multi_core_execution,
            args=(task, workload_profile, core_ids),
            name=f"npu_multi_core_execution",
            daemon=True
        )
        execution_thread.start()
        
        print(f"🧠 Executing on NPU cores {core_ids}: {task.task_id}")
    
    def _single_core_execution(self, task: ComputeTask, workload_profile: NPUWorkloadProfile, core_id: int):
        """Single core execution implementation"""
        try:
            # Simulate NPU computation
            compute_time = workload_profile.estimated_compute_time
            time.sleep(compute_time)
            
            # Update core metrics
            self.core_balancer.cores[core_id].task_count += 1
            self.core_balancer.cores[core_id].last_task_time = time.time()
            
            # Complete task
            task.status = TaskStatus.COMPLETED
            task.completed_time = time.time()
            
            # Update scheduler metrics
            latency = task.completed_time - task.started_time
            self._update_metrics(latency)
            
            print(f"✅ NPU core {core_id} completed: {task.task_id} ({latency*1000:.1f}ms)")
            
        except Exception as e:
            print(f"❌ NPU core {core_id} execution error: {e}")
            task.status = TaskStatus.FAILED
            task.error_message = str(e)
            self.core_balancer.cores[core_id].error_count += 1
            self.metrics['total_failed'] += 1
        
        finally:
            # Mark core as available
            self.core_balancer.update_core_status(core_id, NPUCoreStatus.IDLE)
            # Remove from active tasks
            if task.task_id in self.active_tasks:
                del self.active_tasks[task.task_id]
    
    def _multi_core_execution(self, task: ComputeTask, workload_profile: NPUWorkloadProfile, core_ids: List[int]):
        """Multi-core execution implementation"""
        try:
            # Simulate parallel NPU computation
            # In real implementation, this would split the workload
            compute_time = workload_profile.estimated_compute_time / len(core_ids)
            time.sleep(compute_time)
            
            # Update core metrics
            for core_id in core_ids:
                self.core_balancer.cores[core_id].task_count += 1
                self.core_balancer.cores[core_id].last_task_time = time.time()
            
            # Complete task
            task.status = TaskStatus.COMPLETED
            task.completed_time = time.time()
            
            # Update scheduler metrics
            latency = task.completed_time - task.started_time
            self._update_metrics(latency)
            
            print(f"✅ NPU cores {core_ids} completed: {task.task_id} ({latency*1000:.1f}ms)")
            
        except Exception as e:
            print(f"❌ NPU multi-core execution error: {e}")
            task.status = TaskStatus.FAILED
            task.error_message = str(e)
            for core_id in core_ids:
                self.core_balancer.cores[core_id].error_count += 1
            self.metrics['total_failed'] += 1
        
        finally:
            # Mark cores as available
            for core_id in core_ids:
                self.core_balancer.update_core_status(core_id, NPUCoreStatus.IDLE)
            # Remove from active tasks
            if task.task_id in self.active_tasks:
                del self.active_tasks[task.task_id]
    
    def _get_available_cores(self, required_count: int) -> List[int]:
        """Get available cores"""
        available = []
        for core_id, core in self.core_balancer.cores.items():
            if core.status == NPUCoreStatus.IDLE and core.temperature < 85.0:
                available.append(core_id)
                if len(available) >= required_count:
                    break
        return available
    
    def _requeue_task(self, task: ComputeTask, workload_profile: NPUWorkloadProfile):
        """Requeue task when no cores available"""
        # Re-add to queue with slight priority boost
        priority = (max(0, task.priority.value - 1), time.time())
        self.task_queue.put((priority, task, workload_profile))
        print(f"🔄 Task requeued: {task.task_id} (no available cores)")
    
    def _update_metrics(self, latency: float):
        """Update scheduler metrics"""
        self.metrics['total_completed'] += 1
        
        # Update average latency
        n = self.metrics['total_completed']
        self.metrics['average_latency'] = (
            (self.metrics['average_latency'] * (n - 1) + latency) / n
        )
    
    def get_scheduler_metrics(self) -> Dict[str, Any]:
        """Get comprehensive scheduler metrics"""
        balance_metrics = self.core_balancer.get_balance_metrics()
        
        return {
            'scheduler_status': 'active' if self.scheduler_active else 'inactive',
            'task_metrics': {
                'total_scheduled': self.metrics['total_scheduled'],
                'total_completed': self.metrics['total_completed'],
                'total_failed': self.metrics['total_failed'],
                'success_rate': (
                    self.metrics['total_completed'] / max(1, self.metrics['total_scheduled']) * 100
                ),
                'average_latency_ms': self.metrics['average_latency'] * 1000
            },
            'core_balance': balance_metrics,
            'workload_stats': self.workload_analyzer.analysis_stats,
            'active_tasks': len(self.active_tasks),
            'queue_depth': self.task_queue.qsize()
        }
    
    def print_scheduler_status(self):
        """Print comprehensive scheduler status"""
        metrics = self.get_scheduler_metrics()
        
        print("\n" + "="*60)
        print("🧠 RK3588 MULTI-CORE NPU SCHEDULER STATUS")
        print("="*60)
        
        # Scheduler overview
        print(f"Scheduler Status: {'🟢 ACTIVE' if self.scheduler_active else '🔴 INACTIVE'}")
        print(f"Active Tasks: {metrics['active_tasks']}")
        print(f"Queue Depth: {metrics['queue_depth']}")
        
        # Task metrics
        task_metrics = metrics['task_metrics']
        print(f"\n📊 Task Metrics:")
        print(f"  Total Scheduled: {task_metrics['total_scheduled']}")
        print(f"  Total Completed: {task_metrics['total_completed']}")
        print(f"  Total Failed: {task_metrics['total_failed']}")
        print(f"  Success Rate: {task_metrics['success_rate']:.1f}%")
        print(f"  Average Latency: {task_metrics['average_latency_ms']:.1f}ms")
        
        # Core balance
        balance = metrics['core_balance']
        print(f"\n⚖️  Core Balance:")
        print(f"  Average Utilization: {balance['average_utilization']:.1f}%")
        print(f"  Max Temperature: {balance['max_temperature']:.1f}°C")
        print(f"  Idle Cores: {balance['idle_cores']}/3")
        print(f"  Busy Cores: {balance['busy_cores']}/3")
        
        if balance['thermal_throttled'] > 0:
            print(f"  🌡️  Thermal Throttled Cores: {balance['thermal_throttled']}")
        
        # Core details
        print(f"\n🔍 Core Details:")
        for core_id, core_data in balance['core_details'].items():
            status_icon = {
                'idle': '🟢',
                'busy': '🔴',
                'thermal_throttle': '🌡️',
                'error': '❌'
            }.get(core_data['status'], '❓')
            
            print(f"  {status_icon} Core {core_id}: {core_data['status']} "
                  f"({core_data['utilization']:.1f}%, {core_data['temperature']:.1f}°C) "
                  f"Tasks: {core_data['task_count']}, Errors: {core_data['error_count']}")
        
        # Workload statistics
        print(f"\n📈 Workload Statistics:")
        for workload_type, count in metrics['workload_stats'].items():
            if count > 0:
                print(f"  {workload_type.replace('_', ' ').title()}: {count}")
        
        print("="*60)

# Global scheduler instance
_npu_scheduler = None

def get_npu_scheduler() -> RK3588NPUScheduler:
    """Get global NPU scheduler instance"""
    global _npu_scheduler
    if _npu_scheduler is None:
        _npu_scheduler = RK3588NPUScheduler()
    return _npu_scheduler

def initialize_npu_scheduler() -> RK3588NPUScheduler:
    """Initialize and start the NPU scheduler"""
    global _npu_scheduler
    _npu_scheduler = RK3588NPUScheduler()
    _npu_scheduler.start_scheduler()
    return _npu_scheduler

def shutdown_npu_scheduler():
    """Shutdown the NPU scheduler"""
    global _npu_scheduler
    if _npu_scheduler is not None:
        _npu_scheduler.stop_scheduler()
        _npu_scheduler = None

if __name__ == "__main__":
    # Test the NPU scheduler
    print("🧠 Testing RK3588 Multi-Core NPU Scheduler...")
    
    # Initialize scheduler
    scheduler = initialize_npu_scheduler()
    
    # Create test tasks
    import numpy as np
    
    # Test different workload types
    test_tasks = [
        ("cnn_inference_1", "cnn_inference", NPUWorkloadType.CNN_INFERENCE),
        ("dnn_inference_1", "dnn_inference", NPUWorkloadType.DNN_INFERENCE),
        ("matrix_ops_1", "matrix_multiplication", NPUWorkloadType.MATRIX_OPS),
        ("image_process_1", "image_preprocessing", NPUWorkloadType.IMAGE_PROCESSING),
        ("vector_ops_1", "vector_operations", NPUWorkloadType.VECTOR_OPS),
    ]
    
    # Submit test tasks
    for task_id, task_type, workload_type in test_tasks:
        task = ComputeTask(
            task_id=task_id,
            task_type=task_type,
            priority=TaskPriority.NORMAL,
            device_preference=ComputeDeviceType.NPU,
            input_data=np.random.randn(224, 224, 3).astype(np.float32)
        )
        scheduler.schedule_task(task)
    
    # Wait for processing
    time.sleep(15)
    
    # Print final status
    scheduler.print_scheduler_status()
    
    # Shutdown
    shutdown_npu_scheduler()
    print("✅ NPU scheduler test completed")
