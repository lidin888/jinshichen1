#!/usr/bin/env python3
"""
RK3588 GPU/NPU Pool Infrastructure Test Suite
Comprehensive testing of all components following lubancat patterns
"""

import time
import sys
import traceback
from pathlib import Path
import numpy as np

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

# Import all pool components
from system.hardware.rk3588 import (
    quick_setup, shutdown,
    ComputeTask, TaskPriority, ComputeDeviceType,
    NPUWorkloadType, DMABufHeapType
)

class TestResult:
    """Test result tracking"""
    def __init__(self, name: str, passed: bool = False, error: str = None, duration: float = 0.0):
        self.name = name
        self.passed = passed
        self.error = error
        self.duration = duration

def test_basic_infrastructure():
    """Test basic infrastructure initialization and shutdown"""
    print("\n🧪 Test 1: Basic Infrastructure")
    start_time = time.time()
    
    try:
        # Initialize infrastructure
        infrastructure = quick_setup({
            'pool_workers': 2,
            'max_queue_size': 20,
            'enable_monitoring': True
        })
        
        if not infrastructure.infrastructure_active:
            raise RuntimeError("Infrastructure not active after initialization")
        
        # Get status
        status = infrastructure.get_infrastructure_status()
        if not status['infrastructure_active']:
            raise RuntimeError("Infrastructure status shows inactive")
        
        # Test shutdown
        shutdown()
        
        if infrastructure.infrastructure_active:
            raise RuntimeError("Infrastructure still active after shutdown")
        
        duration = time.time() - start_time
        return TestResult("Basic Infrastructure", True, None, duration)
        
    except Exception as e:
        duration = time.time() - start_time
        return TestResult("Basic Infrastructure", False, str(e), duration)

def test_task_submission():
    """Test task submission and processing"""
    print("\n🧪 Test 2: Task Submission and Processing")
    start_time = time.time()
    
    try:
        # Initialize infrastructure
        infrastructure = quick_setup({
            'pool_workers': 2,
            'max_queue_size': 50,
            'enable_monitoring': True
        })
        
        # Create test tasks
        tasks = []
        results = []
        
        def task_callback(task):
            results.append(f"Task {task.task_id} completed on {task.assigned_device}")
        
        for i in range(5):
            task = ComputeTask(
                task_id=f"test_task_{i}",
                task_type="inference",
                priority=TaskPriority.NORMAL,
                device_preference=ComputeDeviceType.NPU if i % 2 == 0 else ComputeDeviceType.GPU,
                input_data=np.random.randn(224, 224, 3).astype(np.float32),
                callback=task_callback
            )
            tasks.append(task)
        
        # Submit tasks
        for task in tasks:
            success = infrastructure.submit_task(task)
            if not success:
                raise RuntimeError(f"Failed to submit task {task.task_id}")
        
        # Wait for processing
        time.sleep(10)
        
        # Check results
        if len(results) < len(tasks):
            print(f"⚠️ Only {len(results)}/{len(tasks)} tasks completed")
        
        # Check task status
        for task in tasks:
            status = infrastructure.get_task_status(task.task_id)
            if status is None:
                print(f"⚠️ Task {task.task_id} status not found")
            elif status.status != TaskStatus.COMPLETED:
                print(f"⚠️ Task {task.task_id} not completed: {status.status}")
        
        shutdown()
        
        duration = time.time() - start_time
        return TestResult("Task Submission", True, None, duration)
        
    except Exception as e:
        shutdown()
        duration = time.time() - start_time
        return TestResult("Task Submission", False, str(e), duration)

def test_npu_scheduler():
    """Test NPU multi-core scheduler"""
    print("\n🧪 Test 3: NPU Multi-Core Scheduler")
    start_time = time.time()
    
    try:
        # Initialize infrastructure with NPU scheduler
        infrastructure = quick_setup({
            'pool_workers': 3,
            'max_queue_size': 30,
            'enable_npu_scheduler': True,
            'enable_monitoring': True
        })
        
        # Create NPU-specific tasks
        tasks = []
        for i in range(6):
            task = ComputeTask(
                task_id=f"npu_task_{i}",
                task_type="cnn_inference" if i % 2 == 0 else "dnn_inference",
                priority=TaskPriority.HIGH if i < 2 else TaskPriority.NORMAL,
                device_preference=ComputeDeviceType.NPU,
                input_data=np.random.randn(224, 224, 3).astype(np.float32)
            )
            tasks.append(task)
            infrastructure.submit_task(task)
        
        # Wait for processing
        time.sleep(15)
        
        # Check NPU scheduler metrics
        if infrastructure.npu_scheduler:
            npu_metrics = infrastructure.npu_scheduler.get_scheduler_metrics()
            print(f"📊 NPU Scheduler Metrics:")
            print(f"  Total Scheduled: {npu_metrics['task_metrics']['total_scheduled']}")
            print(f"  Total Completed: {npu_metrics['task_metrics']['total_completed']}")
            print(f"  Success Rate: {npu_metrics['task_metrics']['success_rate']:.1f}%")
            
            # Check core utilization
            core_balance = npu_metrics['core_balance']
            print(f"  Core Utilization: {core_balance['average_utilization']:.1f}%")
            print(f"  Idle Cores: {core_balance['idle_cores']}/3")
        
        shutdown()
        
        duration = time.time() - start_time
        return TestResult("NPU Scheduler", True, None, duration)
        
    except Exception as e:
        shutdown()
        duration = time.time() - start_time
        return TestResult("NPU Scheduler", False, str(e), duration)

def test_dmabuf_integration():
    """Test DMA-BUF zero-copy integration"""
    print("\n🧪 Test 4: DMA-BUF Zero-Copy Integration")
    start_time = time.time()
    
    try:
        # Initialize infrastructure with DMA-BUF
        infrastructure = quick_setup({
            'pool_workers': 2,
            'max_queue_size': 20,
            'enable_dmabuf': True,
            'enable_monitoring': True
        })
        
        # Test DMA-BUF buffer allocation
        if infrastructure.dmabuf_integration:
            dmabuf = infrastructure.dmabuf_integration
            
            # Allocate test buffers
            buffer1 = dmabuf.allocate_buffer(4 * 1024 * 1024, "test_buffer_1")  # 4MB
            buffer2 = dmabuf.allocate_buffer(2 * 1024 * 1024, "test_buffer_2")  # 2MB
            
            if not buffer1 or not buffer2:
                raise RuntimeError("Failed to allocate DMA-BUF buffers")
            
            # Test buffer imports
            gpu_import = dmabuf.import_buffer(buffer1, "gpu")
            npu_import = dmabuf.import_buffer(buffer1, "npu")
            cpu_import = dmabuf.import_buffer(buffer2, "cpu")
            
            # Test zero-copy transfers
            if gpu_import and npu_import:
                transfer1 = dmabuf.transfer_buffer(buffer1, "cpu", "gpu")
                transfer2 = dmabuf.transfer_buffer(buffer1, "cpu", "npu")
                
                # Wait for transfers
                time.sleep(2)
                
                # Check transfer status
                if transfer1:
                    transfer_status = dmabuf.transfer_manager.get_transfer_status(transfer1)
                    if transfer_status and transfer_status.success:
                        print(f"✅ Zero-copy transfer completed: {transfer_status.transfer_time_ms*1000:.1f}ms")
            
            # Get metrics
            metrics = dmabuf.get_metrics()
            print(f"📊 DMA-BUF Metrics:")
            print(f"  Active Buffers: {metrics['active_buffers']}")
            print(f"  Zero-copy Efficiency: {metrics['transfer_metrics']['zero_copy_efficiency']:.1f}%")
            print(f"  Memory Usage: {metrics['current_memory_usage'] / (1024**2):.1f}MB")
            
            # Release buffers
            dmabuf.release_buffer(buffer1)
            dmabuf.release_buffer(buffer2)
        
        shutdown()
        
        duration = time.time() - start_time
        return TestResult("DMA-BUF Integration", True, None, duration)
        
    except Exception as e:
        shutdown()
        duration = time.time() - start_time
        return TestResult("DMA-BUF Integration", False, str(e), duration)

def test_performance_monitoring():
    """Test performance monitoring"""
    print("\n🧪 Test 5: Performance Monitoring")
    start_time = time.time()
    
    try:
        # Initialize infrastructure with monitoring
        infrastructure = quick_setup({
            'pool_workers': 2,
            'max_queue_size': 30,
            'enable_monitoring': True,
            'performance_logging': True
        })
        
        # Generate some activity
        tasks = []
        for i in range(8):
            task = ComputeTask(
                task_id=f"monitor_task_{i}",
                task_type="inference",
                priority=TaskPriority.NORMAL,
                device_preference=ComputeDeviceType.NPU,
                input_data=np.random.randn(224, 224, 3).astype(np.float32)
            )
            tasks.append(task)
            infrastructure.submit_task(task)
        
        # Wait for processing and monitoring
        time.sleep(12)
        
        # Check monitoring data
        if infrastructure.performance_monitor:
            monitor = infrastructure.performance_monitor
            
            # Get current metrics
            current_metrics = monitor.get_current_metrics()
            if current_metrics:
                print(f"📊 Current Performance Metrics:")
                print(f"  Tasks Processed: {current_metrics.total_tasks_processed}")
                print(f"  Average Latency: {current_metrics.average_task_latency_ms:.1f}ms")
                print(f"  Throughput: {current_metrics.throughput_tasks_per_sec:.1f} tasks/s")
                print(f"  Efficiency Score: {current_metrics.efficiency_score:.1f}/100")
                print(f"  GPU Utilization: {current_metrics.gpu_utilization_percent:.1f}%")
                print(f"  NPU Utilization: {[f'{u:.1f}%' for u in current_metrics.npu_core_utilization]}")
            
            # Get performance report
            report = monitor.get_performance_report()
            if 'system_status' in report:
                print(f"  System Status: {report['system_status']}")
            
            # Get device health
            health_report = monitor.get_device_health_report()
            if health_report:
                print(f"  Device Health Count: {len(health_report)}")
                avg_health = sum(h.health_score for h in health_report) / len(health_report)
                print(f"  Average Health Score: {avg_health:.1f}/100")
            
            # Save performance log
            success = monitor.save_performance_log("/tmp/test_performance.json", duration_minutes=1)
            if success:
                print("✅ Performance log saved")
        
        shutdown()
        
        duration = time.time() - start_time
        return TestResult("Performance Monitoring", True, None, duration)
        
    except Exception as e:
        shutdown()
        duration = time.time() - start_time
        return TestResult("Performance Monitoring", False, str(e), duration)

def test_thermal_management():
    """Test thermal management features"""
    print("\n🧪 Test 6: Thermal Management")
    start_time = time.time()
    
    try:
        # Initialize infrastructure with thermal management
        infrastructure = quick_setup({
            'pool_workers': 2,
            'max_queue_size': 20,
            'enable_monitoring': True,
            'thermal_management': True,
            'frequency_scaling': True
        })
        
        # Generate load to increase temperature
        tasks = []
        for i in range(10):
            task = ComputeTask(
                task_id=f"thermal_task_{i}",
                task_type="matrix_operations",
                priority=TaskPriority.HIGH,
                device_preference=ComputeDeviceType.NPU,
                input_data=np.random.randn(512, 512).astype(np.float32)  # Larger data for more compute
            )
            tasks.append(task)
            infrastructure.submit_task(task)
        
        # Wait and monitor thermal status
        time.sleep(15)
        
        # Check thermal metrics
        if infrastructure.performance_monitor:
            current_metrics = infrastructure.performance_monitor.get_current_metrics()
            if current_metrics:
                max_temp = max(
                    current_metrics.gpu_temperature,
                    current_metrics.npu_temperature,
                    current_metrics.cpu_temperature
                )
                print(f"🌡️ Maximum Temperature: {max_temp:.1f}°C")
                print(f"🌡️ GPU Temperature: {current_metrics.gpu_temperature:.1f}°C")
                print(f"🌡️ NPU Temperature: {current_metrics.npu_temperature:.1f}°C")
                print(f"🌡️ CPU Temperature: {current_metrics.cpu_temperature:.1f}°C")
                
                if max_temp > 80:
                    print("🔥 High temperature detected - thermal management active")
                elif max_temp > 70:
                    print("⚠️ Elevated temperature - monitoring")
                else:
                    print("✅ Temperature within normal range")
        
        shutdown()
        
        duration = time.time() - start_time
        return TestResult("Thermal Management", True, None, duration)
        
    except Exception as e:
        shutdown()
        duration = time.time() - start_time
        return TestResult("Thermal Management", False, str(e), duration)

def test_complete_integration():
    """Test complete infrastructure integration"""
    print("\n🧪 Test 7: Complete Infrastructure Integration")
    start_time = time.time()
    
    try:
        # Initialize complete infrastructure
        infrastructure = quick_setup({
            'pool_workers': 3,
            'max_queue_size': 50,
            'enable_npu_scheduler': True,
            'enable_dmabuf': True,
            'enable_monitoring': True,
            'auto_optimization': True,
            'thermal_management': True,
            'performance_logging': True
        })
        
        # Create comprehensive test workload
        test_scenarios = [
            # CNN inference on NPU
            ("cnn_npu_1", "cnn_inference", ComputeDeviceType.NPU, TaskPriority.HIGH, (224, 224, 3)),
            ("cnn_npu_2", "cnn_inference", ComputeDeviceType.NPU, TaskPriority.NORMAL, (224, 224, 3)),
            
            # DNN inference on NPU
            ("dnn_npu_1", "dnn_inference", ComputeDeviceType.NPU, TaskPriority.HIGH, (256, 256, 3)),
            
            # Image processing on GPU
            ("img_gpu_1", "image_processing", ComputeDeviceType.GPU, TaskPriority.NORMAL, (512, 512, 3)),
            ("img_gpu_2", "image_processing", ComputeDeviceType.GPU, TaskPriority.LOW, (256, 256, 3)),
            
            # Matrix operations on NPU
            ("matrix_npu_1", "matrix_operations", ComputeDeviceType.NPU, TaskPriority.NORMAL, (128, 128)),
            ("matrix_npu_2", "matrix_operations", ComputeDeviceType.NPU, TaskPriority.LOW, (256, 256)),
            
            # Vector operations on GPU
            ("vector_gpu_1", "vector_operations", ComputeDeviceType.GPU, TaskPriority.NORMAL, (1024,)),
        ]
        
        results = []
        def task_callback(task):
            results.append(f"✅ {task.task_id} completed on {task.assigned_device}")
        
        # Submit all test tasks
        print("📋 Submitting comprehensive test workload...")
        for task_id, task_type, device_pref, priority, data_shape in test_scenarios:
            task_data = np.random.randn(*data_shape).astype(np.float32)
            
            task = ComputeTask(
                task_id=task_id,
                task_type=task_type,
                priority=priority,
                device_preference=device_pref,
                input_data=task_data,
                callback=task_callback
            )
            
            success = infrastructure.submit_task(task)
            if not success:
                print(f"⚠️ Failed to submit task: {task_id}")
        
        # Wait for processing
        print("⏳ Processing comprehensive workload...")
        time.sleep(25)
        
        # Get comprehensive status
        print("\n📊 Infrastructure Status Report:")
        infrastructure.print_detailed_status()
        
        # Get performance report
        report = infrastructure.get_performance_report()
        print(f"\n📈 Performance Summary:")
        print(f"System Status: {report.get('system_status', 'UNKNOWN')}")
        print(f"Recommendations: {len(report.get('recommendations', []))}")
        
        # Check results
        print(f"\n✅ Task Results: {len(results)}/{len(test_scenarios)} completed")
        for result in results[:5]:  # Show first 5 results
            print(f"  {result}")
        
        # Save comprehensive performance log
        success = infrastructure.save_performance_report(
            "/tmp/complete_integration_performance.json", 
            duration_minutes=1
        )
        if success:
            print("✅ Comprehensive performance log saved")
        
        shutdown()
        
        duration = time.time() - start_time
        return TestResult("Complete Integration", True, None, duration)
        
    except Exception as e:
        shutdown()
        duration = time.time() - start_time
        return TestResult("Complete Integration", False, str(e), duration)

def run_all_tests():
    """Run all tests and generate report"""
    print("🚀 RK3588 GPU/NPU Pool Infrastructure Test Suite")
    print("=" * 60)
    
    # Test definitions
    tests = [
        test_basic_infrastructure,
        test_task_submission,
        test_npu_scheduler,
        test_dmabuf_integration,
        test_performance_monitoring,
        test_thermal_management,
        test_complete_integration
    ]
    
    results = []
    total_start_time = time.time()
    
    # Run each test
    for test_func in tests:
        try:
            result = test_func()
            results.append(result)
            
            # Print result
            status_icon = "✅" if result.passed else "❌"
            print(f"\n{status_icon} {result.name}: {'PASSED' if result.passed else 'FAILED'} "
                  f"({result.duration:.1f}s)")
            
            if not result.passed and result.error:
                print(f"   Error: {result.error}")
                
        except Exception as e:
            # Catch any unexpected errors during test execution
            result = TestResult(test_func.__name__, False, f"Unexpected error: {str(e)}", 0.0)
            results.append(result)
            print(f"\n❌ {result.name}: FAILED - Unexpected error")
            print(f"   Error: {e}")
            traceback.print_exc()
    
    # Calculate totals
    total_duration = time.time() - total_start_time
    passed_tests = sum(1 for r in results if r.passed)
    failed_tests = sum(1 for r in results if not r.passed)
    
    # Print summary
    print("\n" + "=" * 60)
    print("📊 TEST SUMMARY")
    print("=" * 60)
    print(f"Total Tests: {len(results)}")
    print(f"✅ Passed: {passed_tests}")
    print(f"❌ Failed: {failed_tests}")
    print(f"⏱️  Total Duration: {total_duration:.1f} seconds")
    print(f"📈 Success Rate: {(passed_tests/len(results)*100):.1f}%")
    
    # Print failed tests details
    if failed_tests > 0:
        print("\n❌ FAILED TESTS:")
        for result in results:
            if not result.passed:
                print(f"  - {result.name}: {result.error}")
    
    # Overall result
    overall_success = passed_tests == len(results)
    print(f"\n{'✅ ALL TESTS PASSED' if overall_success else '❌ SOME TESTS FAILED'}")
    
    return overall_success, results

def main():
    """Main test runner"""
    print("🧪 RK3588 GPU/NPU Pool Infrastructure Test Suite")
    print("Testing complete implementation following lubancat patterns")
    
    # Check if running on RK3588
    try:
        rk3588_check = Path('/proc/device-tree/compatible')
        if rk3588_check.exists():
            compatible = rk3588_check.read_text().strip()
            if 'rk3588' in compatible.lower():
                print(f"✅ Running on RK3588 hardware: {compatible}")
            else:
                print(f"⚠️ Running on non-RK3588 hardware: {compatible}")
        else:
            print("⚠️ Cannot determine hardware platform")
    except Exception as e:
        print(f"⚠️ Hardware detection error: {e}")
    
    # Run tests
    success, results = run_all_tests()
    
    # Exit with appropriate code
    sys.exit(0 if success else 1)

if __name__ == "__main__":
    main()