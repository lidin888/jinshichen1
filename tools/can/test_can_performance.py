#!/usr/bin/env python3
"""
CAN Performance Monitoring System Test Suite
Comprehensive testing of all components with RK3588 optimizations
"""

import os
import sys
import time
import unittest
import threading
import numpy as np
from unittest.mock import Mock, patch, MagicMock
from typing import Dict, List, Optional

# Add selfdrive to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '../../..'))

from selfdrive.can.performance.can_performance_monitor import CanPerformanceMonitor, CanBusMetrics, CanMessageMetrics
from selfdrive.can.performance.rk3588_can_analyzer import RK3588CanAnalyzer, RK3588CanCoreMetrics, RK3588CanHardwareState
from selfdrive.can.performance.can_latency_monitor import CanLatencyMonitor, CanLatencySample, CanLatencyStatistics
from selfdrive.can.performance.can_performance_main import CanPerformanceSystem, CanPerformanceConfig


class TestCanPerformanceMonitor(unittest.TestCase):
    """Test CAN Performance Monitor component"""
    
    def setUp(self):
        self.monitor = CanPerformanceMonitor(bus_count=3, performance_window=0.1)
        
    def tearDown(self):
        if hasattr(self.monitor, 'running') and self.monitor.running:
            self.monitor.stop_monitoring()
            
    def test_initialization(self):
        """Test monitor initialization"""
        self.assertEqual(self.monitor.bus_count, 3)
        self.assertEqual(self.monitor.performance_window, 0.1)
        self.assertFalse(self.monitor.running)
        self.assertEqual(len(self.monitor.bus_metrics), 3)
        
    def test_bus_metrics_creation(self):
        """Test bus metrics creation"""
        for bus_id in range(3):
            metrics = self.monitor.bus_metrics[bus_id]
            self.assertEqual(metrics.bus_id, bus_id)
            self.assertEqual(metrics.total_messages, 0)
            self.assertEqual(metrics.total_bytes, 0)
            
    def test_message_metrics_update(self):
        """Test message metrics update"""
        # Simulate message processing
        address = 0x123
        bus_id = 0
        data_len = 8
        current_time = time.monotonic()
        
        # Create mock CAN message
        mock_msg = Mock()
        mock_msg.address = address
        mock_msg.src = bus_id
        mock_msg.dat = b'\x00' * data_len
        
        # Process message
        self.monitor._process_single_can_message(mock_msg, int(current_time * 1e9))
        
        # Check metrics updated
        self.assertIn(address, self.monitor.message_metrics)
        msg_metrics = self.monitor.message_metrics[address]
        self.assertEqual(msg_metrics.message_count, 1)
        self.assertEqual(msg_metrics.total_bytes, data_len)
        
    def test_performance_metrics_update(self):
        """Test performance metrics calculation"""
        # Add some test data
        for i in range(10):
            self.monitor.bus_metrics[0].total_messages += 1
            self.monitor.bus_metrics[0].total_bytes += 8
            
        # Update metrics
        self.monitor._update_performance_metrics()
        
        # Check calculated metrics
        bus_metrics = self.monitor.bus_metrics[0]
        self.assertGreater(bus_metrics.messages_per_second, 0)
        self.assertGreater(bus_metrics.bytes_per_second, 0)
        self.assertGreaterEqual(bus_metrics.bus_utilization, 0)
        self.assertLessEqual(bus_metrics.bus_utilization, 100)
        
    def test_latency_calculation(self):
        """Test latency calculation"""
        address = 0x123
        bus_id = 0
        
        # Simulate send timestamp
        send_time = time.monotonic()
        self.monitor.message_timings[(address, bus_id)] = send_time
        
        # Simulate receive (with small delay)
        time.sleep(0.001)  # 1ms delay
        receive_time = time.monotonic()
        
        # Create mock messages
        mock_send_msg = Mock()
        mock_send_msg.address = address
        mock_send_msg.src = bus_id
        mock_send_msg.dat = b'\x00' * 8
        
        mock_recv_msg = Mock()
        mock_recv_msg.address = address
        mock_recv_msg.src = bus_id
        mock_recv_msg.dat = b'\x00' * 8
        
        # Process messages
        self.monitor._process_sent_can_message(mock_send_msg, int(send_time * 1e9))
        self.monitor._process_single_can_message(mock_recv_msg, int(receive_time * 1e9))
        
        # Check latency was calculated
        self.assertIn(address, self.monitor.message_metrics)
        msg_metrics = self.monitor.message_metrics[address]
        self.assertGreater(msg_metrics.avg_latency, 0)
        self.assertLess(msg_metrics.avg_latency, 0.01)  # Should be less than 10ms
        
    def test_summary_statistics(self):
        """Test summary statistics generation"""
        # Add some test data
        self.monitor.message_metrics[0x123] = CanMessageMetrics(
            address=0x123,
            message_count=100,
            total_bytes=800
        )
        self.monitor.message_metrics[0x456] = CanMessageMetrics(
            address=0x456,
            message_count=50,
            total_bytes=400
        )
        
        # Get summary
        summary = self.monitor.get_summary_stats()
        
        self.assertEqual(summary['total_messages'], 150)
        self.assertEqual(summary['total_bytes'], 1200)
        self.assertEqual(summary['unique_messages'], 2)
        self.assertGreater(summary['monitoring_duration'], 0)


class TestRK3588CanAnalyzer(unittest.TestCase):
    """Test RK3588 CAN Analyzer component"""
    
    def setUp(self):
        self.analyzer = RK3588CanAnalyzer(can_controller_ids=[0, 1, 2])
        
    def tearDown(self):
        if hasattr(self.analyzer, 'running') and self.analyzer.running:
            self.analyzer.stop_analysis()
            
    def test_initialization(self):
        """Test analyzer initialization"""
        self.assertEqual(self.analyzer.can_controller_ids, [0, 1, 2])
        self.assertFalse(self.analyzer.running)
        self.assertEqual(len(self.analyzer.hardware_state), 3)
        self.assertEqual(len(self.analyzer.core_metrics), 3)
        
    def test_hardware_state_creation(self):
        """Test hardware state creation"""
        for core_id in [0, 1, 2]:
            hw_state = self.analyzer.hardware_state[core_id]
            self.assertEqual(hw_state.can_speed, 0)
            self.assertFalse(hw_state.canfd_enabled)
            self.assertEqual(hw_state.bus_off_count, 0)
            
    def test_interrupt_handling(self):
        """Test interrupt handling"""
        core_id = 0
        interrupt_type = 'rx'
        
        # Handle interrupt
        self.analyzer._handle_can_interrupt(core_id, interrupt_type)
        
        # Check interrupt was recorded
        self.assertGreater(len(self.analyzer.interrupt_timestamps[core_id]), 0)
        
        core_metrics = self.analyzer.core_metrics[core_id]
        self.assertGreater(core_metrics.last_interrupt_time, 0)
        
    def test_interrupt_rate_calculation(self):
        """Test interrupt rate calculation"""
        core_id = 0
        
        # Add some interrupt timestamps
        current_time = time.monotonic()
        for i in range(10):
            self.analyzer.interrupt_timestamps[core_id].append(current_time + i * 0.1)
            
        # Calculate rate
        self.analyzer._calculate_interrupt_rates()
        
        # Check rate was calculated
        core_metrics = self.analyzer.core_metrics[core_id]
        self.assertGreater(core_metrics.interrupt_rate, 0)
        
    def test_hardware_metrics_update(self):
        """Test hardware metrics update"""
        core_id = 0
        
        # Set error register
        self.analyzer.hardware_state[core_id].can_error_reg = 0x07  # Multiple errors
        
        # Update metrics
        self.analyzer._update_hardware_metrics()
        
        # Check error counts were updated
        core_metrics = self.analyzer.core_metrics[core_id]
        self.assertGreater(core_metrics.bit_error_count, 0)
        self.assertGreater(core_metrics.stuff_error_count, 0)
        self.assertGreater(core_metrics.crc_error_count, 0)
        
    def test_hardware_summary(self):
        """Test hardware summary generation"""
        # Add some test data
        self.analyzer.core_metrics[0].reset_count = 5
        self.analyzer.core_metrics[0].error_count = 10
        self.analyzer.core_metrics[0].interrupt_rate = 100.0
        
        # Get summary
        summary = self.analyzer.get_hardware_summary()
        
        self.assertEqual(summary['cores'], 3)
        self.assertEqual(summary['total_errors'], 10)
        self.assertEqual(summary['total_resets'], 5)
        self.assertEqual(summary['average_interrupt_rate'], 100.0 / 3)  # Average across 3 cores


class TestCanLatencyMonitor(unittest.TestCase):
    """Test CAN Latency Monitor component"""
    
    def setUp(self):
        self.monitor = CanLatencyMonitor(
            target_precision_ns=100,
            max_samples_per_message=100,
            alert_threshold_ms=0.5
        )
        
    def tearDown(self):
        if hasattr(self.monitor, 'running') and self.monitor.running:
            self.monitor.stop_monitoring()
            
    def test_initialization(self):
        """Test latency monitor initialization"""
        self.assertEqual(self.monitor.target_precision_ns, 100)
        self.assertEqual(self.monitor.max_samples_per_message, 100)
        self.assertEqual(self.monitor.alert_threshold_ms, 0.5)
        self.assertFalse(self.monitor.running)
        
    def test_latency_sample_creation(self):
        """Test latency sample creation"""
        sample = CanLatencySample(
            send_time=1000.0,
            receive_time=1000.001,
            latency_ns=1_000_000,  # 1ms
            message_address=0x123,
            bus_id=0,
            message_length=8
        )
        
        self.assertEqual(sample.latency_ns, 1_000_000)
        self.assertEqual(sample.latency_ms, 1.0)
        self.assertEqual(sample.message_address, 0x123)
        
    def test_latency_statistics_update(self):
        """Test latency statistics update"""
        stats = CanLatencyStatistics(message_address=0x123, bus_id=0)
        
        # Add samples
        latencies = [1000, 1100, 1200, 1300, 1400, 1500, 1600, 1700, 1800, 1900]
        for latency in latencies:
            stats.update_statistics(latency)
            
        # Check statistics
        self.assertEqual(stats.sample_count, len(latencies))
        self.assertEqual(stats.min_latency_ns, min(latencies))
        self.assertEqual(stats.max_latency_ns, max(latencies))
        self.assertAlmostEqual(stats.avg_latency_ns, sum(latencies) / len(latencies), places=0)
        self.assertGreater(stats.std_latency_ns, 0)
        
        # Check percentiles
        self.assertGreater(stats.p50_latency_ns, 0)
        self.assertGreater(stats.p90_latency_ns, stats.p50_latency_ns)
        self.assertGreater(stats.p95_latency_ns, stats.p90_latency_ns)
        self.assertGreater(stats.p99_latency_ns, stats.p95_latency_ns)
        
    def test_latency_calculation_precision(self):
        """Test latency calculation precision"""
        address = 0x123
        bus_id = 0
        
        # Simulate high-precision timing
        send_time_ns = 1_000_000_000  # 1 second
        receive_time_ns = send_time_ns + 500_000  # +0.5ms
        
        # Create sample
        sample = CanLatencySample(
            send_time=send_time_ns / 1e9,
            receive_time=receive_time_ns / 1e9,
            latency_ns=receive_time_ns - send_time_ns,
            message_address=address,
            bus_id=bus_id,
            message_length=8
        )
        
        self.assertEqual(sample.latency_ns, 500_000)  # 0.5ms
        self.assertAlmostEqual(sample.latency_ms, 0.5, places=3)
        
    def test_alert_threshold_checking(self):
        """Test latency alert threshold checking"""
        address = 0x123
        bus_id = 0
        
        # Set alert threshold
        self.monitor.set_alert_threshold(address, bus_id, 0.5)  # 0.5ms
        
        # Add callback
        alert_triggered = False
        def alert_callback(msg_addr, bus_id, latency_ms):
            nonlocal alert_triggered
            alert_triggered = True
            
        self.monitor.add_alert_callback(alert_callback)
        
        # Add latency samples above threshold
        msg_key = (address, bus_id)
        if msg_key not in self.monitor.latency_statistics:
            self.monitor.latency_statistics[msg_key] = CanLatencyStatistics(
                message_address=address,
                bus_id=bus_id
            )
            
        # Add samples above threshold
        for _ in range(5):
            self.monitor.latency_statistics[msg_key].update_statistics(1_000_000)  # 1ms
            
        # Check alerts
        self.monitor._check_latency_alerts()
        
        # Alert should be triggered
        self.assertTrue(alert_triggered)
        
    def test_summary_statistics(self):
        """Test latency summary statistics"""
        # Add test data
        stats1 = CanLatencyStatistics(message_address=0x123, bus_id=0)
        stats1.update_statistics(1_000_000)  # 1ms
        stats1.update_statistics(2_000_000)  # 2ms
        
        stats2 = CanLatencyStatistics(message_address=0x456, bus_id=1)
        stats2.update_statistics(3_000_000)  # 3ms
        
        self.monitor.latency_statistics[(0x123, 0)] = stats1
        self.monitor.latency_statistics[(0x456, 1)] = stats2
        self.monitor.total_samples = 3
        
        # Get summary
        summary = self.monitor.get_summary_statistics()
        
        self.assertEqual(summary['total_samples'], 3)
        self.assertEqual(summary['messages_monitored'], 2)
        self.assertAlmostEqual(summary['average_latency_ms'], 2.0, places=1)
        self.assertAlmostEqual(summary['min_latency_ms'], 1.0, places=1)
        self.assertAlmostEqual(summary['max_latency_ms'], 3.0, places=1)


class TestCanPerformanceSystem(unittest.TestCase):
    """Test CAN Performance System integration"""
    
    def setUp(self):
        self.config = CanPerformanceConfig(
            bus_count=3,
            enable_ui=False,  # Disable UI for testing
            update_rate_hz=10,
            target_precision_ns=100,
            alert_threshold_ms=0.5
        )
        self.system = CanPerformanceSystem(self.config)
        
    def tearDown(self):
        if self.system.running:
            self.system.stop_system()
            
    def test_system_initialization(self):
        """Test system initialization"""
        self.assertFalse(self.system.running)
        self.assertEqual(len(self.system.components), 3)  # monitor, analyzer, latency_monitor
        self.assertIn('performance_monitor', self.system.components)
        self.assertIn('rk3588_analyzer', self.system.components)
        self.assertIn('latency_monitor', self.system.components)
        
    def test_component_creation(self):
        """Test that all components are created correctly"""
        self.assertIsInstance(self.system.components['performance_monitor'], CanPerformanceMonitor)
        self.assertIsInstance(self.system.components['rk3588_analyzer'], RK3588CanAnalyzer)
        self.assertIsInstance(self.system.components['latency_monitor'], CanLatencyMonitor)
        
    def test_system_start_stop(self):
        """Test system start and stop"""
        # Start system
        self.system.start_system()
        self.assertTrue(self.system.running)
        
        # Check components are started
        for component in self.system.components.values():
            if hasattr(component, 'running'):
                self.assertTrue(component.running)
                
        # Stop system
        self.system.stop_system()
        self.assertFalse(self.system.running)
        
        # Check components are stopped
        for component in self.system.components.values():
            if hasattr(component, 'running'):
                self.assertFalse(component.running)
                
    def test_system_status(self):
        """Test system status reporting"""
        # Start system
        self.system.start_system()
        
        # Get status
        status = self.system.get_system_status()
        
        self.assertTrue(status['running'])
        self.assertGreater(status['uptime_seconds'], 0)
        self.assertEqual(len(status['components']), 3)
        
        # Check component status
        for name, component_status in status['components'].items():
            self.assertIn('active', component_status)
            self.assertIn('type', component_status)
            
    def test_configuration_validation(self):
        """Test configuration validation"""
        # Test default configuration
        config = CanPerformanceConfig()
        self.assertEqual(config.bus_count, 3)
        self.assertEqual(len(config.can_speeds), 3)
        self.assertEqual(len(config.can_controller_ids), 3)
        self.assertTrue(config.enable_ui)
        
        # Test custom configuration
        custom_config = CanPerformanceConfig(
            bus_count=2,
            enable_ui=False,
            target_precision_ns=50
        )
        self.assertEqual(custom_config.bus_count, 2)
        self.assertFalse(custom_config.enable_ui)
        self.assertEqual(custom_config.target_precision_ns, 50)


class TestIntegration(unittest.TestCase):
    """Integration tests for the complete system"""
    
    def setUp(self):
        self.config = CanPerformanceConfig(
            bus_count=3,
            enable_ui=False,
            update_rate_hz=10,
            target_precision_ns=100,
            alert_threshold_ms=0.5
        )
        
    def test_end_to_end_latency_monitoring(self):
        """Test end-to-end latency monitoring workflow"""
        # Create system
        system = CanPerformanceSystem(self.config)
        
        try:
            # Start system
            system.start_system()
            
            # Simulate some CAN activity
            monitor = system.components['performance_monitor']
            latency_monitor = system.components['latency_monitor']
            
            # Simulate message exchange
            address = 0x123
            bus_id = 0
            
            # Send message
            send_time = time.monotonic()
            monitor.message_timings[(address, bus_id)] = send_time
            latency_monitor.message_timings[(address, bus_id, b'\x00' * 8)] = send_time
            
            # Small delay
            time.sleep(0.001)
            
            # Receive message
            receive_time = time.monotonic()
            
            # Create mock messages
            mock_msg = Mock()
            mock_msg.address = address
            mock_msg.src = bus_id
            mock_msg.dat = b'\x00' * 8
            
            # Process messages
            monitor._process_single_can_message(mock_msg, int(receive_time * 1e9))
            latency_monitor._measure_message_latency(mock_msg, int(receive_time * 1e9), int(receive_time * 1e9))
            
            # Check latency was measured
            self.assertIn(address, monitor.message_metrics)
            self.assertGreater(monitor.message_metrics[address].avg_latency, 0)
            
            # Check latency statistics
            msg_key = (address, bus_id)
            if msg_key in latency_monitor.latency_statistics:
                stats = latency_monitor.latency_statistics[msg_key]
                self.assertGreater(stats.sample_count, 0)
                self.assertGreater(stats.avg_latency_ns, 0)
                
        finally:
            system.stop_system()
            
    def test_rk3588_hardware_integration(self):
        """Test RK3588 hardware integration"""
        system = CanPerformanceSystem(self.config)
        
        try:
            system.start_system()
            analyzer = system.components['rk3588_analyzer']
            
            # Simulate hardware activity
            core_id = 0
            analyzer._handle_can_interrupt(core_id, 'rx')
            analyzer._calculate_interrupt_rates()
            
            # Check hardware metrics
            self.assertGreater(len(analyzer.interrupt_timestamps[core_id]), 0)
            
            core_metrics = analyzer.core_metrics[core_id]
            self.assertGreaterEqual(core_metrics.interrupt_rate, 0)
            
        finally:
            system.stop_system()
            
    def test_performance_under_load(self):
        """Test system performance under load"""
        system = CanPerformanceSystem(self.config)
        
        try:
            system.start_system()
            monitor = system.components['performance_monitor']
            
            # Simulate high message rate
            start_time = time.monotonic()
            message_count = 1000
            
            for i in range(message_count):
                # Create mock message
                mock_msg = Mock()
                mock_msg.address = 0x100 + (i % 256)
                mock_msg.src = i % 3
                mock_msg.dat = b'\x00' * 8
                
                # Process message
                monitor._process_single_can_message(mock_msg, int(time.monotonic() * 1e9))
                
            processing_time = time.monotonic() - start_time
            
            # Check processing rate
            processing_rate = message_count / processing_time
            self.assertGreater(processing_rate, 1000)  # Should handle >1000 msg/s
            
            # Check unique messages tracked
            self.assertGreater(len(monitor.message_metrics), 0)
            
        finally:
            system.stop_system()


def run_performance_benchmark():
    """Run performance benchmark"""
    print("\n" + "="*60)
    print("CAN Performance System Benchmark")
    print("="*60)
    
    config = CanPerformanceConfig(enable_ui=False)
    system = CanPerformanceSystem(config)
    
    try:
        system.start_system()
        monitor = system.components['performance_monitor']
        
        # Benchmark message processing
        message_counts = [100, 1000, 10000]
        
        for count in message_counts:
            print(f"\nBenchmarking {count} messages...")
            
            # Clear existing data
            monitor.message_metrics.clear()
            monitor.bus_metrics.clear()
            for bus_id in range(3):
                monitor.bus_metrics[bus_id] = CanBusMetrics(bus_id=bus_id)
                
            start_time = time.monotonic()
            
            # Process messages
            for i in range(count):
                mock_msg = Mock()
                mock_msg.address = 0x100 + (i % 256)
                mock_msg.src = i % 3
                mock_msg.dat = b'\x00' * 8
                
                monitor._process_single_can_message(mock_msg, int(time.monotonic() * 1e9))
                
            processing_time = time.monotonic() - start_time
            processing_rate = count / processing_time
            
            print(f"Processing Time: {processing_time:.3f}s")
            print(f"Processing Rate: {processing_rate:.1f} msg/s")
            print(f"Unique Messages: {len(monitor.message_metrics)}")
            
        # Benchmark latency measurement
        print(f"\nBenchmarking latency measurement...")
        latency_monitor = system.components['latency_monitor']
        
        # Clear existing data
        latency_monitor.latency_statistics.clear()
        latency_monitor.latency_samples.clear()
        
        address = 0x123
        bus_id = 0
        sample_count = 1000
        
        start_time = time.monotonic()
        
        for i in range(sample_count):
            latency_ns = 500_000 + (i % 100) * 1000  # 0.5ms to 0.6ms
            latency_monitor.latency_statistics[(address, bus_id)] = CanLatencyStatistics(
                message_address=address,
                bus_id=bus_id
            )
            latency_monitor.latency_statistics[(address, bus_id)].update_statistics(latency_ns)
            
        processing_time = time.monotonic() - start_time
        processing_rate = sample_count / processing_time
        
        print(f"Latency Processing Time: {processing_time:.3f}s")
        print(f"Latency Processing Rate: {processing_rate:.1f} samples/s")
        
        # Memory usage estimation
        import psutil
        import os
        process = psutil.Process(os.getpid())
        memory_mb = process.memory_info().rss / 1024 / 1024
        print(f"Memory Usage: {memory_mb:.1f} MB")
        
    finally:
        system.stop_system()


if __name__ == "__main__":
    # Run unit tests
    print("Running unit tests...")
    unittest.main(argv=[''], exit=False, verbosity=2)
    
    # Run performance benchmark
    run_performance_benchmark()
    
    print("\nAll tests completed!")