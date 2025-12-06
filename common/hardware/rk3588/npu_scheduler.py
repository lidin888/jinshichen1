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