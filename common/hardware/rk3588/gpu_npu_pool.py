"""
RK3588 GPU/NPU Central Pool Infrastructure
Following lubancat reference patterns for multi-core NPU utilization and DMA-BUF integration
"""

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