#!/usr/bin/env python3
"""
RK3588 GPU/NPU Pool Infrastructure Usage Examples
Demonstrates how to use the complete infrastructure following lubancat patterns
"""

import time
import numpy as np
from pathlib import Path

# Import the infrastructure
from system.hardware.rk3588 import (
    quick_setup, shutdown,
    ComputeTask, TaskPriority, ComputeDeviceType,
    NPUWorkloadType, DMABufHeapType
)

def example_basic_usage():
    """Basic usage example"""
    print("\n🚀 Example 1: Basic Infrastructure Usage")
    print("-" * 50)
    
    # Quick setup with default configuration
    infrastructure = quick_setup()
    
    try:
        # Create a simple compute task
        task = ComputeTask(
            task_id="basic_example_1",
            task_type="cnn_inference",
            priority=TaskPriority.NORMAL,
            device_preference=ComputeDeviceType.NPU,  # Use NPU for neural network inference
            input_data=np.random.randn(224, 224, 3).astype(np.float32)
        )
        
        # Submit task
        success = infrastructure.submit_task(task)
        print(f"Task submission: {'✅ Success' if success else '❌ Failed'}")
        
        # Wait for completion
        time.sleep(5)
        
        # Check status
        status = infrastructure.get_task_status(task.task_id)
        if status:
            print(f"Task status: {status.status.value}")
            if status.assigned_device:
                print(f"Assigned device: {status.assigned_device}")
        
        # Print infrastructure status
        infrastructure.print_detailed_status()
        
    finally:
        shutdown()

def example_batch_processing():
    """Batch processing example"""
    print("\n🚀 Example 2: Batch Processing")
    print("-" * 50)
    
    # Setup with custom configuration
    infrastructure = quick_setup({
        'pool_workers': 4,
        'max_queue_size': 100,
        'enable_npu_scheduler': True,
        'enable_monitoring': True
    })
    
    try:
        results = []
        
        def task_callback(task):
            results.append(f"Task {task.task_id} completed on {task.assigned_device}")
        
        # Create batch of tasks
        batch_size = 10
        tasks = []
        
        for i in range(batch_size):
            task = ComputeTask(
                task_id=f"batch_task_{i}",
                task_type="dnn_inference",
                priority=TaskPriority.HIGH if i < 3 else TaskPriority.NORMAL,
                device_preference=ComputeDeviceType.NPU,
                input_data=np.random.randn(256, 256, 3).astype(np.float32),
                callback=task_callback
            )
            tasks.append(task)
        
        # Submit all tasks
        print(f"Submitting {batch_size} tasks...")
        for task in tasks:
            infrastructure.submit_task(task)
        
        # Wait for batch completion
        print("Processing batch...")
        time.sleep(15)
        
        # Check results
        print(f"Completed tasks: {len(results)}/{batch_size}")
        for result in results[:3]:  # Show first 3 results
            print(f"  {result}")
        
        # Get performance metrics
        report = infrastructure.get_performance_report()
        if 'current_performance' in report:
            perf = report['current_performance']
            print(f"Average latency: {perf.get('average_task_latency_ms', 0):.1f}ms")
            print(f"Throughput: {perf.get('throughput_tasks_per_sec', 0):.1f} tasks/s")
        
    finally:
        shutdown()

def example_mixed_workload():
    """Mixed workload example (GPU + NPU)"""
    print("\n🚀 Example 3: Mixed GPU/NPU Workload")
    print("-" * 50)
    
    infrastructure = quick_setup({
        'pool_workers': 3,
        'enable_npu_scheduler': True,
        'enable_dmabuf': True,
        'enable_monitoring': True
    })
    
    try:
        # Define mixed workload
        workload = [
            # CNN inference on NPU
            ("cnn_npu_1", "cnn_inference", ComputeDeviceType.NPU, (224, 224, 3)),
            ("cnn_npu_2", "cnn_inference", ComputeDeviceType.NPU, (224, 224, 3)),
            
            # Image processing on GPU
            ("img_gpu_1", "image_processing", ComputeDeviceType.GPU, (512, 512, 3)),
            ("img_gpu_2", "image_processing", ComputeDeviceType.GPU, (256, 256, 3)),
            
            # DNN inference on NPU
            ("dnn_npu_1", "dnn_inference", ComputeDeviceType.NPU, (256, 256, 3)),
            
            # Matrix operations on NPU
            ("matrix_npu_1", "matrix_operations", ComputeDeviceType.NPU, (128, 128)),
            
            # Vector operations on GPU
            ("vector_gpu_1", "vector_operations", ComputeDeviceType.GPU, (1024,)),
        ]
        
        # Submit mixed workload
        print("Submitting mixed workload...")
        for task_id, task_type, device_pref, data_shape in workload:
            task_data = np.random.randn(*data_shape).astype(np.float32)
            
            task = ComputeTask(
                task_id=task_id,
                task_type=task_type,
                priority=TaskPriority.NORMAL,
                device_preference=device_pref,
                input_data=task_data
            )
            
            infrastructure.submit_task(task)
        
        # Wait for processing
        print("Processing mixed workload...")
        time.sleep(20)
        
        # Print comprehensive status
        infrastructure.print_detailed_status()
        
        # Show device utilization
        status = infrastructure.get_infrastructure_status()
        if 'compute_pool' in status and status['compute_pool']['active']:
            pool_status = status['compute_pool']
            print(f"Available devices: {len(pool_status.get('available_devices', []))}")
            print(f"Queue depth: {pool_status.get('queue_depth', 0)}")
        
    finally:
        shutdown()

def example_dma_buffering():
    """DMA-BUF zero-copy example"""
    print("\n🚀 Example 4: DMA-BUF Zero-Copy Buffering")
    print("-" * 50)
    
    infrastructure = quick_setup({
        'enable_dmabuf': True,
        'enable_monitoring': True
    })
    
    try:
        if not infrastructure.dmabuf_integration:
            print("⚠️ DMA-BUF integration not available")
            return
        
        dmabuf = infrastructure.dmabuf_integration
        
        # Allocate DMA-BUF buffers
        print("Allocating DMA-BUF buffers...")
        buffer1 = dmabuf.allocate_buffer(4 * 1024 * 1024, "example_buffer_1", DMABufHeapType.SYSTEM)
        buffer2 = dmabuf.allocate_buffer(2 * 1024 * 1024, "example_buffer_2", DMABufHeapType.CMA)
        
        if buffer1 and buffer2:
            print(f"✅ Allocated buffers: {buffer1} ({4}MB), {buffer2} ({2}MB)")
            
            # Import buffers to different devices
            print("Importing buffers to compute devices...")
            gpu_import = dmabuf.import_buffer(buffer1, "gpu")
            npu_import = dmabuf.import_buffer(buffer1, "npu")
            cpu_import = dmabuf.import_buffer(buffer2, "cpu")
            
            if gpu_import and npu_import and cpu_import:
                print("✅ Successfully imported buffers to all devices")
                
                # Perform zero-copy transfers
                print("Performing zero-copy transfers...")
                transfer1 = dmabuf.transfer_buffer(buffer1, "cpu", "gpu")
                transfer2 = dmabuf.transfer_buffer(buffer1, "cpu", "npu")
                
                # Wait for transfers
                time.sleep(3)
                
                # Check transfer status
                if transfer1:
                    status1 = dmabuf.transfer_manager.get_transfer_status(transfer1)
                    if status1 and status1.success:
                        print(f"✅ Transfer 1 completed in {status1.transfer_time_ms*1000:.1f}ms")
                
                if transfer2:
                    status2 = dmabuf.transfer_manager.get_transfer_status(transfer2)
                    if status2 and status2.success:
                        print(f"✅ Transfer 2 completed in {status2.transfer_time_ms*1000:.1f}ms")
            
            # Show DMA-BUF metrics
            metrics = dmabuf.get_metrics()
            print(f"\n📊 DMA-BUF Metrics:")
            print(f"  Active buffers: {metrics['active_buffers']}")
            print(f"  Memory usage: {metrics['current_memory_usage'] / (1024**2):.1f}MB")
            print(f"  Zero-copy efficiency: {metrics['transfer_metrics']['zero_copy_efficiency']:.1f}%")
            
            # Release buffers
            print("Releasing buffers...")
            dmabuf.release_buffer(buffer1)
            dmabuf.release_buffer(buffer2)
        else:
            print("❌ Failed to allocate DMA-BUF buffers")
        
    finally:
        shutdown()

def example_performance_optimization():
    """Performance optimization example"""
    print("\n🚀 Example 5: Performance Optimization")
    print("-" * 50)
    
    infrastructure = quick_setup({
        'pool_workers': 4,
        'enable_npu_scheduler': True,
        'enable_monitoring': True,
        'auto_optimization': True,
        'thermal_management': True
    })
    
    try:
        print("Running performance optimization example...")
        
        # Phase 1: Warm-up
        print("Phase 1: Warm-up (5 tasks)")
        for i in range(5):
            task = ComputeTask(
                task_id=f"warmup_{i}",
                task_type="inference",
                priority=TaskPriority.NORMAL,
                device_preference=ComputeDeviceType.NPU,
                input_data=np.random.randn(224, 224, 3).astype(np.float32)
            )
            infrastructure.submit_task(task)
        
        time.sleep(8)
        
        # Phase 2: Load testing
        print("Phase 2: Load testing (15 tasks)")
        for i in range(15):
            task = ComputeTask(
                task_id=f"load_test_{i}",
                task_type="dnn_inference",
                priority=TaskPriority.HIGH if i < 5 else TaskPriority.NORMAL,
                device_preference=ComputeDeviceType.NPU,
                input_data=np.random.randn(256, 256, 3).astype(np.float32)
            )
            infrastructure.submit_task(task)
        
        time.sleep(20)
        
        # Phase 3: Performance analysis
        print("Phase 3: Performance analysis")
        
        # Get performance report
        report = infrastructure.get_performance_report()
        
        if 'current_performance' in report:
            perf = report['current_performance']
            print(f"\n📊 Performance Analysis:")
            print(f"  Efficiency Score: {perf.get('efficiency_score', 0):.1f}/100")
            print(f"  Average Latency: {perf.get('average_task_latency_ms', 0):.1f}ms")
            print(f"  Throughput: {perf.get('throughput_tasks_per_sec', 0):.1f} tasks/s")
            print(f"  Success Rate: {perf.get('task_success_rate', 0):.1f}%")
            print(f"  CPU Fallback Rate: {perf.get('cpu_fallback_rate', 0):.1f}%")
            
            # Thermal performance
            print(f"\n🌡️ Thermal Performance:")
            print(f"  GPU Temperature: {perf.get('gpu_temperature', 0):.1f}°C")
            print(f"  NPU Temperature: {perf.get('npu_temperature', 0):.1f}°C")
            print(f"  CPU Temperature: {perf.get('cpu_temperature', 0):.1f}°C")
            
            # Device utilization
            print(f"\n⚙️ Device Utilization:")
            print(f"  GPU: {perf.get('gpu_utilization_percent', 0):.1f}%")
            npu_utils = perf.get('npu_core_utilization', [])
            for i, util in enumerate(npu_utils):
                print(f"  NPU Core {i}: {util:.1f}%")
        
        # Show recommendations
        if 'recommendations' in report:
            recommendations = report['recommendations']
            if recommendations:
                print(f"\n💡 Performance Recommendations:")
                for rec in recommendations[:3]:  # Show top 3
                    print(f"  {rec}")
        
        # Save performance log
        success = infrastructure.save_performance_report(
            "/tmp/optimization_performance.json", 
            duration_minutes=1
        )
        if success:
            print("✅ Performance optimization log saved")
        
    finally:
        shutdown()

def main():
    """Run all examples"""
    print("🚀 RK3588 GPU/NPU Pool Infrastructure Usage Examples")
    print("=" * 60)
    print("These examples demonstrate the complete infrastructure")
    print("following lubancat reference patterns for RK3588")
    
    # Check hardware compatibility
    try:
        rk3588_check = Path('/proc/device-tree/compatible')
        if rk3588_check.exists():
            compatible = rk3588_check.read_text().strip()
            if 'rk3588' in compatible.lower():
                print(f"\n✅ Running on RK3588 hardware: {compatible}")
            else:
                print(f"\n⚠️ Running on non-RK3588 hardware: {compatible}")
        else:
            print("\n⚠️ Cannot determine hardware platform - running in simulation mode")
    except Exception as e:
        print(f"\n⚠️ Hardware detection error: {e}")
    
    print("\n📋 Available Examples:")
    print("1. Basic Infrastructure Usage")
    print("2. Batch Processing")
    print("3. Mixed GPU/NPU Workload")
    print("4. DMA-BUF Zero-Copy Buffering")
    print("5. Performance Optimization")
    
    # Run all examples
    examples = [
        example_basic_usage,
        example_batch_processing,
        example_mixed_workload,
        example_dma_buffering,
        example_performance_optimization
    ]
    
    print("\n" + "=" * 60)
    
    for example in examples:
        try:
            example()
        except Exception as e:
            print(f"\n❌ Error in {example.__name__}: {e}")
            import traceback
            traceback.print_exc()
        
        # Brief pause between examples
        time.sleep(2)
    
    print("\n" + "=" * 60)
    print("✅ All examples completed!")
    print("💡 Check the generated performance logs in /tmp/")
    print("🔧 Use these patterns as templates for your applications")

if __name__ == "__main__":
    main()