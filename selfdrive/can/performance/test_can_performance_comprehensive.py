#!/usr/bin/env python3
"""
Comprehensive CAN Performance Monitoring System Test Suite
Complete testing of all components with RK3588 hardware integration
Production-ready test coverage with performance validation
"""

import os
import sys
import time
import unittest
import threading
import numpy as np
import psutil
import json
from unittest.mock import Mock, patch, MagicMock
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass
import tempfile
import logging

# Add selfdrive to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '../../..'))

# Import all components
from selfdrive.can.performance.can_performance_monitor import (
    CanPerformanceMonitor, CanBusMetrics, CanMessageMetrics
)
from selfdrive.can.performance.rk3588_can_analyzer import (
    RK3588CanAnalyzer, RK3588CanCoreMetrics, RK3588CanHardwareState
)
from selfdrive.can.performance.can_latency_monitor import (
    CanLatencyMonitor, CanLatencySample, CanLatencyStatistics, CanLatencyAlert
)
from selfdrive.can.performance.can_performance_main import (
    CanPerformanceSystem, CanPerformanceConfig
)
from selfdrive.can.performance.ui.can_performance_dashboard import (
    CanPerformanceDashboard, CanBusVisualizationData, CanMessageVisualizationData
)

# Import cereal messaging for integration tests
import cereal.messaging as messaging


@dataclass
class TestMetrics:
    """Test metrics for performance validation"""
    execution_time: float
    memory_usage_mb: float
    cpu_usage_percent: float
    message_processing_rate: float
    latency_precision_ns: float
    test_passed: bool
    error_count: int


class TestCanPerformanceMonitorComprehensive(unittest.TestCase):
    """Comprehensive tests for CAN Performance Monitor"""
    
    def setUp(self):
        self.monitor = CanPerformanceMonitor(bus_count=3, performance_window=0.1)
        self.test_start_time = time.monotonic()
        self.process = psutil.Process()
        self.initial_memory = self.process.memory_info().rss / 1024 / 1024
        
    def tearDown(self):
        if hasattr(self.monitor, 'running') and self.monitor.running:
            self.monitor.stop_monitoring()
            
        # Memory leak check
        final_memory = self.process.memory_info().rss / 1024 / 1024
        memory_growth = final_memory - self.initial_memory
        if memory_growth > 10:  # More than 10MB growth is concerning
            print(f"WARNING: Memory growth of {memory_growth:.1f}MB detected")
            
    def test_initialization_comprehensive(self):
        """Comprehensive initialization test"""
        # Test basic properties
        self.assertEqual(self.monitor.bus_count, 3)
        self.assertEqual(self.monitor.performance_window, 0.1)
        self.assertFalse(self.monitor.running)
        self.assertEqual(len(self.monitor.bus_metrics), 3)
        
        # Test message metrics initialization
        self.assertEqual(len(self.monitor.message_metrics), 0)
        self.assertIsInstance(self.monitor.message_timings, dict)
        
        # Test timing properties
        self.assertGreater(self.monitor.start_time, 0)
        self.assertEqual(self.monitor.latency_resolution_ns, 100)
        
        # Test messaging sockets
        self.assertIsNone(self.monitor.logcan_sock)
        self.assertIsNone(self.monitor.sendcan_sock)
        self.assertIsNone(self.monitor.perf_sock)
        
    def test_high_frequency_message_processing(self):
        """Test high-frequency message processing performance"""
        message_count = 10000
        start_time = time.monotonic()
        
        # Simulate high-frequency message stream
        for i in range(message_count):
            mock_msg = Mock()
            mock_msg.address = 0x100 + (i % 256)
            mock_msg.src = i % 3
            mock_msg.dat = bytes([i % 256] * 8)
            
            self.monitor._process_single_can_message(mock_msg, int(time.monotonic() * 1e9))
            
        processing_time = time.monotonic() - start_time
        processing_rate = message_count / processing_time
        
        # Performance requirements
        self.assertGreater(processing_rate, 5000)  # Must handle >5000 msg/s
        self.assertLess(processing_time, 2.0)  # Must complete in <2 seconds
        
        # Verify metrics
        self.assertGreater(len(self.monitor.message_metrics), 0)
        total_messages = sum(m.message_count for m in self.monitor.message_metrics.values())
        self.assertEqual(total_messages, message_count)
        
    def test_latency_measurement_precision(self):
        """Test latency measurement precision requirements"""
        address = 0x123
        bus_id = 0
        expected_latency_ms = 0.5  # 0.5ms
        
        # Simulate precise latency
        send_time = time.monotonic()
        self.monitor.message_timings[(address, bus_id)] = send_time
        
        # Wait for expected latency
        time.sleep(expected_latency_ms / 1000)
        
        # Process receive message
        mock_msg = Mock()
        mock_msg.address = address
        mock_msg.src = bus_id
        mock_msg.dat = b'\x00' * 8
        
        receive_time = time.monotonic()
        self.monitor._process_single_can_message(mock_msg, int(receive_time * 1e9))
        
        # Verify latency measurement
        self.assertIn(address, self.monitor.message_metrics)
        msg_metrics = self.monitor.message_metrics[address]
        
        # Check precision (within 10% of expected)
        measured_latency_ms = msg_metrics.avg_latency * 1000
        tolerance = expected_latency_ms * 0.1
        
        self.assertAlmostEqual(measured_latency_ms, expected_latency_ms, 
                              delta=tolerance, msg="Latency measurement precision failed")
        
    def test_bus_utilization_calculation(self):
        """Test bus utilization calculation accuracy"""
        bus_id = 0
        test_duration = 1.0  # 1 second
        message_rate = 1000  # 1000 messages/second
        
        # Calculate expected utilization (assuming 1Mbps CAN)
        bits_per_message = 8 + 130  # 8 data bytes + ~130 bits overhead
        expected_bits_per_second = message_rate * bits_per_message
        expected_utilization = min(100.0, (expected_bits_per_second / 1_000_000) * 100)
        
        # Simulate message stream
        start_time = time.monotonic()
        messages_sent = 0
        
        while time.monotonic() - start_time < test_duration:
            for _ in range(int(message_rate * 0.01)):  # Send 1/100th of rate
                mock_msg = Mock()
                mock_msg.address = 0x123
                mock_msg.src = bus_id
                mock_msg.dat = b'\x00' * 8
                
                self.monitor._process_single_can_message(mock_msg, int(time.monotonic() * 1e9))
                messages_sent += 1
                
            time.sleep(0.01)  # 10ms intervals
            
        # Update metrics
        self.monitor._update_performance_metrics()
        
        # Verify utilization calculation
        bus_metrics = self.monitor.bus_metrics[bus_id]
        actual_utilization = bus_metrics.bus_utilization
        
        # Allow 20% tolerance for timing variations
        tolerance = expected_utilization * 0.2
        self.assertAlmostEqual(actual_utilization, expected_utilization, 
                              delta=tolerance, msg="Bus utilization calculation failed")
        
    def test_error_handling_robustness(self):
        """Test error handling and recovery"""
        # Test with invalid message data
        invalid_messages = [
            None,  # None message
            Mock(address=-1, src=0, dat=b'\x00'),  # Invalid address
            Mock(address=0x123, src=10, dat=b'\x00'),  # Invalid bus
            Mock(address=0x123, src=0, dat=None),  # Invalid data
        ]
        
        for invalid_msg in invalid_messages:
            try:
                self.monitor._process_single_can_message(invalid_msg, int(time.monotonic() * 1e9))
                # Should not crash, but may not process
            except Exception as e:
                self.fail(f"Error handling failed for invalid message: {e}")
                
        # Test with concurrent access
        def concurrent_processing():
            for i in range(100):
                mock_msg = Mock()
                mock_msg.address = 0x100 + i
                mock_msg.src = i % 3
                mock_msg.dat = b'\x00' * 8
                
                try:
                    self.monitor._process_single_can_message(mock_msg, int(time.monotonic() * 1e9))
                except:
                    pass  # Expected in concurrent scenario
                    
        threads = []
        for _ in range(5):
            thread = threading.Thread(target=concurrent_processing)
            thread.start()
            threads.append(thread)
            
        # Wait for completion
        for thread in threads:
            thread.join(timeout=5.0)
            
        # Verify system stability
        self.assertFalse(self.monitor.running)  # Should not be running
        
    def test_performance_under_memory_pressure(self):
        """Test performance under memory pressure"""
        # Create memory pressure scenario
        memory_hog = []
        
        try:
            # Allocate significant memory
            for _ in range(100):
                memory_hog.append(b'x' * (1024 * 1024))  # 1MB chunks
                
            # Test message processing under memory pressure
            start_time = time.monotonic()
            message_count = 1000
            
            for i in range(message_count):
                mock_msg = Mock()
                mock_msg.address = 0x100 + (i % 256)
                mock_msg.src = i % 3
                mock_msg.dat = b'\x00' * 8
                
                self.monitor._process_single_can_message(mock_msg, int(time.monotonic() * 1e9))
                
            processing_time = time.monotonic() - start_time
            processing_rate = message_count / processing_time
            
            # Should still maintain reasonable performance
            self.assertGreater(processing_rate, 1000)  # At least 1000 msg/s
            
        finally:
            # Clean up memory
            memory_hog.clear()
            
    def test_long_running_stability(self):
        """Test long-running stability (simulated)"""
        # Simulate extended operation
        duration = 5.0  # 5 seconds simulated
        message_rate = 100  # 100 msg/s
        
        start_time = time.monotonic()
        message_count = 0
        
        while time.monotonic() - start_time < duration:
            # Send messages at specified rate
            for _ in range(int(message_rate * 0.1)):  # 10% of rate per 100ms
                mock_msg = Mock()
                mock_msg.address = 0x100 + (message_count % 256)
                mock_msg.src = message_count % 3
                mock_msg.dat = b'\x00' * 8
                
                self.monitor._process_single_can_message(mock_msg, int(time.monotonic() * 1e9))
                message_count += 1
                
            time.sleep(0.1)  # 100ms intervals
            
            # Periodic metrics update
            if int(time.monotonic() - start_time) % 1 == 0:
                self.monitor._update_performance_metrics()
                
        # Verify stability
        self.assertGreater(message_count, message_rate * duration * 0.8)  # 80% of target
        
        # Check for memory leaks (should not grow excessively)
        final_memory = self.process.memory_info().rss / 1024 / 1024
        memory_growth = final_memory - self.initial_memory
        self.assertLess(memory_growth, 50)  # Less than 50MB growth


class TestRK3588CanAnalyzerComprehensive(unittest.TestCase):
    """Comprehensive tests for RK3588 CAN Analyzer"""
    
    def setUp(self):
        self.analyzer = RK3588CanAnalyzer(can_controller_ids=[0, 1, 2])
        self.test_start_time = time.monotonic()
        
    def tearDown(self):
        if hasattr(self.analyzer, 'running') and self.analyzer.running:
            self.analyzer.stop_analysis()
            
    def test_hardware_simulation_accuracy(self):
        """Test hardware simulation accuracy"""
        self.analyzer.start_analysis()
        
        # Let simulation run for a bit
        time.sleep(2.0)
        
        # Check that simulation generated realistic data
        for core_id in [0, 1, 2]:
            core_metrics = self.analyzer.core_metrics[core_id]
            hw_state = self.analyzer.hardware_state[core_id]
            
            # Verify reasonable interrupt rates
            self.assertGreaterEqual(core_metrics.interrupt_rate, 0)
            self.assertLess(core_metrics.interrupt_rate, 10000)  # Max 10kHz
            
            # Verify error counters are reasonable
            total_errors = (core_metrics.bit_error_count + 
                          core_metrics.stuff_error_count + 
                          core_metrics.crc_error_count + 
                          core_metrics.form_error_count + 
                          core_metrics.ack_error_count)
            
            # In simulation, errors should be rare
            self.assertLessEqual(total_errors, 100)
            
    def test_interrupt_timing_precision(self):
        """Test interrupt timing measurement precision"""
        core_id = 0
        
        # Generate controlled interrupt sequence
        interrupt_times = []
        for i in range(10):
            current_time = time.monotonic()
            interrupt_times.append(current_time)
            self.analyzer._handle_can_interrupt(core_id, 'rx')
            time.sleep(0.1)  # 100ms intervals
            
        # Verify timing accuracy
        stored_timestamps = list(self.analyzer.interrupt_timestamps[core_id])
        
        self.assertGreaterEqual(len(stored_timestamps), len(interrupt_times))
        
        # Check that timestamps are properly ordered
        for i in range(1, len(stored_timestamps)):
            self.assertGreaterEqual(stored_timestamps[i], stored_timestamps[i-1])
            
    def test_hardware_error_detection(self):
        """Test hardware error detection capabilities"""
        core_id = 0
        
        # Simulate various hardware errors
        test_errors = [
            (0x01, 'bit_error_count'),      # Bit error
            (0x02, 'stuff_error_count'),    # Stuff error
            (0x04, 'crc_error_count'),      # CRC error
            (0x08, 'form_error_count'),     # Form error
            (0x10, 'ack_error_count'),      # ACK error
        ]
        
        for error_mask, error_attr in test_errors:
            # Set error in hardware state
            self.analyzer.hardware_state[core_id].can_error_reg = error_mask
            
            # Update metrics
            self.analyzer._update_hardware_metrics()
            
            # Verify error was detected
            core_metrics = self.analyzer.core_metrics[core_id]
            error_count = getattr(core_metrics, error_attr)
            self.assertGreater(error_count, 0, f"Error {error_attr} not detected")
            
            # Reset for next test
            setattr(core_metrics, error_attr, 0)
            
    def test_bus_state_monitoring(self):
        """Test CAN bus state monitoring"""
        core_id = 0
        hw_state = self.analyzer.hardware_state[core_id]
        
        # Test different bus states
        state_tests = [
            (0x80, 'bus_off_count'),          # Bus off
            (0x40, 'error_passive_count'),    # Error passive
            (0x20, 'warning_level_count'),    # Warning level
        ]
        
        for state_mask, counter_attr in state_tests:
            initial_count = getattr(hw_state, counter_attr)
            
            # Set bus state
            hw_state.can_status_reg = state_mask
            
            # Update metrics
            self.analyzer._update_hardware_metrics()
            
            # Verify state was detected
            new_count = getattr(hw_state, counter_attr)
            self.assertGreater(new_count, initial_count, 
                              f"Bus state {counter_attr} not detected")
            
    def test_performance_under_interrupt_load(self):
        """Test performance under high interrupt load"""
        core_id = 0
        interrupt_count = 1000
        
        start_time = time.monotonic()
        
        # Generate high interrupt load
        for i in range(interrupt_count):
            self.analyzer._handle_can_interrupt(core_id, 'rx')
            
            # Occasional TX interrupt
            if i % 10 == 0:
                self.analyzer._handle_can_interrupt(core_id, 'tx')
                
        processing_time = time.monotonic() - start_time
        interrupt_rate = interrupt_count / processing_time
        
        # Performance requirements
        self.assertGreater(interrupt_rate, 5000)  # Must handle >5k interrupts/s
        self.assertLess(processing_time, 1.0)  # Must complete in <1 second
        
        # Verify data integrity
        timestamps = self.analyzer.interrupt_timestamps[core_id]
        self.assertGreaterEqual(len(timestamps), interrupt_count)
        
    def test_hardware_summary_completeness(self):
        """Test hardware summary completeness"""
        # Add diverse test data
        for core_id in [0, 1, 2]:
            core_metrics = self.analyzer.core_metrics[core_id]
            hw_state = self.analyzer.hardware_state[core_id]
            
            # Set various metrics
            core_metrics.reset_count = core_id + 1
            core_metrics.interrupt_rate = 100.0 * (core_id + 1)
            core_metrics.error_count = 5 * (core_id + 1)
            core_metrics.rx_fifo_overflows = 2 * (core_id + 1)
            core_metrics.tx_fifo_underflows = 1 * (core_id + 1)
            
            hw_state.can_speed = 500 * (core_id + 1)
            hw_state.canfd_enabled = core_id % 2 == 0
            hw_state.bus_off_count = 3 * (core_id + 1)
            
        # Generate summary
        summary = self.analyzer.get_hardware_summary()
        
        # Verify completeness
        required_fields = [
            'cores', 'total_interrupts', 'total_errors', 'total_resets',
            'average_interrupt_rate', 'cores_detail'
        ]
        
        for field in required_fields:
            self.assertIn(field, summary, f"Missing field: {field}")
            
        # Verify per-core detail
        self.assertEqual(len(summary['cores_detail']), 3)
        
        for core_id, detail in summary['cores_detail'].items():
            required_detail_fields = [
                'interrupt_rate', 'reset_count', 'error_count',
                'rx_fifo_overflows', 'tx_fifo_underflows', 'can_speed',
                'canfd_enabled', 'bus_off_count', 'error_passive_count',
                'warning_level_count'
            ]
            
            for field in required_detail_fields:
                self.assertIn(field, detail, f"Missing detail field: {field}")


class TestCanLatencyMonitorComprehensive(unittest.TestCase):
    """Comprehensive tests for CAN Latency Monitor"""
    
    def setUp(self):
        self.monitor = CanLatencyMonitor(
            target_precision_ns=100,
            max_samples_per_message=1000,
            alert_threshold_ms=0.5
        )
        self.process = psutil.Process()
        self.initial_memory = self.process.memory_info().rss / 1024 / 1024
        
    def tearDown(self):
        if hasattr(self.monitor, 'running') and self.monitor.running:
            self.monitor.stop_monitoring()
            
    def test_latency_precision_under_load(self):
        """Test latency precision under high message load"""
        address = 0x123
        bus_id = 0
        expected_latency_ns = 500_000  # 0.5ms
        
        # Generate high message load with precise latency
        sample_count = 100
        
        for i in range(sample_count):
            # Precise timing
            send_time = time.monotonic()
            self.monitor.message_timings[(address, bus_id, bytes([i]))] = send_time
            
            # Wait for exact latency
            time.sleep(expected_latency_ns / 1_000_000_000)
            
            # Process receive
            mock_msg = Mock()
            mock_msg.address = address
            mock_msg.src = bus_id
            mock_msg.dat = bytes([i])
            
            receive_time = time.monotonic()
            self.monitor._measure_message_latency(
                mock_msg, 
                int(receive_time * 1_000_000_000),
                int(receive_time * 1_000_000_000)
            )
            
        # Verify precision
        stats = self.monitor.latency_statistics[(address, bus_id)]
        
        # Check average latency accuracy
        tolerance_ns = expected_latency_ns * 0.1  # 10% tolerance
        self.assertAlmostEqual(stats.avg_latency_ns, expected_latency_ns, 
                              delta=tolerance_ns)
        
        # Check standard deviation (should be low for precise timing)
        self.assertLess(stats.std_latency_ns, expected_latency_ns * 0.2)
        
    def test_alert_threshold_accuracy(self):
        """Test alert threshold detection accuracy"""
        address = 0x123
        bus_id = 0
        threshold_ms = 0.5
        
        # Set alert threshold
        self.monitor.set_alert_threshold(address, bus_id, threshold_ms)
        
        # Track alert triggers
        alert_triggered = []
        
        def alert_callback(msg_addr, bus_id, latency_ms):
            alert_triggered.append((msg_addr, bus_id, latency_ms))
            
        self.monitor.add_alert_callback(alert_callback)
        
        # Test messages below threshold (should not trigger)
        for i in range(5):
            latency_ns = int((threshold_ms * 0.8) * 1_000_000)  # 80% of threshold
            
            if (address, bus_id) not in self.monitor.latency_statistics:
                self.monitor.latency_statistics[(address, bus_id)] = CanLatencyStatistics(
                    message_address=address, bus_id=bus_id
                )
                
            self.monitor.latency_statistics[(address, bus_id)].update_statistics(latency_ns)
            
        # Clear alerts
        alert_triggered.clear()
        self.monitor._check_latency_alerts()
        
        # Should not trigger for below-threshold messages
        self.assertEqual(len(alert_triggered), 0)
        
        # Test messages above threshold (should trigger)
        for i in range(5):
            latency_ns = int((threshold_ms * 1.5) * 1_000_000)  # 150% of threshold
            self.monitor.latency_statistics[(address, bus_id)].update_statistics(latency_ns)
            
        self.monitor._check_latency_alerts()
        
        # Should trigger for above-threshold messages
        self.assertGreater(len(alert_triggered), 0)
        
        # Verify alert details
        for alert in alert_triggered:
            self.assertEqual(alert[0], address)
            self.assertEqual(alert[1], bus_id)
            self.assertGreater(alert[2], threshold_ms)
            
    def test_percentile_calculation_accuracy(self):
        """Test percentile calculation accuracy"""
        address = 0x123
        bus_id = 0
        
        # Create controlled latency distribution
        latencies = []
        for i in range(100):
            # Linear distribution from 0.1ms to 1.0ms
            latency_ms = 0.1 + (i / 100.0) * 0.9
            latency_ns = int(latency_ms * 1_000_000)
            latencies.append(latency_ns)
            
        # Add statistics
        stats = CanLatencyStatistics(message_address=address, bus_id=bus_id)
        for latency in latencies:
            stats.update_statistics(latency)
            
        # Verify percentiles
        sorted_latencies = sorted(latencies)
        
        # P50 should be around 0.55ms
        expected_p50 = np.percentile(sorted_latencies, 50)
        self.assertAlmostEqual(stats.p50_latency_ns, expected_p50, delta=10000)
        
        # P90 should be around 0.91ms
        expected_p90 = np.percentile(sorted_latencies, 90)
        self.assertAlmostEqual(stats.p90_latency_ns, expected_p90, delta=10000)
        
        # P99 should be around 0.99ms
        expected_p99 = np.percentile(sorted_latencies, 99)
        self.assertAlmostEqual(stats.p99_latency_ns, expected_p99, delta=10000)
        
    def test_jitter_calculation(self):
        """Test jitter calculation for latency stability analysis"""
        address = 0x123
        bus_id = 0
        
        # Create alternating latency pattern (high jitter)
        base_latency = 500_000  # 0.5ms
        alternating_latencies = []
        
        for i in range(20):
            if i % 2 == 0:
                alternating_latencies.append(base_latency - 100_000)  # 0.4ms
            else:
                alternating_latencies.append(base_latency + 100_000)  # 0.6ms
                
        # Add statistics
        stats = CanLatencyStatistics(message_address=address, bus_id=bus_id)
        for latency in alternating_latencies:
            stats.update_statistics(latency)
            
        # Verify jitter calculation
        expected_jitter = 100_000  # 0.1ms alternating
        tolerance = expected_jitter * 0.5  # 50% tolerance
        
        self.assertAlmostEqual(stats.jitter_ns, expected_jitter, delta=tolerance)
        
    def test_memory_efficiency(self):
        """Test memory efficiency with large sample sets"""
        address = 0x123
        bus_id = 0
        
        # Monitor memory usage
        start_memory = self.process.memory_info().rss / 1024 / 1024
        
        # Add large number of samples
        sample_count = 2000  # Exceed max_samples_per_message
        
        for i in range(sample_count):
            # Create sample
            sample = CanLatencySample(
                send_time=time.monotonic() - 0.001,
                receive_time=time.monotonic(),
                latency_ns=500_000 + (i % 100) * 1000,  # 0.5-0.6ms
                message_address=address,
                bus_id=bus_id,
                message_length=8
            )
            
            # Store sample
            msg_key = (address, bus_id)
            if msg_key not in self.monitor.latency_samples:
                self.monitor.latency_samples[msg_key] = deque(maxlen=self.monitor.max_samples_per_message)
                self.monitor.latency_statistics[msg_key] = CanLatencyStatistics(
                    message_address=address, bus_id=bus_id
                )
                
            self.monitor.latency_samples[msg_key].append(sample)
            self.monitor.latency_statistics[msg_key].update_statistics(sample.latency_ns)
            
        # Check memory usage
        end_memory = self.process.memory_info().rss / 1024 / 1024
        memory_growth = end_memory - start_memory
        
        # Memory should be bounded (deque should limit growth)
        self.assertLess(memory_growth, 20)  # Less than 20MB growth
        
        # Verify sample limit enforcement
        self.assertLessEqual(len(self.monitor.latency_samples[msg_key]), 
                           self.monitor.max_samples_per_message)


class TestCanPerformanceSystemComprehensive(unittest.TestCase):
    """Comprehensive tests for integrated CAN Performance System"""
    
    def setUp(self):
        self.config = CanPerformanceConfig(
            bus_count=3,
            enable_ui=False,  # Disable UI for testing
            update_rate_hz=20,
            target_precision_ns=100,
            alert_threshold_ms=0.5,
            log_level="INFO"
        )
        self.system = CanPerformanceSystem(self.config)
        
    def tearDown(self):
        if self.system.running:
            self.system.stop_system()
            
    def test_system_startup_performance(self):
        """Test system startup performance"""
        start_time = time.monotonic()
        
        self.system.start_system()
        
        startup_time = time.monotonic() - start_time
        
        # Startup should be fast (<1 second)
        self.assertLess(startup_time, 1.0)
        self.assertTrue(self.system.running)
        
        # All components should be initialized
        expected_components = ['performance_monitor', 'rk3588_analyzer', 'latency_monitor']
        for component_name in expected_components:
            self.assertIn(component_name, self.system.components)
            
    def test_system_integration_accuracy(self):
        """Test accuracy of integrated system components"""
        self.system.start_system()
        
        # Test coordinated message processing
        address = 0x123
        bus_id = 0
        expected_latency_ms = 0.5
        
        # Get component references
        perf_monitor = self.system.components['performance_monitor']
        latency_monitor = self.system.components['latency_monitor']
        
        # Simulate message exchange with precise timing
        send_time = time.monotonic()
        
        # Set up timing tracking in both monitors
        perf_monitor.message_timings[(address, bus_id)] = send_time
        latency_monitor.message_timings[(address, bus_id, b'\x00' * 8)] = send_time
        
        # Wait for expected latency
        time.sleep(expected_latency_ms / 1000)
        
        # Process message in both monitors
        mock_msg = Mock()
        mock_msg.address = address
        mock_msg.src = bus_id
        mock_msg.dat = b'\x00' * 8
        
        receive_time = time.monotonic()
        
        perf_monitor._process_single_can_message(mock_msg, int(receive_time * 1e9))
        latency_monitor._measure_message_latency(
            mock_msg, 
            int(receive_time * 1_000_000_000),
            int(receive_time * 1_000_000_000)
        )
        
        # Verify both monitors recorded similar latency
        perf_stats = perf_monitor.get_message_metrics(address)
        latency_stats = latency_monitor.get_latency_statistics(address, bus_id)
        
        self.assertIsNotNone(perf_stats)
        self.assertIsNotNone(latency_stats)
        
        # Latencies should be similar (within 20%)
        perf_latency_ms = perf_stats.avg_latency * 1000
        latency_latency_ms = latency_stats.avg_latency_ns / 1_000_000
        
        tolerance = expected_latency_ms * 0.2
        self.assertAlmostEqual(perf_latency_ms, latency_latency_ms, delta=tolerance)
        
    def test_system_performance_under_load(self):
        """Test system performance under high load"""
        self.system.start_system()
        
        # Get component references
        perf_monitor = self.system.components['performance_monitor']
        
        # Generate high message load
        message_count = 5000
        start_time = time.monotonic()
        
        for i in range(message_count):
            mock_msg = Mock()
            mock_msg.address = 0x100 + (i % 256)
            mock_msg.src = i % 3
            mock_msg.dat = b'\x00' * 8
            
            perf_monitor._process_single_can_message(mock_msg, int(time.monotonic() * 1e9))
            
        processing_time = time.monotonic() - start_time
        processing_rate = message_count / processing_time
        
        # Performance requirements
        self.assertGreater(processing_rate, 2000)  # Must handle >2000 msg/s
        self.assertLess(processing_time, 3.0)  # Must complete in <3 seconds
        
        # Verify metrics accuracy
        summary = perf_monitor.get_summary_stats()
        self.assertEqual(summary['total_messages'], message_count)
        
    def test_system_status_reporting(self):
        """Test comprehensive system status reporting"""
        self.system.start_system()
        
        # Let system run briefly
        time.sleep(1.0)
        
        # Get system status
        status = self.system.get_system_status()
        
        # Verify status completeness
        required_status_fields = [
            'running', 'uptime_seconds', 'components', 'performance_summary'
        ]
        
        for field in required_status_fields:
            self.assertIn(field, status, f"Missing status field: {field}")
            
        # Verify component status
        expected_components = ['performance_monitor', 'rk3588_analyzer', 'latency_monitor']
        for component_name in expected_components:
            self.assertIn(component_name, status['components'])
            component_status = status['components'][component_name]
            
            self.assertIn('active', component_status)
            self.assertIn('type', component_status)
            self.assertTrue(component_status['active'])  # Should be running
            
        # Verify performance summary
        perf_summary = status['performance_summary']
        self.assertIn('total_messages', perf_summary)
        self.assertIn('unique_messages', perf_summary)
        self.assertIn('monitoring_duration', perf_summary)
        
    def test_configuration_validation(self):
        """Test configuration validation and defaults"""
        # Test default configuration
        default_config = CanPerformanceConfig()
        
        self.assertEqual(default_config.bus_count, 3)
        self.assertEqual(len(default_config.can_speeds), 3)
        self.assertEqual(len(default_config.can_controller_ids), 3)
        self.assertTrue(default_config.enable_ui)
        self.assertEqual(default_config.target_precision_ns, 100)
        
        # Test custom configuration
        custom_config = CanPerformanceConfig(
            bus_count=2,
            enable_ui=False,
            target_precision_ns=50,
            alert_threshold_ms=0.3,
            update_rate_hz=50
        )
        
        self.assertEqual(custom_config.bus_count, 2)
        self.assertFalse(custom_config.enable_ui)
        self.assertEqual(custom_config.target_precision_ns, 50)
        self.assertEqual(custom_config.alert_threshold_ms, 0.3)
        self.assertEqual(custom_config.update_rate_hz, 50)
        
    def test_error_recovery_and_resilience(self):
        """Test system error recovery and resilience"""
        self.system.start_system()
        
        # Simulate component failure
        perf_monitor = self.system.components['performance_monitor']
        original_running = perf_monitor.running
        
        # Force stop one component
        if hasattr(perf_monitor, 'stop_monitoring'):
            perf_monitor.stop_monitoring()
            
        # Get status should still work
        try:
            status = self.system.get_system_status()
            self.assertIn('components', status)
            self.assertIn('performance_monitor', status['components'])
        except Exception as e:
            self.fail(f"System should handle component failure gracefully: {e}")
            
        # System should still report overall status
        self.assertIn('running', status)


class TestPerformanceBenchmarks(unittest.TestCase):
    """Performance benchmarks for the complete system"""
    
    def setUp(self):
        self.benchmark_results = {}
        
    def benchmark_message_processing_throughput(self):
        """Benchmark message processing throughput"""
        print("\nBenchmarking message processing throughput...")
        
        monitor = CanPerformanceMonitor(bus_count=3, performance_window=1.0)
        
        test_cases = [
            (1000, "1K messages"),
            (10000, "10K messages"),
            (50000, "50K messages"),
        ]
        
        for message_count, description in test_cases:
            # Clear previous data
            monitor.message_metrics.clear()
            monitor.bus_metrics.clear()
            for bus_id in range(3):
                monitor.bus_metrics[bus_id] = CanBusMetrics(bus_id=bus_id)
                
            start_time = time.monotonic()
            
            # Process messages
            for i in range(message_count):
                mock_msg = Mock()
                mock_msg.address = 0x100 + (i % 256)
                mock_msg.src = i % 3
                mock_msg.dat = b'\x00' * 8
                
                monitor._process_single_can_message(mock_msg, int(time.monotonic() * 1e9))
                
            processing_time = time.monotonic() - start_time
            processing_rate = message_count / processing_time
            
            self.benchmark_results[f"throughput_{description}"] = {
                'message_count': message_count,
                'processing_time': processing_time,
                'processing_rate': processing_rate,
                'messages_per_second': processing_rate
            }
            
            print(f"  {description}: {processing_rate:.1f} msg/s "
                  f"({processing_time:.3f}s)")
            
            # Performance requirements
            self.assertGreater(processing_rate, 1000)  # At least 1000 msg/s
            
    def benchmark_latency_measurement_precision(self):
        """Benchmark latency measurement precision"""
        print("\nBenchmarking latency measurement precision...")
        
        monitor = CanLatencyMonitor(
            target_precision_ns=100,
            max_samples_per_message=1000
        )
        
        # Test different latency ranges
        test_latencies = [
            (100_000, "0.1ms"),    # 100μs
            (500_000, "0.5ms"),    # 500μs
            (1_000_000, "1.0ms"),  # 1ms
            (5_000_000, "5.0ms"),  # 5ms
        ]
        
        for expected_latency_ns, description in test_latencies:
            address = 0x123
            bus_id = 0
            
            # Clear previous data
            monitor.latency_samples.clear()
            monitor.latency_statistics.clear()
            
            # Measure multiple samples
            sample_count = 50
            measured_latencies = []
            
            for i in range(sample_count):
                # Precise timing
                send_time = time.monotonic()
                monitor.message_timings[(address, bus_id, bytes([i]))] = send_time
                
                # Wait for exact latency
                time.sleep(expected_latency_ns / 1_000_000_000)
                
                # Process receive
                mock_msg = Mock()
                mock_msg.address = address
                mock_msg.src = bus_id
                mock_msg.dat = bytes([i])
                
                receive_time = time.monotonic()
                monitor._measure_message_latency(
                    mock_msg,
                    int(receive_time * 1_000_000_000),
                    int(receive_time * 1_000_000_000)
                )
                
            # Analyze precision
            stats = monitor.latency_statistics[(address, bus_id)]
            
            # Calculate measurement error
            measurement_error = abs(stats.avg_latency_ns - expected_latency_ns)
            error_percentage = (measurement_error / expected_latency_ns) * 100
            
            self.benchmark_results[f"precision_{description}"] = {
                'expected_latency_ns': expected_latency_ns,
                'measured_latency_ns': stats.avg_latency_ns,
                'measurement_error_ns': measurement_error,
                'error_percentage': error_percentage,
                'std_deviation_ns': stats.std_latency_ns
            }
            
            print(f"  {description}: {error_percentage:.2f}% error "
                  f"(σ={stats.std_latency_ns/1000:.1f}μs)")
            
            # Precision requirements
            self.assertLess(error_percentage, 15.0)  # Less than 15% error
            
    def benchmark_memory_efficiency(self):
        """Benchmark memory efficiency"""
        print("\nBenchmarking memory efficiency...")
        
        process = psutil.Process()
        
        # Test system memory usage
        config = CanPerformanceConfig(enable_ui=False)
        system = CanPerformanceSystem(config)
        
        start_memory = process.memory_info().rss / 1024 / 1024
        
        system.start_system()
        
        # Generate load
        monitor = system.components['performance_monitor']
        message_count = 10000
        
        for i in range(message_count):
            mock_msg = Mock()
            mock_msg.address = 0x100 + (i % 256)
            mock_msg.src = i % 3
            mock_msg.dat = b'\x00' * 8
            
            monitor._process_single_can_message(mock_msg, int(time.monotonic() * 1e9))
            
        # Let system stabilize
        time.sleep(1.0)
        
        peak_memory = process.memory_info().rss / 1024 / 1024
        memory_per_message = (peak_memory - start_memory) / message_count * 1024 * 1024
        
        system.stop_system()
        
        # Final memory
        final_memory = process.memory_info().rss / 1024 / 1024
        memory_leak = final_memory - start_memory
        
        self.benchmark_results['memory_efficiency'] = {
            'start_memory_mb': start_memory,
            'peak_memory_mb': peak_memory,
            'final_memory_mb': final_memory,
            'memory_per_message_bytes': memory_per_message,
            'memory_leak_mb': memory_leak
        }
        
        print(f"  Memory per message: {memory_per_message:.0f} bytes")
        print(f"  Memory leak: {memory_leak:.1f} MB")
        
        # Memory requirements
        self.assertLess(memory_per_message, 1000)  # Less than 1KB per message
        self.assertLess(memory_leak, 20)  # Less than 20MB leak
        
    def test_benchmark_summary(self):
        """Generate benchmark summary"""
        print("\n" + "="*60)
        print("PERFORMANCE BENCHMARK SUMMARY")
        print("="*60)
        
        # Run all benchmarks
        self.benchmark_message_processing_throughput()
        self.benchmark_latency_measurement_precision()
        self.benchmark_memory_efficiency()
        
        # Save results
        with open('can_performance_benchmarks.json', 'w') as f:
            json.dump(self.benchmark_results, f, indent=2)
            
        print(f"\nBenchmark results saved to can_performance_benchmarks.json")
        print("="*60)


class TestIntegrationScenarios(unittest.TestCase):
    """Real-world integration scenarios"""
    
    def test_vehicle_can_monitoring_scenario(self):
        """Test vehicle CAN monitoring scenario"""
        config = CanPerformanceConfig(
            bus_count=3,
            can_speeds=[500, 250, 125],  # Typical vehicle speeds
            enable_ui=False,
            update_rate_hz=10
        )
        
        system = CanPerformanceSystem(config)
        
        try:
            system.start_system()
            
            # Simulate typical vehicle CAN traffic
            vehicle_messages = [
                # Engine messages (high frequency)
                {'address': 0x100, 'bus': 0, 'freq': 100, 'data': b'\x00' * 8},
                {'address': 0x101, 'bus': 0, 'freq': 50, 'data': b'\x01' * 8},
                {'address': 0x102, 'bus': 0, 'freq': 20, 'data': b'\x02' * 8},
                
                # Safety messages (medium frequency)
                {'address': 0x200, 'bus': 1, 'freq': 10, 'data': b'\x10' * 8},
                {'address': 0x201, 'bus': 1, 'freq': 5, 'data': b'\x11' * 8},
                
                # Comfort messages (low frequency)
                {'address': 0x300, 'bus': 2, 'freq': 2, 'data': b'\x20' * 8},
                {'address': 0x301, 'bus': 2, 'freq': 1, 'data': b'\x21' * 8},
            ]
            
            # Simulate 10 seconds of vehicle operation
            duration = 10.0
            start_time = time.monotonic()
            
            while time.monotonic() - start_time < duration:
                current_time = time.monotonic()
                
                # Generate messages based on frequency
                for msg_config in vehicle_messages:
                    # Check if message should be sent this cycle
                    if int(current_time * msg_config['freq']) != int((current_time - 0.1) * msg_config['freq']):
                        mock_msg = Mock()
                        mock_msg.address = msg_config['address']
                        mock_msg.src = msg_config['bus']
                        mock_msg.dat = msg_config['data']
                        
                        system.components['performance_monitor']._process_single_can_message(
                            mock_msg, int(current_time * 1e9)
                        )
                        
                time.sleep(0.1)  # 100ms cycles
                
            # Verify vehicle monitoring metrics
            status = system.get_system_status()
            
            self.assertGreater(status['performance_summary']['total_messages'], 0)
            self.assertGreater(status['performance_summary']['unique_messages'], 0)
            self.assertGreater(status['uptime_seconds'], 5.0)
            
            print(f"Vehicle scenario: {status['performance_summary']['total_messages']} messages processed")
            
        finally:
            system.stop_system()
            
    def test_high_performance_racing_scenario(self):
        """Test high-performance racing scenario"""
        config = CanPerformanceConfig(
            bus_count=3,
            can_speeds=[1000, 1000, 500],  # High-speed buses
            target_precision_ns=50,  # Ultra-high precision
            alert_threshold_ms=0.1,  # Very low latency threshold
            update_rate_hz=50,  # High update rate
            enable_ui=False
        )
        
        system = CanPerformanceSystem(config)
        
        try:
            system.start_system()
            
            # Simulate racing CAN traffic (very high frequency)
            racing_messages = [
                {'address': 0x100, 'bus': 0, 'freq': 1000},  # 1kHz
                {'address': 0x101, 'bus': 0, 'freq': 500},   # 500Hz
                {'address': 0x102, 'bus': 0, 'freq': 250},   # 250Hz
                {'address': 0x200, 'bus': 1, 'freq': 800},   # 800Hz
                {'address': 0x201, 'bus': 1, 'freq': 400},   # 400Hz
                {'address': 0x300, 'bus': 2, 'freq': 200},   # 200Hz
            ]
            
            # Simulate 5 seconds of racing operation
            duration = 5.0
            start_time = time.monotonic()
            message_count = 0
            
            while time.monotonic() - start_time < duration:
                current_time = time.monotonic()
                
                # Generate high-frequency messages
                for msg_config in racing_messages:
                    messages_this_cycle = int(msg_config['freq'] * 0.01)  # Per 10ms
                    
                    for _ in range(messages_this_cycle):
                        mock_msg = Mock()
                        mock_msg.address = msg_config['address']
                        mock_msg.src = msg_config['bus']
                        mock_msg.dat = b'\xFF' * 8  # Full data
                        
                        system.components['performance_monitor']._process_single_can_message(
                            mock_msg, int(current_time * 1e9)
                        )
                        message_count += 1
                        
                time.sleep(0.01)  # 10ms cycles for high frequency
                
            # Verify high-performance metrics
            status = system.get_system_status()
            
            self.assertGreater(status['performance_summary']['total_messages'], 10000)
            self.assertGreater(message_count, 5000)  # High message count
            
            print(f"Racing scenario: {message_count} high-frequency messages processed")
            
        finally:
            system.stop_system()


def run_comprehensive_test_suite():
    """Run the comprehensive test suite with detailed reporting"""
    print("="*80)
    print("CAN PERFORMANCE MONITORING - COMPREHENSIVE TEST SUITE")
    print("="*80)
    
    # Create test suite
    loader = unittest.TestLoader()
    suite = unittest.TestSuite()
    
    # Add all test classes
    test_classes = [
        TestCanPerformanceMonitorComprehensive,
        TestRK3588CanAnalyzerComprehensive,
        TestCanLatencyMonitorComprehensive,
        TestCanPerformanceSystemComprehensive,
        TestPerformanceBenchmarks,
        TestIntegrationScenarios
    ]
    
    for test_class in test_classes:
        tests = loader.loadTestsFromTestCase(test_class)
        suite.addTests(tests)
    
    # Run tests with detailed reporting
    runner = unittest.TextTestRunner(verbosity=2, buffer=True)
    result = runner.run(suite)
    
    # Generate summary report
    print("\n" + "="*80)
    print("TEST SUMMARY")
    print("="*80)
    print(f"Tests run: {result.testsRun}")
    print(f"Failures: {len(result.failures)}")
    print(f"Errors: {len(result.errors)}")
    print(f"Success rate: {((result.testsRun - len(result.failures) - len(result.errors)) / result.testsRun * 100):.1f}%")
    
    if result.failures:
        print("\nFAILURES:")
        for test, traceback in result.failures:
            print(f"  {test}: {traceback}")
            
    if result.errors:
        print("\nERRORS:")
        for test, traceback in result.errors:
            print(f"  {test}: {traceback}")
            
    print("="*80)
    
    return result.wasSuccessful()


if __name__ == "__main__":
    success = run_comprehensive_test_suite()
    sys.exit(0 if success else 1)