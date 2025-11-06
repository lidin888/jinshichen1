#!/usr/bin/env python3
"""
CAN Performance Monitoring System - Installation Validation
Comprehensive validation script for production deployment
"""

import os
import sys
import time
import json
import psutil
import subprocess
import importlib
from pathlib import Path
from typing import Dict, List, Tuple, Optional

class ValidationResult:
    """Validation test result"""
    def __init__(self, test_name: str, passed: bool, message: str = "", details: Dict = None):
        self.test_name = test_name
        self.passed = passed
        self.message = message
        self.details = details or {}
        self.timestamp = time.time()

class InstallationValidator:
    """Comprehensive installation validator"""
    
    def __init__(self):
        self.results: List[ValidationResult] = []
        self.start_time = time.time()
        
    def add_result(self, test_name: str, passed: bool, message: str = "", details: Dict = None):
        """Add validation result"""
        result = ValidationResult(test_name, passed, message, details)
        self.results.append(result)
        return result
        
    def log(self, message: str):
        """Log message with timestamp"""
        print(f"[{time.strftime('%H:%M:%S')}]: {message}")
        
    def validate_python_environment(self) -> bool:
        """Validate Python environment and dependencies"""
        self.log("Validating Python environment...")
        
        # Check Python version
        python_version = sys.version_info
        if python_version.major < 3 or (python_version.major == 3 and python_version.minor < 7):
            return self.add_result(
                "Python Version",
                False,
                f"Python 3.7+ required, found {python_version.major}.{python_version.minor}"
            ).passed
            
        self.add_result("Python Version", True, f"Python {python_version.major}.{python_version.minor}.{python_version.micro}")
        
        # Check required modules
        required_modules = [
            'numpy', 'psutil', 'threading', 'time', 'json',
            'cereal.messaging', 'cereal', 'log'
        ]
        
        missing_modules = []
        for module in required_modules:
            try:
                importlib.import_module(module)
            except ImportError:
                missing_modules.append(module)
                
        if missing_modules:
            return self.add_result(
                "Required Modules",
                False,
                f"Missing modules: {', '.join(missing_modules)}"
            ).passed
            
        self.add_result("Required Modules", True, "All required modules available")
        
        # Check optional modules
        optional_modules = ['PyQt5', 'pyqtgraph']
        optional_available = []
        
        for module in optional_modules:
            try:
                importlib.import_module(module)
                optional_available.append(module)
            except ImportError:
                pass
                
        self.add_result(
            "Optional Modules",
            True,
            f"Available: {', '.join(optional_available) if optional_available else 'None'}"
        )
        
        return True
        
    def validate_system_dependencies(self) -> bool:
        """Validate system dependencies and tools"""
        self.log("Validating system dependencies...")
        
        # Check required system tools
        required_tools = [
            'python3', 'pip3', 'gcc', 'make', 'git'
        ]
        
        missing_tools = []
        for tool in required_tools:
            try:
                subprocess.run(['which', tool], check=True, capture_output=True)
            except subprocess.CalledProcessError:
                missing_tools.append(tool)
                
        if missing_tools:
            return self.add_result(
                "System Tools",
                False,
                f"Missing tools: {', '.join(missing_tools)}"
            ).passed
            
        self.add_result("System Tools", True, "All required tools available")
        
        # Check CAN utilities
        can_tools = ['candump', 'cansend', 'cangen']
        can_available = []
        
        for tool in can_tools:
            try:
                subprocess.run(['which', tool], check=True, capture_output=True)
                can_available.append(tool)
            except subprocess.CalledProcessError:
                pass
                
        self.add_result(
            "CAN Utilities",
            len(can_available) > 0,
            f"Available: {', '.join(can_available) if can_available else 'None'}"
        )
        
        return len(missing_tools) == 0
        
    def validate_can_interfaces(self) -> bool:
        """Validate CAN interfaces"""
        self.log("Validating CAN interfaces...")
        
        # Check if CAN interfaces exist
        try:
            result = subprocess.run(['ip', 'link', 'show'], capture_output=True, text=True)
            interfaces = result.stdout
            
            can_interfaces = []
            for i in range(3):
                interface_name = f"can{i}"
                if interface_name in interfaces:
                    can_interfaces.append(interface_name)
                    
            if not can_interfaces:
                return self.add_result(
                    "CAN Interfaces",
                    False,
                    "No CAN interfaces found (can0, can1, can2)"
                ).passed
                
            self.add_result(
                "CAN Interfaces",
                True,
                f"Found: {', '.join(can_interfaces)}"
            )
            
            # Check interface status
            for interface in can_interfaces:
                try:
                    result = subprocess.run(['ip', 'link', 'show', interface], 
                                          capture_output=True, text=True)
                    if "state UP" in result.stdout:
                        self.add_result(f"{interface} Status", True, "Interface is up")
                    else:
                        self.add_result(f"{interface} Status", False, "Interface is down")
                except subprocess.CalledProcessError:
                    self.add_result(f"{interface} Status", False, "Cannot check interface status")
                    
        except Exception as e:
            return self.add_result(
                "CAN Interfaces",
                False,
                f"Error checking interfaces: {e}"
            ).passed
            
        return len(can_interfaces) > 0
        
    def validate_source_code(self) -> bool:
        """Validate source code availability and structure"""
        self.log("Validating source code...")
        
        # Check main components
        required_files = [
            'can_performance_monitor.py',
            'rk3588_can_analyzer.py',
            'can_latency_monitor.py',
            'can_performance_main.py',
            'test_can_performance.py',
            'test_can_performance_comprehensive.py'
        ]
        
        missing_files = []
        current_dir = Path(__file__).parent
        
        for file in required_files:
            file_path = current_dir / file
            if not file_path.exists():
                missing_files.append(file)
            elif file_path.stat().st_size == 0:
                missing_files.append(f"{file} (empty)")
                
        if missing_files:
            return self.add_result(
                "Source Files",
                False,
                f"Missing files: {', '.join(missing_files)}"
            ).passed
            
        self.add_result("Source Files", True, f"All {len(required_files)} files present")
        
        # Check file sizes (basic validation)
        total_size = 0
        for file in required_files:
            file_path = current_dir / file
            size = file_path.stat().st_size
            total_size += size
            
        self.add_result(
            "Source Code Size",
            total_size > 10000,  # At least 10KB total
            f"Total size: {total_size:,} bytes"
        )
        
        return len(missing_files) == 0
        
    def validate_cereal_integration(self) -> bool:
        """Validate cereal messaging integration"""
        self.log("Validating cereal integration...")
        
        try:
            # Check if cereal is available
            import cereal
            import cereal.messaging as messaging
            
            self.add_result("Cereal Import", True, f"Version: {getattr(cereal, '__version__', 'unknown')}")
            
            # Check message types
            try:
                from cereal import log
                self.add_result("Cereal Log", True, "Log module available")
            except ImportError:
                self.add_result("Cereal Log", False, "Log module not available")
                
            # Check messaging functionality
            try:
                # Test basic messaging functionality
                test_sock = messaging.pub_sock('test')
                if test_sock:
                    self.add_result("Cereal Messaging", True, "Basic messaging works")
                else:
                    self.add_result("Cereal Messaging", False, "Cannot create socket")
            except Exception as e:
                self.add_result("Cereal Messaging", False, f"Messaging error: {e}")
                
        except ImportError as e:
            return self.add_result(
                "Cereal Integration",
                False,
                f"Cannot import cereal: {e}"
            ).passed
            
        return True
        
    def validate_performance_monitor(self) -> bool:
        """Validate CAN performance monitor component"""
        self.log("Validating CAN performance monitor...")
        
        try:
            from selfdrive.can.performance.can_performance_monitor import CanPerformanceMonitor
            
            # Test basic initialization
            monitor = CanPerformanceMonitor(bus_count=3, performance_window=1.0)
            
            self.add_result("Performance Monitor Import", True, "Component imported successfully")
            
            # Test basic functionality
            self.assertEqual(monitor.bus_count, 3)
            self.assertEqual(len(monitor.bus_metrics), 3)
            self.assertFalse(monitor.running)
            
            self.add_result("Performance Monitor Init", True, "Initialization successful")
            
            # Test message processing (basic)
            from unittest.mock import Mock
            
            mock_msg = Mock()
            mock_msg.address = 0x123
            mock_msg.src = 0
            mock_msg.dat = b'\x00' * 8
            
            monitor._process_single_can_message(mock_msg, int(time.time() * 1e9))
            
            self.assertIn(0x123, monitor.message_metrics)
            self.assertEqual(monitor.message_metrics[0x123].message_count, 1)
            
            self.add_result("Performance Monitor Processing", True, "Message processing works")
            
        except Exception as e:
            return self.add_result(
                "Performance Monitor",
                False,
                f"Component validation failed: {e}"
            ).passed
            
        return True
        
    def validate_rk3588_analyzer(self) -> bool:
        """Validate RK3588 analyzer component"""
        self.log("Validating RK3588 analyzer...")
        
        try:
            from selfdrive.can.performance.rk3588_can_analyzer import RK3588CanAnalyzer
            
            # Test basic initialization
            analyzer = RK3588CanAnalyzer(can_controller_ids=[0, 1, 2])
            
            self.add_result("RK3588 Analyzer Import", True, "Component imported successfully")
            
            # Test basic properties
            self.assertEqual(analyzer.can_controller_ids, [0, 1, 2])
            self.assertEqual(len(analyzer.hardware_state), 3)
            self.assertEqual(len(analyzer.core_metrics), 3)
            self.assertFalse(analyzer.running)
            
            self.add_result("RK3588 Analyzer Init", True, "Initialization successful")
            
            # Test hardware simulation
            analyzer.simulate_hardware = True
            analyzer.start_analysis()
            
            time.sleep(0.1)  # Let simulation run briefly
            
            self.assertTrue(analyzer.running)
            analyzer.stop_analysis()
            
            self.add_result("RK3588 Analyzer Simulation", True, "Hardware simulation works")
            
        except Exception as e:
            return self.add_result(
                "RK3588 Analyzer",
                False,
                f"Component validation failed: {e}"
            ).passed
            
        return True
        
    def validate_latency_monitor(self) -> bool:
        """Validate CAN latency monitor component"""
        self.log("Validating CAN latency monitor...")
        
        try:
            from selfdrive.can.performance.can_latency_monitor import CanLatencyMonitor
            
            # Test basic initialization
            monitor = CanLatencyMonitor(
                target_precision_ns=100,
                max_samples_per_message=100,
                alert_threshold_ms=0.5
            )
            
            self.add_result("Latency Monitor Import", True, "Component imported successfully")
            
            # Test basic properties
            self.assertEqual(monitor.target_precision_ns, 100)
            self.assertEqual(monitor.max_samples_per_message, 100)
            self.assertEqual(monitor.alert_threshold_ms, 0.5)
            self.assertFalse(monitor.running)
            
            self.add_result("Latency Monitor Init", True, "Initialization successful")
            
            # Test latency statistics
            from selfdrive.can.performance.can_latency_monitor import CanLatencyStatistics
            
            stats = CanLatencyStatistics(message_address=0x123, bus_id=0)
            
            # Add samples
            for latency in [100000, 200000, 300000, 400000, 500000]:
                stats.update_statistics(latency)
                
            self.assertEqual(stats.sample_count, 5)
            self.assertEqual(stats.min_latency_ns, 100000)
            self.assertEqual(stats.max_latency_ns, 500000)
            self.assertAlmostEqual(stats.avg_latency_ns, 300000, delta=1000)
            
            self.add_result("Latency Statistics", True, "Statistics calculation works")
            
        except Exception as e:
            return self.add_result(
                "Latency Monitor",
                False,
                f"Component validation failed: {e}"
            ).passed
            
        return True
        
    def validate_system_integration(self) -> bool:
        """Validate complete system integration"""
        self.log("Validating system integration...")
        
        try:
            from selfdrive.can.performance.can_performance_main import CanPerformanceSystem, CanPerformanceConfig
            
            # Test configuration
            config = CanPerformanceConfig(
                bus_count=3,
                enable_ui=False,
                target_precision_ns=100,
                alert_threshold_ms=0.5
            )
            
            self.add_result("System Config", True, "Configuration created successfully")
            
            # Test system initialization
            system = CanPerformanceSystem(config)
            
            self.assertEqual(len(system.components), 3)  # 3 main components
            self.assertIn('performance_monitor', system.components)
            self.assertIn('rk3588_analyzer', system.components)
            self.assertIn('latency_monitor', system.components)
            
            self.add_result("System Init", True, "System initialized successfully")
            
            # Test system status
            status = system.get_system_status()
            
            self.assertIn('running', status)
            self.assertIn('components', status)
            self.assertEqual(len(status['components']), 3)
            
            self.add_result("System Status", True, "Status reporting works")
            
        except Exception as e:
            return self.add_result(
                "System Integration",
                False,
                f"System integration failed: {e}"
            ).passed
            
        return True
        
    def validate_test_suite(self) -> bool:
        """Validate test suite functionality"""
        self.log("Validating test suite...")
        
        try:
            # Import test modules
            from selfdrive.can.performance.test_can_performance import (
                TestCanPerformanceMonitor,
                TestRK3588CanAnalyzer,
                TestCanLatencyMonitor,
                TestCanPerformanceSystem
            )
            
            self.add_result("Test Suite Import", True, "Test modules imported successfully")
            
            # Run a quick test to verify functionality
            import unittest
            
            # Create test suite with one test from each class
            suite = unittest.TestSuite()
            
            # Add basic tests
            suite.addTest(TestCanPerformanceMonitor('test_initialization'))
            suite.addTest(TestRK3588CanAnalyzer('test_initialization'))
            suite.addTest(TestCanLatencyMonitor('test_initialization'))
            suite.addTest(TestCanPerformanceSystem('test_system_initialization'))
            
            # Run tests
            runner = unittest.TextTestRunner(verbosity=0, stream=open(os.devnull, 'w'))
            result = runner.run(suite)
            
            if result.wasSuccessful():
                self.add_result("Basic Tests", True, f"All {result.testsRun} tests passed")
            else:
                failures = len(result.failures) + len(result.errors)
                self.add_result("Basic Tests", False, f"{failures} tests failed")
                
        except Exception as e:
            return self.add_result(
                "Test Suite",
                False,
                f"Test suite validation failed: {e}"
            ).passed
            
        return result.wasSuccessful()
        
    def validate_performance_requirements(self) -> bool:
        """Validate performance requirements"""
        self.log("Validating performance requirements...")
        
        try:
            from selfdrive.can.performance.can_performance_monitor import CanPerformanceMonitor
            from unittest.mock import Mock
            
            # Test message processing performance
            monitor = CanPerformanceMonitor(bus_count=3)
            
            message_count = 1000
            start_time = time.time()
            
            for i in range(message_count):
                mock_msg = Mock()
                mock_msg.address = 0x100 + (i % 256)
                mock_msg.src = i % 3
                mock_msg.dat = b'\x00' * 8
                
                monitor._process_single_can_message(mock_msg, int(time.time() * 1e9))
                
            processing_time = time.time() - start_time
            processing_rate = message_count / processing_time
            
            self.add_result(
                "Message Processing Rate",
                processing_rate > 1000,  # At least 1000 msg/s
                f"{processing_rate:.1f} messages/second"
            )
            
            # Test memory efficiency
            process = psutil.Process()
            memory_mb = process.memory_info().rss / 1024 / 1024
            
            self.add_result(
                "Memory Usage",
                memory_mb < 100,  # Less than 100MB
                f"{memory_mb:.1f} MB"
            )
            
            # Test CPU usage (should be low for basic test)
            cpu_percent = process.cpu_percent()
            
            self.add_result(
                "CPU Usage",
                cpu_percent < 50,  # Less than 50%
                f"{cpu_percent:.1f}%"
            )
            
        except Exception as e:
            return self.add_result(
                "Performance Requirements",
                False,
                f"Performance validation failed: {e}"
            ).passed
            
        return True
        
    def generate_report(self) -> Dict:
        """Generate validation report"""
        total_tests = len(self.results)
        passed_tests = sum(1 for r in self.results if r.passed)
        failed_tests = total_tests - passed_tests
        
        duration = time.time() - self.start_time
        
        # Categorize results
        categories = {}
        for result in self.results:
            category = result.test_name.split()[0]
            if category not in categories:
                categories[category] = {'passed': 0, 'total': 0}
            categories[category]['total'] += 1
            if result.passed:
                categories[category]['passed'] += 1
                
        report = {
            'summary': {
                'total_tests': total_tests,
                'passed_tests': passed_tests,
                'failed_tests': failed_tests,
                'success_rate': (passed_tests / total_tests * 100) if total_tests > 0 else 0,
                'duration_seconds': duration,
                'timestamp': time.strftime('%Y-%m-%d %H:%M:%S')
            },
            'categories': {
                cat: {
                    'passed': data['passed'],
                    'total': data['total'],
                    'success_rate': (data['passed'] / data['total'] * 100) if data['total'] > 0 else 0
                }
                for cat, data in categories.items()
            },
            'results': [
                {
                    'test_name': r.test_name,
                    'passed': r.passed,
                    'message': r.message,
                    'timestamp': time.strftime('%H:%M:%S', time.localtime(r.timestamp))
                }
                for r in self.results
            ]
        }
        
        return report
        
    def print_summary(self):
        """Print validation summary"""
        print("\n" + "="*80)
        print("CAN PERFORMANCE MONITORING - INSTALLATION VALIDATION SUMMARY")
        print("="*80)
        
        total_tests = len(self.results)
        passed_tests = sum(1 for r in self.results if r.passed)
        failed_tests = total_tests - passed_tests
        
        print(f"Total Tests: {total_tests}")
        print(f"Passed: {passed_tests}")
        print(f"Failed: {failed_tests}")
        print(f"Success Rate: {(passed_tests/total_tests*100):.1f}%")
        print(f"Duration: {time.time() - self.start_time:.1f} seconds")
        print()
        
        # Failed tests
        if failed_tests > 0:
            print("FAILED TESTS:")
            print("-" * 40)
            for result in self.results:
                if not result.passed:
                    print(f"❌ {result.test_name}: {result.message}")
                    
        # Passed tests summary
        print("\nPASSED TESTS:")
        print("-" * 40)
        for result in self.results:
            if result.passed:
                print(f"✅ {result.test_name}: {result.message}")
                
        print("="*80)
        
        # Overall status
        if failed_tests == 0:
            print("🎉 ALL TESTS PASSED - Installation is ready!")
        elif failed_tests <= 2:
            print("⚠️  MOSTLY PASSED - Minor issues detected, system should work")
        else:
            print("❌ SIGNIFICANT ISSUES - Please address failed tests before deployment")
            
    def run_validation(self) -> bool:
        """Run complete validation"""
        self.log("Starting CAN Performance Monitoring System validation...")
        
        # Run all validation tests
        validations = [
            self.validate_python_environment,
            self.validate_system_dependencies,
            self.validate_can_interfaces,
            self.validate_source_code,
            self.validate_cereal_integration,
            self.validate_performance_monitor,
            self.validate_rk3588_analyzer,
            self.validate_latency_monitor,
            self.validate_system_integration,
            self.validate_test_suite,
            self.validate_performance_requirements
        ]
        
        for validation in validations:
            try:
                validation()
            except Exception as e:
                self.add_result(
                    f"Validation Error - {validation.__name__}",
                    False,
                    f"Unexpected error: {e}"
                )
                
        # Generate and save report
        report = self.generate_report()
        
        # Save report to file
        report_file = f"validation_report_{time.strftime('%Y%m%d_%H%M%S')}.json"
        with open(report_file, 'w') as f:
            json.dump(report, f, indent=2)
            
        self.log(f"Validation report saved to {report_file}")
        
        # Print summary
        self.print_summary()
        
        # Return overall success
        return report['summary']['success_rate'] >= 80  # 80% pass rate required


def main():
    """Main validation function"""
    print("="*80)
    print("CAN PERFORMANCE MONITORING SYSTEM - INSTALLATION VALIDATION")
    print("="*80)
    print(f"Validation started at: {time.strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"Python version: {sys.version}")
    print(f"Platform: {sys.platform}")
    print("="*80)
    
    # Create validator
    validator = InstallationValidator()
    
    # Run validation
    success = validator.run_validation()
    
    # Exit with appropriate code
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()