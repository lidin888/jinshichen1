#!/usr/bin/env python3
"""
Test script for TC275 Safety Monitoring System
Demonstrates all components of the safety monitoring system
"""

import time
import threading
import random
from typing import List, Dict
import cereal.messaging as messaging
from cereal import custom

from selfdrive.safety.safety_monitoring_main import SafetyMonitoringSystem, SafetyMonitoringConfig
from selfdrive.safety.tc275_safety_monitor import Tc275SafetyMonitor, SafetyDecision


class SafetyMonitoringSimulator:
    """
    Simulates TC275 safety module for testing
    Generates realistic safety data and scenarios
    """
    
    def __init__(self):
        self.running = False
        self.simulation_thread = None
        
        # Simulation state
        self.current_status = 2  # OPERATIONAL
        self.current_asil = 4    # ASIL_D
        self.health_metrics = {
            'cpu_utilization': 25.0,
            'memory_usage': 55.0,
            'temperature': 52.0,
            'voltage': 3300.0,
            'communication_errors': 0,
            'uptime': 0.0
        }
        
        # Messaging
        self.safety_sock = None
        self.custom_sock = None
        
    def start_simulation(self):
        """Start safety simulation"""
        if self.running:
            return
            
        self.running = True
        
        # Initialize messaging
        self.safety_sock = messaging.pub_sock('safetyStatus')
        self.custom_sock = messaging.pub_sock('custom')
        
        # Start simulation thread
        self.simulation_thread = threading.Thread(target=self._simulation_loop, daemon=True)
        self.simulation_thread.start()
        
        print("Safety simulation started")
        
    def stop_simulation(self):
        """Stop safety simulation"""
        self.running = False
        if self.simulation_thread:
            self.simulation_thread.join(timeout=1.0)
            
        if self.safety_sock:
            self.safety_sock.close()
        if self.custom_sock:
            self.custom_sock.close()
            
        print("Safety simulation stopped")
        
    def _simulation_loop(self):
        """Main simulation loop"""
        start_time = time.time()
        decision_count = 0
        
        while self.running:
            try:
                current_time = time.time()
                
                # Update health metrics with realistic variations
                self._update_health_metrics()
                
                # Generate safety decisions based on conditions
                decisions = self._generate_safety_decisions()
                
                # Publish safety status
                self._publish_safety_status()
                
                # Publish custom messages (EOP controls state)
                if decision_count % 10 == 0:  # Every 10 decisions
                    self._publish_custom_status()
                    
                # Generate weather data occasionally
                if decision_count % 50 == 0:  # Every 50 decisions
                    self._publish_weather_data()
                    
                # Occasionally simulate faults or status changes
                if decision_count % 200 == 0:  # Every 200 decisions
                    self._simulate_status_change()
                    
                decision_count += len(decisions)
                
                # Small delay
                time.sleep(0.1)  # 100ms
                
            except Exception as e:
                print(f"Simulation error: {e}")
                time.sleep(1.0)
                
    def _update_health_metrics(self):
        """Update health metrics with realistic variations"""
        # CPU utilization (20-40% normal range)
        self.health_metrics['cpu_utilization'] += random.uniform(-2, 2)
        self.health_metrics['cpu_utilization'] = max(15, min(45, self.health_metrics['cpu_utilization']))
        
        # Memory usage (45-65% normal range)
        self.health_metrics['memory_usage'] += random.uniform(-1, 1)
        self.health_metrics['memory_usage'] = max(40, min(70, self.health_metrics['memory_usage']))
        
        # Temperature (48-58°C normal range)
        self.health_metrics['temperature'] += random.uniform(-0.5, 0.5)
        self.health_metrics['temperature'] = max(45, min(65, self.health_metrics['temperature']))
        
        # Voltage (3.2-3.4V normal range)
        self.health_metrics['voltage'] += random.uniform(-10, 10)
        self.health_metrics['voltage'] = max(3200, min(3400, self.health_metrics['voltage']))
        
        # Occasional communication errors
        if random.random() < 0.01:  # 1% chance
            self.health_metrics['communication_errors'] += 1
            
        self.health_metrics['uptime'] = time.time() - (getattr(self, 'start_time', time.time()) - 3600)
        
    def _generate_safety_decisions(self) -> List[Dict]:
        """Generate realistic safety decisions"""
        decisions = []
        
        # Base decision on current conditions
        weather_factor = getattr(self, 'current_weather', {}).get('visibility_km', 10.0)
        temp_factor = self.health_metrics['temperature']
        cpu_factor = self.health_metrics['cpu_utilization']
        
        # Generate decisions based on conditions
        if random.random() < 0.3:  # 30% chance of decision
            decision_type = 'allow'
            severity = random.randint(1, 3)
            reason = "Normal operation"
            
            # Weather-based decisions
            if weather_factor < 1.0:
                decision_type = random.choice(['limit', 'monitor'])
                severity = random.randint(7, 9)
                reason = f"Low visibility: {weather_factor:.1f}km"
            elif weather_factor < 2.0:
                decision_type = random.choice(['allow', 'monitor'])
                severity = random.randint(4, 6)
                reason = f"Reduced visibility: {weather_factor:.1f}km"
                
            # Temperature-based decisions
            elif temp_factor > 60:
                decision_type = 'monitor'
                severity = random.randint(5, 7)
                reason = f"High temperature: {temp_factor:.1f}°C"
            elif temp_factor > 55:
                decision_type = random.choice(['allow', 'monitor'])
                severity = random.randint(3, 5)
                reason = f"Elevated temperature: {temp_factor:.1f}°C"
                
            # CPU-based decisions
            elif cpu_factor > 35:
                decision_type = 'monitor'
                severity = random.randint(4, 6)
                reason = f"High CPU usage: {cpu_factor:.1f}%"
            elif cpu_factor > 30:
                decision_type = random.choice(['allow', 'monitor'])
                severity = random.randint(2, 4)
                reason = f"Elevated CPU usage: {cpu_factor:.1f}%"
                
            # Random safety decisions
            elif random.random() < 0.05:  # 5% chance of denial
                decision_type = 'deny'
                severity = random.randint(8, 10)
                reason = random.choice([
                    "Safety parameter exceeded",
                    "Communication timeout",
                    "Hardware fault detected",
                    "External safety intervention"
                ])
                
            # Create decision
            decision = {
                'type': decision_type,
                'reason': reason,
                'severity': severity,
                'timestamp': time.time(),
                'latency_ms': random.uniform(5, 50),  # 5-50ms response time
                'parameters': {
                    'weather_factor': weather_factor,
                    'temperature': temp_factor,
                    'cpu_usage': cpu_factor
                }
            }
            
            decisions.append(decision)
            
        return decisions
        
    def _publish_safety_status(self):
        """Publish safety status messages"""
        if not self.safety_sock:
            return
            
        try:
            msg = messaging.new_message('safetyStatus')
            msg.valid = True
            msg.logMonoTime = messaging.log_now()
            
            # Add TC275 status
            msg.safetyStatus.tc275Status = self.current_status
            msg.safetyStatus.asilLevel = self.current_asil
            
            self.safety_sock.send(msg.to_bytes())
        except Exception as e:
            print(f"Error publishing safety status: {e}")
            
    def _publish_custom_status(self):
        """Publish custom EOP controls state"""
        if not self.custom_sock:
            return
            
        try:
            msg = messaging.new_message('custom')
            msg.valid = True
            msg.logMonoTime = messaging.log_now()
            
            # Create EOP controls state
            eop_state = msg.custom.init('eopControlsState')
            eop_state.tc275SafetyStatus = self.current_status
            eop_state.asilLevel = self.current_asil
            eop_state.externalSafetyEnabled = True
            eop_state.weatherAdaptiveEnabled = True
            eop_state.rk3588OptimizationEnabled = True
            eop_state.npuUtilization = self.health_metrics['cpu_utilization'] * 0.8  # Simulated NPU usage
            eop_state.processingLatencyMs = random.uniform(1, 5)
            
            self.custom_sock.send(msg.to_bytes())
        except Exception as e:
            print(f"Error publishing custom status: {e}")
            
    def _publish_weather_data(self):
        """Publish weather data"""
        if not self.custom_sock:
            return
            
        try:
            msg = messaging.new_message('custom')
            msg.valid = True
            msg.logMonoTime = messaging.log_now()
            
            # Create weather data
            weather = msg.custom.init('weatherData')
            weather.rainIntensity = random.uniform(0, 0.8)
            weather.fogDensity = random.uniform(0, 0.7)
            weather.temperature = random.uniform(-5, 35)
            weather.humidity = random.uniform(30, 90)
            weather.wiperSpeed = random.randint(0, 7)
            weather.visibilityKm = random.uniform(0.2, 15.0)
            weather.roadCondition = random.choice(['dry', 'wet', 'snow', 'ice'])
            weather.confidence = random.uniform(0.7, 0.95)
            
            # Sensor statuses
            weather.rainSensorStatus = random.choice([0, 0, 0, 1])  # Usually OK
            weather.fogSensorStatus = random.choice([0, 0, 0, 1])
            weather.tempSensorStatus = 0  # Always OK
            weather.wiperStatus = random.choice([0, 0, 0, 1])
            
            # Store for decision making
            self.current_weather = {
                'rain_intensity': weather.rainIntensity,
                'fog_density': weather.fogDensity,
                'visibility_km': weather.visibilityKm,
                'temperature': weather.temperature
            }
            
            self.custom_sock.send(msg.to_bytes())
        except Exception as e:
            print(f"Error publishing weather data: {e}")
            
    def _simulate_status_change(self):
        """Simulate occasional status changes"""
        # 90% chance to stay operational
        if random.random() < 0.9:
            self.current_status = 2  # OPERATIONAL
            self.current_asil = 4    # ASIL_D
        else:
            # Simulate various status changes
            status_changes = [
                (3, 3),  # DEGRADED, ASIL_C
                (4, 2),  # FAULT, ASIL_B
                (5, 1),  # SAFE_STATE, ASIL_A
                (6, 3),  # DIAGNOSTIC, ASIL_C
            ]
            self.current_status, self.current_asil = random.choice(status_changes)
            
        print(f"Simulated status change: TC275={self.current_status}, ASIL={self.current_asil}")


def test_basic_monitoring():
    """Test basic safety monitoring functionality"""
    print("=== Testing Basic Safety Monitoring ===")
    
    from selfdrive.safety.tc275_safety_monitor import Tc275SafetyMonitor
    
    monitor = Tc275SafetyMonitor()
    
    try:
        monitor.start_monitoring()
        print("Basic monitoring started successfully")
        
        # Test for 10 seconds
        time.sleep(10)
        
        # Get status
        status, asil = monitor.get_current_status()
        health = monitor.get_health_summary()
        metrics = monitor.get_safety_metrics()
        
        print(f"Status: {status.name}, ASIL: {asil.name}")
        print(f"Health: CPU={health['cpu_utilization']:.1f}%, Temp={health['temperature']:.1f}°C")
        print(f"Metrics: {metrics['total_decisions']} decisions, {metrics['avg_latency_ms']:.2f}ms avg latency")
        
        monitor.stop_monitoring()
        print("Basic monitoring test completed successfully")
        
    except Exception as e:
        print(f"Basic monitoring test failed: {e}")
        return False
        
    return True


def test_with_simulation():
    """Test with simulated TC275 data"""
    print("\n=== Testing with TC275 Simulation ===")
    
    # Create simulator
    simulator = SafetyMonitoringSimulator()
    
    # Create safety monitoring system
    config = SafetyMonitoringConfig(
        enable_visualization=False,  # No GUI in test
        enable_logging=True,
        enable_analysis=True,
        monitoring_interval=0.1,
        report_interval_hours=0.1  # 6 minutes for testing
    )
    
    safety_system = SafetyMonitoringSystem(config)
    
    try:
        # Start simulation
        simulator.start_simulation()
        
        # Start safety monitoring
        if not safety_system.start_system():
            print("Failed to start safety monitoring system")
            return False
            
        print("Safety monitoring system with simulation started")
        
        # Run for 30 seconds
        print("Running simulation for 30 seconds...")
        time.sleep(30)
        
        # Get final status
        system_status = safety_system.get_system_status()
        safety_status = safety_system.get_safety_status()
        
        print(f"\nSystem Status:")
        print(f"  Uptime: {system_status['uptime_seconds']:.1f}s")
        print(f"  Decisions Processed: {system_status['total_decisions_processed']}")
        print(f"  Alerts Generated: {system_status['total_alerts_generated']}")
        
        if 'safety_status' in safety_status:
            print(f"  Safety Status: {safety_status['safety_status']}")
            print(f"  ASIL Level: {safety_status['asil_level']}")
            
        # Stop systems
        safety_system.stop_system()
        simulator.stop_simulation()
        
        print("Simulation test completed successfully")
        return True
        
    except Exception as e:
        print(f"Simulation test failed: {e}")
        safety_system.stop_system()
        simulator.stop_simulation()
        return False


def test_analysis_functionality():
    """Test safety analysis functionality"""
    print("\n=== Testing Safety Analysis ===")
    
    from selfdrive.safety.safety_analyzer import SafetyAnalyzer
    from selfdrive.safety.tc275_safety_monitor import Tc275SafetyMonitor
    
    monitor = Tc275SafetyMonitor()
    analyzer = SafetyAnalyzer(analysis_window_hours=0.1)  # 6 minutes for testing
    
    try:
        monitor.start_monitoring()
        
        # Collect data for 20 seconds
        print("Collecting safety data for analysis...")
        time.sleep(20)
        
        # Perform analysis
        print("Performing safety analysis...")
        analysis_result = analyzer.analyze_safety_system(monitor)
        
        # Generate report
        report = analyzer.generate_safety_report(analysis_result)
        print("\n--- Safety Analysis Report ---")
        print(report)
        
        # Test decision pattern analysis
        decisions = monitor.get_recent_decisions(50)
        patterns = analyzer.analyze_decision_patterns(decisions)
        
        if patterns:
            print(f"\nFound {len(patterns)} decision patterns")
            for i, pattern in enumerate(patterns, 1):
                print(f"  {i}. {pattern.pattern_type}: {pattern.frequency:.2f} frequency")
        else:
            print("\nNo significant decision patterns found")
            
        monitor.stop_monitoring()
        print("Analysis test completed successfully")
        return True
        
    except Exception as e:
        print(f"Analysis test failed: {e}")
        monitor.stop_monitoring()
        return False


def test_integration():
    """Test full system integration"""
    print("\n=== Testing Full System Integration ===")
    
    # Create simulator
    simulator = SafetyMonitoringSimulator()
    
    # Create comprehensive monitoring system
    config = SafetyMonitoringConfig(
        enable_visualization=False,  # No GUI in automated test
        enable_logging=True,
        enable_analysis=True,
        monitoring_interval=0.05,  # 50ms
        report_interval_hours=0.05,  # 3 minutes for testing
        analysis_window_hours=0.05   # 3 minutes for testing
    )
    
    safety_system = SafetyMonitoringSystem(config)
    
    try:
        # Start simulation
        simulator.start_simulation()
        
        # Start comprehensive monitoring
        if not safety_system.start_system():
            print("Failed to start comprehensive monitoring system")
            return False
            
        print("Comprehensive safety monitoring system started")
        
        # Run for 60 seconds
        print("Running comprehensive test for 60 seconds...")
        time.sleep(60)
        
        # Get comprehensive status
        system_status = safety_system.get_system_status()
        safety_status = safety_system.get_safety_status()
        
        print(f"\nFinal System Status:")
        print(f"  Running: {system_status['running']}")
        print(f"  Uptime: {system_status['uptime_seconds']:.1f}s")
        print(f"  Decisions Processed: {system_status['total_decisions_processed']}")
        print(f"  Alerts Generated: {system_status['total_alerts_generated']}")
        print(f"  All Components Initialized: {all([
            system_status['monitor_initialized'],
            system_status['logger_initialized'],
            system_status['analyzer_initialized']
        ])}")
        
        if 'safety_status' in safety_status:
            print(f"  Safety Status: {safety_status['safety_status']}")
            print(f"  ASIL Level: {safety_status['asil_level']}")
            print(f"  Health Score: {safety_status['metrics'].get('safety_response_score', 0):.1f}/100")
            print(f"  Confidence Level: {safety_status['metrics'].get('confidence_level', 0):.2f}")
            
        # Stop systems
        safety_system.stop_system()
        simulator.stop_simulation()
        
        print("Integration test completed successfully")
        return True
        
    except Exception as e:
        print(f"Integration test failed: {e}")
        safety_system.stop_system()
        simulator.stop_simulation()
        return False


def run_all_tests():
    """Run all safety monitoring tests"""
    print("=" * 60)
    print("TC275 Safety Monitoring System - Comprehensive Test Suite")
    print("=" * 60)
    
    test_results = {}
    
    # Run individual tests
    test_results['basic_monitoring'] = test_basic_monitoring()
    test_results['with_simulation'] = test_with_simulation()
    test_results['analysis'] = test_analysis_functionality()
    test_results['integration'] = test_integration()
    
    # Summary
    print("\n" + "=" * 60)
    print("TEST RESULTS SUMMARY")
    print("=" * 60)
    
    passed = 0
    total = len(test_results)
    
    for test_name, result in test_results.items():
        status = "PASSED" if result else "FAILED"
        print(f"{test_name.replace('_', ' ').title()}: {status}")
        if result:
            passed += 1
            
    print(f"\nOverall: {passed}/{total} tests passed")
    
    if passed == total:
        print("\n✅ All tests passed! Safety monitoring system is ready.")
        return True
    else:
        print(f"\n❌ {total - passed} tests failed. Please check the implementation.")
        return False


def main():
    """Main test function"""
    import argparse
    
    parser = argparse.ArgumentParser(description='Test TC275 Safety Monitoring System')
    parser.add_argument('--test', choices=['basic', 'simulation', 'analysis', 'integration', 'all'],
                       default='all', help='Which test to run')
    parser.add_argument('--duration', type=int, default=60,
                       help='Test duration in seconds (default: 60)')
    
    args = parser.parse_args()
    
    print(f"Starting TC275 Safety Monitoring System Tests")
    print(f"Test mode: {args.test}")
    print(f"Duration: {args.duration}s")
    print()
    
    if args.test == 'all':
        success = run_all_tests()
    elif args.test == 'basic':
        success = test_basic_monitoring()
    elif args.test == 'simulation':
        success = test_with_simulation()
    elif args.test == 'analysis':
        success = test_analysis_functionality()
    elif args.test == 'integration':
        success = test_integration()
    else:
        print(f"Unknown test: {args.test}")
        success = False
        
    if success:
        print("\n🎉 Test completed successfully!")
        sys.exit(0)
    else:
        print("\n💥 Test failed!")
        sys.exit(1)


if __name__ == "__main__":
    import sys
    main()