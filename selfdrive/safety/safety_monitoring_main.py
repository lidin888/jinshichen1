#!/usr/bin/env python3
"""
TC275 Safety Monitoring System - Main Integration
Comprehensive safety monitoring and integration for EnhancedOpenpilot
Provides unified interface for safety monitoring, visualization, and analysis
"""

import time
import threading
import signal
import sys
from typing import Optional, Dict, List
from dataclasses import dataclass

import cereal.messaging as messaging
from cereal import log, custom

from selfdrive.safety.tc275_safety_monitor import Tc275SafetyMonitor
from selfdrive.safety.safety_visualization import SafetyVisualizer, SafetyLogger
from selfdrive.safety.safety_analyzer import SafetyAnalyzer


@dataclass
class SafetyMonitoringConfig:
    """Configuration for safety monitoring system"""
    enable_monitoring: bool = True
    enable_visualization: bool = True
    enable_logging: bool = True
    enable_analysis: bool = True
    
    # Monitoring parameters
    monitoring_interval: float = 0.01  # 10ms
    decision_history_size: int = 1000
    health_metrics_window: float = 60.0
    
    # Visualization parameters
    visualization_fps: int = 30
    screen_width: int = 1920
    screen_height: int = 1080
    
    # Logging parameters
    log_file: str = "/data/safety_monitoring.jsonl"
    analysis_window_hours: float = 24.0
    
    # Integration parameters
    publish_to_cereal: bool = True
    enable_callbacks: bool = True
    auto_generate_reports: bool = True
    report_interval_hours: float = 1.0


class SafetyMonitoringSystem:
    """
    Main safety monitoring system integration
    Coordinates TC275 safety monitoring, visualization, analysis, and reporting
    """
    
    def __init__(self, config: Optional[SafetyMonitoringConfig] = None):
        self.config = config or SafetyMonitoringConfig()
        
        # System components
        self.safety_monitor: Optional[Tc275SafetyMonitor] = None
        self.visualizer: Optional[SafetyVisualizer] = None
        self.logger: Optional[SafetyLogger] = None
        self.analyzer: Optional[SafetyAnalyzer] = None
        
        # System state
        self.running = False
        self.system_threads = []
        self.shutdown_event = threading.Event()
        
        # Messaging
        self.safety_pub_sock = None
        self.health_pub_sock = None
        self.analysis_pub_sock = None
        
        # Report generation
        self.last_report_time = 0.0
        self.report_thread = None
        
        # Statistics
        self.start_time = time.time()
        self.total_decisions_processed = 0
        self.total_alerts_generated = 0
        self.system_uptime = 0.0
        
    def initialize_system(self):
        """Initialize the safety monitoring system"""
        print("Initializing TC275 Safety Monitoring System...")
        
        try:
            # Initialize safety monitor
            if self.config.enable_monitoring:
                self.safety_monitor = Tc275SafetyMonitor(
                    monitoring_interval=self.config.monitoring_interval,
                    decision_history_size=self.config.decision_history_size,
                    health_metrics_window=self.config.health_metrics_window
                )
                
                # Connect callbacks
                if self.config.enable_callbacks:
                    self.safety_monitor.add_status_callback(self._on_safety_status_change)
                    self.safety_monitor.add_decision_callback(self._on_safety_decision)
                    self.safety_monitor.add_health_callback(self._on_health_update)
                    self.safety_monitor.add_alert_callback(self._on_safety_alert)
                    
            # Initialize visualizer
            if self.config.enable_visualization:
                self.visualizer = SafetyVisualizer()
                
            # Initialize logger
            if self.config.enable_logging:
                self.logger = SafetyLogger(self.config.log_file)
                
            # Initialize analyzer
            if self.config.enable_analysis:
                self.analyzer = SafetyAnalyzer(self.config.analysis_window_hours)
                
            # Initialize messaging
            if self.config.publish_to_cereal:
                self._initialize_messaging()
                
            print("Safety monitoring system initialized successfully")
            return True
            
        except Exception as e:
            print(f"Error initializing safety monitoring system: {e}")
            return False
            
    def _initialize_messaging(self):
        """Initialize cereal messaging"""
        try:
            self.safety_pub_sock = messaging.pub_sock('safetyMonitoring')
            self.health_pub_sock = messaging.pub_sock('safetyHealth')
            self.analysis_pub_sock = messaging.pub_sock('safetyAnalysis')
            print("Safety monitoring messaging initialized")
        except Exception as e:
            print(f"Warning: Could not initialize safety messaging: {e}")
            self.safety_pub_sock = None
            self.health_pub_sock = None
            self.analysis_pub_sock = None
            
    def start_system(self):
        """Start the safety monitoring system"""
        if not self.initialize_system():
            print("Failed to initialize safety monitoring system")
            return False
            
        print("Starting TC275 Safety Monitoring System...")
        
        try:
            self.running = True
            
            # Start safety monitor
            if self.safety_monitor:
                self.safety_monitor.start_monitoring()
                
            # Start visualization
            if self.visualizer and self.safety_monitor:
                self.visualizer.start_visualization(self.safety_monitor)
                
            # Start report generation thread
            if self.config.auto_generate_reports:
                self.report_thread = threading.Thread(target=self._report_generation_loop, daemon=True)
                self.report_thread.start()
                self.system_threads.append(self.report_thread)
                
            # Setup signal handlers
            signal.signal(signal.SIGINT, self._signal_handler)
            signal.signal(signal.SIGTERM, self._signal_handler)
            
            self.start_time = time.time()
            print("Safety monitoring system started successfully")
            
            return True
            
        except Exception as e:
            print(f"Error starting safety monitoring system: {e}")
            self.stop_system()
            return False
            
    def stop_system(self):
        """Stop the safety monitoring system"""
        print("Stopping TC275 Safety Monitoring System...")
        
        self.running = False
        self.shutdown_event.set()
        
        # Stop components
        if self.visualizer:
            self.visualizer.stop_visualization()
            
        if self.safety_monitor:
            self.safety_monitor.stop_monitoring()
            
        # Wait for threads
        for thread in self.system_threads:
            if thread.is_alive():
                thread.join(timeout=2.0)
                
        # Close messaging
        if self.safety_pub_sock:
            self.safety_pub_sock.close()
        if self.health_pub_sock:
            self.health_pub_sock.close()
        if self.analysis_pub_sock:
            self.analysis_pub_sock.close()
            
        # Generate final report
        if self.analyzer and self.safety_monitor:
            self._generate_final_report()
            
        print("Safety monitoring system stopped")
        
    def _signal_handler(self, signum, frame):
        """Handle shutdown signals"""
        print(f"\nReceived signal {signum}, shutting down safety monitoring system...")
        self.stop_system()
        sys.exit(0)
        
    def _on_safety_status_change(self, status, asil_level):
        """Handle safety status changes"""
        if self.logger:
            self.logger.log_safety_status_change(status, asil_level)
            
        self._publish_safety_status(status, asil_level)
        
    def _on_safety_decision(self, decision):
        """Handle safety decisions"""
        self.total_decisions_processed += 1
        
        if self.logger:
            self.logger.log_safety_decision(decision)
            
        self._publish_safety_decision(decision)
        
    def _on_health_update(self, health_metrics):
        """Handle health updates"""
        self._publish_health_status(health_metrics)
        
    def _on_safety_alert(self, alert_type: str, alerts: List[str]):
        """Handle safety alerts"""
        self.total_alerts_generated += 1
        
        if self.logger:
            self.logger.log_health_alert(alert_type, alerts)
            
        print(f"SAFETY ALERT ({alert_type}): {', '.join(alerts)}")
        
    def _publish_safety_status(self, status, asil_level):
        """Publish safety status via cereal"""
        if not self.safety_pub_sock:
            return
            
        try:
            msg = messaging.new_message('safetyMonitoring')
            msg.valid = True
            msg.logMonoTime = messaging.log_now()
            
            msg.safetyMonitoring.status = status.value
            msg.safetyMonitoring.asilLevel = asil_level.value
            msg.safetyMonitoring.timestamp = time.time()
            
            self.safety_pub_sock.send(msg.to_bytes())
        except Exception as e:
            print(f"Error publishing safety status: {e}")
            
    def _publish_safety_decision(self, decision):
        """Publish safety decision via cereal"""
        if not self.safety_pub_sock:
            return
            
        try:
            msg = messaging.new_message('safetyMonitoring')
            msg.valid = True
            msg.logMonoTime = messaging.log_now()
            
            decision_data = msg.safetyMonitoring.decisions.add()
            decision_data.type = decision.decision_type
            decision_data.reason = decision.reason
            decision_data.severity = decision.severity
            decision_data.timestamp = decision.timestamp
            decision_data.latencyMs = decision.response_time_ms
            
            self.safety_pub_sock.send(msg.to_bytes())
        except Exception as e:
            print(f"Error publishing safety decision: {e}")
            
    def _publish_health_status(self, health_metrics):
        """Publish health status via cereal"""
        if not self.health_pub_sock:
            return
            
        try:
            msg = messaging.new_message('safetyHealth')
            msg.valid = True
            msg.logMonoTime = messaging.log_now()
            
            msg.safetyHealth.cpuUtilization = health_metrics.cpu_utilization
            msg.safetyHealth.memoryUsage = health_metrics.memory_usage_percent
            msg.safetyHealth.temperature = health_metrics.temperature_celsius
            msg.safetyHealth.voltage = health_metrics.voltage_mv
            msg.safetyHealth.communicationErrors = health_metrics.communication_errors
            msg.safetyHealth.lastHeartbeat = health_metrics.last_heartbeat
            msg.safetyHealth.uptime = health_metrics.uptime_seconds
            
            self.health_pub_sock.send(msg.to_bytes())
        except Exception as e:
            print(f"Error publishing health status: {e}")
            
    def _report_generation_loop(self):
        """Background thread for report generation"""
        while self.running and not self.shutdown_event.is_set():
            try:
                current_time = time.time()
                
                # Check if it's time for a report
                if current_time - self.last_report_time >= self.config.report_interval_hours * 3600:
                    self._generate_periodic_report()
                    self.last_report_time = current_time
                    
                # Sleep for a minute between checks
                self.shutdown_event.wait(60)
                
            except Exception as e:
                print(f"Error in report generation loop: {e}")
                time.sleep(60)
                
    def _generate_periodic_report(self):
        """Generate periodic safety report"""
        if not self.analyzer or not self.safety_monitor:
            return
            
        try:
            print("Generating periodic safety report...")
            
            # Perform analysis
            analysis_result = self.analyzer.analyze_safety_system(self.safety_monitor)
            
            # Generate report
            report = self.analyzer.generate_safety_report(analysis_result)
            
            # Save report
            report_time = time.strftime("%Y%m%d_%H%M%S")
            report_file = f"/data/safety_report_{report_time}.txt"
            
            with open(report_file, 'w') as f:
                f.write(report)
                
            print(f"Safety report saved to {report_file}")
            
            # Publish analysis results
            if self.analysis_pub_sock:
                self._publish_analysis_results(analysis_result)
                
        except Exception as e:
            print(f"Error generating periodic report: {e}")
            
    def _publish_analysis_results(self, analysis_result):
        """Publish analysis results via cereal"""
        if not self.analysis_pub_sock:
            return
            
        try:
            msg = messaging.new_message('safetyAnalysis')
            msg.valid = True
            msg.logMonoTime = messaging.log_now()
            
            analysis_data = msg.safetyAnalysis
            analysis_data.overallAssessment = analysis_result.overall_assessment
            analysis_data.safetyResponseScore = analysis_result.safety_response_score
            analysis_data.confidenceLevel = analysis_result.confidence_level
            analysis_data.healthStatus = analysis_result.health_status
            analysis_data.totalDecisions = analysis_result.total_decisions
            analysis_data.avgLatency = analysis_result.avg_decision_latency_ms
            
            # Add critical issues
            for issue in analysis_result.critical_issues:
                issue_data = analysis_data.criticalIssues.add()
                issue_data.description = issue
                
            self.analysis_pub_sock.send(msg.to_bytes())
        except Exception as e:
            print(f"Error publishing analysis results: {e}")
            
    def _generate_final_report(self):
        """Generate final system report"""
        try:
            print("Generating final safety monitoring report...")
            
            # Calculate system statistics
            self.system_uptime = time.time() - self.start_time
            
            # Generate summary
            summary = {
                'system_uptime_seconds': self.system_uptime,
                'total_decisions_processed': self.total_decisions_processed,
                'total_alerts_generated': self.total_alerts_generated,
                'monitoring_active': self.running,
                'final_status': 'SHUTDOWN' if not self.running else 'OPERATIONAL'
            }
            
            # Save summary
            summary_file = "/data/safety_monitoring_summary.json"
            with open(summary_file, 'w') as f:
                json.dump(summary, f, indent=2)
                
            print(f"Final summary saved to {summary_file}")
            
            # Generate final analysis if possible
            if self.analyzer and self.safety_monitor:
                analysis_result = self.analyzer.analyze_safety_system(self.safety_monitor)
                report = self.analyzer.generate_safety_report(analysis_result)
                
                final_report_file = "/data/final_safety_report.txt"
                with open(final_report_file, 'w') as f:
                    f.write("FINAL SAFETY MONITORING REPORT\n")
                    f.write("=" * 50 + "\n")
                    f.write(f"System Uptime: {self.system_uptime:.1f} seconds\n")
                    f.write(f"Total Decisions: {self.total_decisions_processed}\n")
                    f.write(f"Total Alerts: {self.total_alerts_generated}\n\n")
                    f.write(report)
                    
                print(f"Final report saved to {final_report_file}")
                
        except Exception as e:
            print(f"Error generating final report: {e}")
            
    def get_system_status(self) -> Dict:
        """Get current system status"""
        current_time = time.time()
        
        return {
            'running': self.running,
            'uptime_seconds': current_time - self.start_time if self.running else self.system_uptime,
            'total_decisions_processed': self.total_decisions_processed,
            'total_alerts_generated': self.total_alerts_generated,
            'monitor_initialized': self.safety_monitor is not None,
            'visualizer_initialized': self.visualizer is not None,
            'logger_initialized': self.logger is not None,
            'analyzer_initialized': self.analyzer is not None,
            'messaging_initialized': self.safety_pub_sock is not None
        }
        
    def get_safety_status(self) -> Dict:
        """Get current safety status from monitor"""
        if not self.safety_monitor:
            return {'status': 'NOT_INITIALIZED'}
            
        try:
            status, asil = self.safety_monitor.get_current_status()
            health = self.safety_monitor.get_health_summary()
            metrics = self.safety_monitor.get_safety_metrics()
            
            return {
                'safety_status': status.name,
                'asil_level': asil.name,
                'health': health,
                'metrics': metrics
            }
        except Exception as e:
            return {'status': 'ERROR', 'error': str(e)}


def main():
    """Main function for standalone safety monitoring system"""
    import argparse
    
    parser = argparse.ArgumentParser(description='TC275 Safety Monitoring System')
    parser.add_argument('--no-visualization', action='store_true', 
                       help='Disable visualization')
    parser.add_argument('--no-logging', action='store_true',
                       help='Disable logging')
    parser.add_argument('--no-analysis', action='store_true',
                       help='Disable analysis')
    parser.add_argument('--monitoring-interval', type=float, default=0.01,
                       help='Monitoring interval in seconds (default: 0.01)')
    parser.add_argument('--report-interval', type=float, default=1.0,
                       help='Report interval in hours (default: 1.0)')
    parser.add_argument('--analysis-window', type=float, default=24.0,
                       help='Analysis window in hours (default: 24.0)')
    
    args = parser.parse_args()
    
    # Create configuration
    config = SafetyMonitoringConfig(
        enable_visualization=not args.no_visualization,
        enable_logging=not args.no_logging,
        enable_analysis=not args.no_analysis,
        monitoring_interval=args.monitoring_interval,
        report_interval_hours=args.report_interval,
        analysis_window_hours=args.analysis_window
    )
    
    # Create and start system
    safety_system = SafetyMonitoringSystem(config)
    
    try:
        if safety_system.start_system():
            print("TC275 Safety Monitoring System is running. Press Ctrl+C to stop.")
            
            # Keep running
            while True:
                time.sleep(10)
                
                # Print status periodically
                status = safety_system.get_system_status()
                safety_status = safety_system.get_safety_status()
                
                print(f"\n--- Safety System Status ---")
                print(f"Uptime: {status['uptime_seconds']:.1f}s")
                print(f"Decisions Processed: {status['total_decisions_processed']}")
                print(f"Alerts Generated: {status['total_alerts_generated']}")
                
                if 'safety_status' in safety_status:
                    print(f"Safety Status: {safety_status['safety_status']}")
                    print(f"ASIL Level: {safety_status['asil_level']}")
                    
        else:
            print("Failed to start safety monitoring system")
            sys.exit(1)
            
    except KeyboardInterrupt:
        print("\nShutting down safety monitoring system...")
    finally:
        safety_system.stop_system()
        sys.exit(0)


if __name__ == "__main__":
    main()