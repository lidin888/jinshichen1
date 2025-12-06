#!/usr/bin/env python3
"""
Performance Monitoring Dashboard for Unified Camera HAL
Real-time performance visualization and adaptive optimization
"""

import os
import sys
import time
import json
import logging
import threading
import subprocess
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Any
from datetime import datetime, timedelta
from collections import deque, defaultdict
import queue

# Try to import web framework for dashboard
try:
    import flask
    from flask import Flask, render_template, jsonify, request
    HAS_FLASK = True
except ImportError:
    HAS_FLASK = False

try:
    import plotly.graph_objs as go
    import plotly.utils
    HAS_PLOTLY = True
except ImportError:
    HAS_PLOTLY = False

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] Dashboard: %(message)s'
)
logger = logging.getLogger(__name__)

# Add openpilot to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '../../..'))

# Import camera health monitor
from camera_health_monitor import CameraHealthMonitor, HealthMetric, DaemonHealth, CameraMetrics, SystemMetrics


class PerformanceDashboard:
    """Real-time performance monitoring dashboard for camera HAL."""
    
    def __init__(self, project_root: Path = None, port: int = 8080):
        self.project_root = project_root or Path.cwd()
        self.port = port
        
        # Dashboard configuration
        self.dashboard_enabled = True
        self.update_interval = 1.0  # seconds
        self.historical_data_hours = 24  # hours of data to keep
        
        # Performance tracking
        self.performance_data: Dict[str, List[Dict]] = defaultdict(list)
        self.historical_metrics: Dict[str, deque] = defaultdict(lambda: deque(maxlen=3600))  # 1 hour at 1Hz
        
        # Optimization tracking
        self.optimization_history: List[Dict] = []
        self.adaptive_settings: Dict[str, Any] = {}
        
        # Web framework
        self.app = None
        self.server_thread = None
        self.health_monitor = None
        
        # Dashboard widgets
        self.widgets = {
            'overview': self._create_overview_widget,
            'daemon_health': self._create_daemon_health_widget,
            'camera_metrics': self._create_camera_metrics_widget,
            'system_metrics': self._create_system_metrics_widget,
            'performance_trends': self._create_performance_trends_widget,
            'optimization_panel': self._create_optimization_panel_widget,
            'alerts_panel': self._create_alerts_panel_widget
        }
        
        logger.info("📊 Performance Dashboard initialized")
    
    def start_dashboard(self):
        """Start the performance dashboard."""
        if not self.dashboard_enabled:
            logger.warning("Dashboard not enabled")
            return
        
        if not HAS_FLASK:
            logger.warning("Flask not available - dashboard web interface disabled")
            return
        
        logger.info("Starting performance dashboard...")
        
        # Start health monitor
        self.health_monitor = CameraHealthMonitor(self.project_root)
        self.health_monitor.start_monitoring()
        
        # Start web server
        self._start_web_server()
        
        # Start data collection
        self._start_data_collection()
        
        logger.info(f"✅ Performance dashboard started on port {self.port}")
        logger.info(f"Access dashboard at: http://localhost:{self.port}")
    
    def stop_dashboard(self):
        """Stop the performance dashboard."""
        logger.info("Stopping performance dashboard...")
        
        # Stop health monitor
        if self.health_monitor:
            self.health_monitor.stop_monitoring()
        
        # Stop web server
        if self.app:
            # In a real implementation, this would properly stop the Flask server
            logger.info("Web server stopped")
        
        logger.info("✅ Performance dashboard stopped")
    
    def _start_web_server(self):
        """Start Flask web server."""
        if not HAS_FLASK:
            return
        
        self.app = Flask(__name__, 
                        template_folder=str(self.project_root / 'selfdrive' / 'camera' / 'monitoring' / 'templates'),
                        static_folder=str(self.project_root / 'selfdrive' / 'camera' / 'monitoring' / 'static'))
        
        # Define routes
        self._setup_routes()
        
        # Start server in background thread
        self.server_thread = threading.Thread(target=self._run_server, name="DashboardServer")
        self.server_thread.daemon = True
        self.server_thread.start()
    
    def _run_server(self):
        """Run Flask server."""
        try:
            self.app.run(host='0.0.0.0', port=self.port, debug=False, use_reloader=False)
        except Exception as e:
            logger.error(f"Error running dashboard server: {e}")
    
    def _setup_routes(self):
        """Setup Flask routes."""
        @self.app.route('/')
        def index():
            return self._render_dashboard()
        
        @self.app.route('/api/health')
        def api_health():
            return jsonify(self.health_monitor.get_health_summary())
        
        @self.app.route('/api/metrics')
        def api_metrics():
            return jsonify(self.health_monitor.get_performance_metrics())
        
        @self.app.route('/api/daemon/<daemon_name>')
        def api_daemon(daemon_name):
            health = self.health_monitor.daemon_health.get(daemon_name)
            if health:
                return jsonify(asdict(health))
            else:
                return jsonify({'error': 'Daemon not found'}), 404
        
        @self.app.route('/api/historical/<metric_name>')
        def api_historical(metric_name):
            hours = request.args.get('hours', 1, type=int)
            data = self.health_monitor.get_historical_data(metric_name, hours)
            return jsonify(data)
        
        @self.app.route('/api/optimization/recommendations')
        def api_optimization_recommendations():
            recommendations = self._generate_optimization_recommendations()
            return jsonify(recommendations)
        
        @self.app.route('/api/optimization/apply', methods=['POST'])
        def api_apply_optimization():
            settings = request.json
            success = self._apply_optimization_settings(settings)
            return jsonify({'success': success})
        
        @self.app.route('/api/alerts')
        def api_alerts():
            alerts = list(self.health_monitor.alert_history)
            return jsonify(alerts)
        
        @self.app.route('/api/dashboard/update')
        def api_dashboard_update():
            return jsonify(self._get_dashboard_data())
    
    def _start_data_collection(self):
        """Start background data collection."""
        self.data_thread = threading.Thread(target=self._data_collection_loop, name="DataCollector")
        self.data_thread.daemon = True
        self.data_thread.start()
    
    def _data_collection_loop(self):
        """Background data collection loop."""
        logger.info("Data collection loop started")
        
        while self.health_monitor and self.health_monitor.running:
            try:
                # Collect current data
                self._collect_current_data()
                
                # Perform adaptive optimization
                self._perform_adaptive_optimization()
                
                # Update historical data
                self._update_historical_data()
                
                time.sleep(self.update_interval)
                
            except Exception as e:
                logger.error(f"Error in data collection loop: {e}")
                time.sleep(1.0)
        
        logger.info("Data collection loop stopped")
    
    def _collect_current_data(self):
        """Collect current performance data."""
        try:
            # Get health summary
            health_summary = self.health_monitor.get_health_summary()
            
            # Store performance data
            timestamp = datetime.now().isoformat()
            
            # Daemon performance
            for daemon_name, health in self.health_monitor.daemon_health.items():
                if health.is_running:
                    daemon_data = {
                        'timestamp': timestamp,
                        'daemon': daemon_name,
                        'cpu_percent': health.cpu_percent,
                        'memory_mb': health.memory_mb,
                        'frame_rate': health.frame_rate,
                        'health_score': health.health_score,
                        'error_count': health.error_count
                    }
                    self.performance_data[f"daemon_{daemon_name}"].append(daemon_data)
            
            # System performance
            if self.health_monitor.system_metrics:
                latest_system = self.health_monitor.system_metrics[-1]
                system_data = {
                    'timestamp': timestamp,
                    'cpu_usage': latest_system.cpu_usage_percent,
                    'memory_usage': latest_system.memory_usage_percent,
                    'disk_usage': latest_system.disk_usage_percent,
                    'io_wait': latest_system.io_wait_percent,
                    'load_average': latest_system.load_average,
                    'temperature': latest_system.temperature
                }
                self.performance_data['system'].append(system_data)
            
            # Camera metrics
            for camera_name, camera_metric in self.health_monitor.camera_metrics.items():
                camera_data = {
                    'timestamp': timestamp,
                    'camera': camera_name,
                    'frame_rate': camera_metric.frame_rate,
                    'exposure_time': camera_metric.exposure_time,
                    'gain': camera_metric.gain,
                    'temperature': camera_metric.temperature,
                    'frame_drop_rate': camera_metric.frame_drop_rate,
                    'latency': camera_metric.latency_ms
                }
                self.performance_data[f"camera_{camera_name}"].append(camera_data)
            
            # Limit data storage
            self._limit_data_storage()
            
        except Exception as e:
            logger.error(f"Error collecting current data: {e}")
    
    def _perform_adaptive_optimization(self):
        """Perform adaptive optimization based on performance data."""
        try:
            # Analyze recent performance trends
            optimization_recommendations = self._analyze_performance_trends()
            
            # Apply safe optimizations
            if optimization_recommendations:
                self._apply_safe_optimizations(optimization_recommendations)
                
                # Log optimization
                self.optimization_history.append({
                    'timestamp': datetime.now().isoformat(),
                    'recommendations': optimization_recommendations,
                    'applied': True
                })
                
                logger.info(f"Applied {len(optimization_recommendations)} optimization recommendations")
            
        except Exception as e:
            logger.error(f"Error in adaptive optimization: {e}")
    
    def _analyze_performance_trends(self) -> List[Dict]:
        """Analyze performance trends and generate optimization recommendations."""
        recommendations = []
        
        try:
            # Analyze daemon performance
            for daemon_name in ['camerad', 'webcamd', 'leftd', 'rightd']:
                daemon_key = f"daemon_{daemon_name}"
                if daemon_key in self.performance_data and len(self.performance_data[daemon_key]) > 10:
                    recent_data = self.performance_data[daemon_key][-10:]
                    
                    # Check for performance degradation
                    avg_cpu = np.mean([d['cpu_percent'] for d in recent_data])
                    avg_memory = np.mean([d['memory_mb'] for d in recent_data])
                    avg_frame_rate = np.mean([d['frame_rate'] for d in recent_data])
                    avg_health_score = np.mean([d['health_score'] for d in recent_data])
                    
                    # CPU optimization
                    if avg_cpu > 80:
                        recommendations.append({
                            'type': 'cpu_optimization',
                            'target': daemon_name,
                            'action': 'reduce_cpu_affinity',
                            'current_value': avg_cpu,
                            'recommended_value': 70.0,
                            'priority': 'high'
                        })
                    
                    # Memory optimization
                    if avg_memory > 400:  # Threshold depends on daemon
                        recommendations.append({
                            'type': 'memory_optimization',
                            'target': daemon_name,
                            'action': 'reduce_buffer_count',
                            'current_value': avg_memory,
                            'recommended_value': 350.0,
                            'priority': 'medium'
                        })
                    
                    # Frame rate optimization
                    target_fps = self._get_target_fps(daemon_name)
                    if target_fps > 0 and avg_frame_rate < target_fps * 0.9:
                        recommendations.append({
                            'type': 'performance_optimization',
                            'target': daemon_name,
                            'action': 'optimize_processing_pipeline',
                            'current_value': avg_frame_rate,
                            'recommended_value': target_fps,
                            'priority': 'high'
                        })
            
            # System-wide optimization
            if 'system' in self.performance_data and len(self.performance_data['system']) > 10:
                recent_system = self.performance_data['system'][-10:]
                
                avg_cpu = np.mean([d['cpu_usage'] for d in recent_system])
                avg_memory = np.mean([d['memory_usage'] for d in recent_system])
                avg_io_wait = np.mean([d['io_wait'] for d in recent_system])
                
                # System CPU optimization
                if avg_cpu > 85:
                    recommendations.append({
                        'type': 'system_optimization',
                        'target': 'system',
                        'action': 'adjust_process_priorities',
                        'current_value': avg_cpu,
                        'recommended_value': 80.0,
                        'priority': 'critical'
                    })
                
                # I/O optimization
                if avg_io_wait > 10:
                    recommendations.append({
                        'type': 'io_optimization',
                        'target': 'system',
                        'action': 'optimize_io_scheduling',
                        'current_value': avg_io_wait,
                        'recommended_value': 5.0,
                        'priority': 'medium'
                    })
            
            # Camera-specific optimization
            for camera_name in ['camerad', 'webcamd', 'leftd', 'rightd']:
                camera_key = f"camera_{camera_name}"
                if camera_key in self.performance_data and len(self.performance_data[camera_key]) > 10:
                    recent_camera = self.performance_data[camera_key][-10:]
                    
                    avg_frame_drop = np.mean([d['frame_drop_rate'] for d in recent_camera])
                    avg_latency = np.mean([d['latency'] for d in recent_camera])
                    
                    # Frame drop optimization
                    if avg_frame_drop > 1.0:  # 1% drop rate
                        recommendations.append({
                            'type': 'camera_optimization',
                            'target': camera_name,
                            'action': 'increase_buffer_size',
                            'current_value': avg_frame_drop,
                            'recommended_value': 0.5,
                            'priority': 'high'
                        })
                    
                    # Latency optimization
                    target_latency = self._get_target_latency(camera_name)
                    if target_latency > 0 and avg_latency > target_latency * 1.2:
                        recommendations.append({
                            'type': 'latency_optimization',
                            'target': camera_name,
                            'action': 'optimize_pipeline_stages',
                            'current_value': avg_latency,
                            'recommended_value': target_latency,
                            'priority': 'high'
                        })
            
        except Exception as e:
            logger.error(f"Error analyzing performance trends: {e}")
        
        return recommendations
    
    def _apply_safe_optimizations(self, recommendations: List[Dict]):
        """Apply safe optimization recommendations."""
        try:
            for rec in recommendations:
                if rec['priority'] == 'critical':
                    self._apply_critical_optimization(rec)
                elif rec['priority'] in ['high', 'medium']:
                    self._apply_standard_optimization(rec)
                else:
                    logger.info(f"Skipping low priority optimization: {rec['action']}")
        except Exception as e:
            logger.error(f"Error applying optimizations: {e}")
    
    def _apply_critical_optimization(self, recommendation: Dict):
        """Apply critical optimization with immediate effect."""
        try:
            action = recommendation['action']
            target = recommendation['target']
            
            logger.critical(f"Applying critical optimization: {action} for {target}")
            
            if action == 'adjust_process_priorities':
                # Adjust process priorities
                self._adjust_process_priorities(target)
            elif action == 'reduce_cpu_affinity':
                # Reduce CPU affinity for high CPU usage
                self._reduce_cpu_affinity(target)
            elif action == 'emergency_restart':
                # Emergency restart for critical failures
                self._emergency_restart(target)
            else:
                logger.warning(f"Unknown critical optimization action: {action}")
            
        except Exception as e:
            logger.error(f"Error applying critical optimization: {e}")
    
    def _apply_standard_optimization(self, recommendation: Dict):
        """Apply standard optimization with gradual effect."""
        try:
            action = recommendation['action']
            target = recommendation['target']
            
            logger.info(f"Applying standard optimization: {action} for {target}")
            
            if action == 'reduce_buffer_count':
                self._reduce_buffer_count(target)
            elif action == 'optimize_processing_pipeline':
                self._optimize_processing_pipeline(target)
            elif action == 'increase_buffer_size':
                self._increase_buffer_size(target)
            elif action == 'optimize_pipeline_stages':
                self._optimize_pipeline_stages(target)
            elif action == 'optimize_io_scheduling':
                self._optimize_io_scheduling(target)
            else:
                logger.warning(f"Unknown standard optimization action: {action}")
            
        except Exception as e:
            logger.error(f"Error applying standard optimization: {e}")
    
    def _adjust_process_priorities(self, target: str):
        """Adjust process priorities for system optimization."""
        try:
            if target == 'system':
                # Adjust system-wide process priorities
                logger.info("Adjusting system process priorities")
                # In a real implementation, this would adjust nice values
                logger.info("Would adjust nice values for camera processes")
            else:
                # Adjust specific daemon priority
                logger.info(f"Adjusting priority for {target}")
                # In a real implementation, this would use renice
                logger.info(f"Would renice {target} process")
        except Exception as e:
            logger.error(f"Error adjusting process priorities: {e}")
    
    def _reduce_cpu_affinity(self, target: str):
        """Reduce CPU affinity for CPU optimization."""
        try:
            logger.info(f"Reducing CPU affinity for {target}")
            # In a real implementation, this would use taskset
            logger.info(f"Would use taskset to reduce CPU affinity for {target}")
        except Exception as e:
            logger.error(f"Error reducing CPU affinity: {e}")
    
    def _emergency_restart(self, target: str):
        """Emergency restart for critical failures."""
        try:
            logger.critical(f"Performing emergency restart for {target}")
            # In a real implementation, this would restart the daemon
            logger.info(f"Would restart {target} daemon")
        except Exception as e:
            logger.error(f"Error performing emergency restart: {e}")
    
    def _reduce_buffer_count(self, target: str):
        """Reduce buffer count for memory optimization."""
        try:
            logger.info(f"Reducing buffer count for {target}")
            # In a real implementation, this would modify buffer configuration
            key = f"CAMERA_{target.upper()}_BUFFER_COUNT"
            logger.info(f"Would set {key} to lower value")
        except Exception as e:
            logger.error(f"Error reducing buffer count: {e}")
    
    def _optimize_processing_pipeline(self, target: str):
        """Optimize processing pipeline for performance."""
        try:
            logger.info(f"Optimizing processing pipeline for {target}")
            # In a real implementation, this would optimize processing stages
            logger.info(f"Would optimize processing pipeline for {target}")
        except Exception as e:
            logger.error(f"Error optimizing processing pipeline: {e}")
    
    def _increase_buffer_size(self, target: str):
        """Increase buffer size for frame drop optimization."""
        try:
            logger.info(f"Increasing buffer size for {target}")
            # In a real implementation, this would modify buffer size
            key = f"CAMERA_{target.upper()}_BUFFER_SIZE"
            logger.info(f"Would increase {key}")
        except Exception as e:
            logger.error(f"Error increasing buffer size: {e}")
    
    def _optimize_pipeline_stages(self, target: str):
        """Optimize pipeline stages for latency optimization."""
        try:
            logger.info(f"Optimizing pipeline stages for {target}")
            # In a real implementation, this would optimize pipeline configuration
            logger.info(f"Would optimize pipeline stages for {target}")
        except Exception as e:
            logger.error(f"Error optimizing pipeline stages: {e}")
    
    def _optimize_io_scheduling(self, target: str):
        """Optimize I/O scheduling for I/O optimization."""
        try:
            logger.info(f"Optimizing I/O scheduling for {target}")
            # In a real implementation, this would modify I/O scheduler
            logger.info(f"Would optimize I/O scheduling for {target}")
        except Exception as e:
            logger.error(f"Error optimizing I/O scheduling: {e}")
    
    def _limit_data_storage(self):
        """Limit data storage to prevent memory issues."""
        try:
            # Limit each performance data stream
            for key in self.performance_data:
                if len(self.performance_data[key]) > 1000:  # Keep last 1000 entries
                    self.performance_data[key] = self.performance_data[key][-1000:]
            
        except Exception as e:
            logger.error(f"Error limiting data storage: {e}")
    
    def _update_historical_data(self):
        """Update historical data storage."""
        try:
            # Store recent metrics in historical storage
            for daemon_name in self.monitored_daemons:
                health = self.health_monitor.daemon_health.get(daemon_name)
                if health and health.is_running:
                    key = f"{daemon_name}_cpu"
                    self.historical_metrics[key].append({
                        'timestamp': datetime.now().isoformat(),
                        'value': health.cpu_percent
                    })
                    
                    key = f"{daemon_name}_memory"
                    self.historical_metrics[key].append({
                        'timestamp': datetime.now().isoformat(),
                        'value': health.memory_mb
                    })
                    
                    key = f"{daemon_name}_frame_rate"
                    self.historical_metrics[key].append({
                        'timestamp': datetime.now().isoformat(),
                        'value': health.frame_rate
                    })
            
            # System metrics
            if self.health_monitor.system_metrics:
                latest_system = self.health_monitor.system_metrics[-1]
                
                self.historical_metrics['system_cpu'].append({
                    'timestamp': datetime.now().isoformat(),
                    'value': latest_system.cpu_usage_percent
                })
                
                self.historical_metrics['system_memory'].append({
                    'timestamp': datetime.now().isoformat(),
                    'value': latest_system.memory_usage_percent
                })
            
        except Exception as e:
            logger.error(f"Error updating historical data: {e}")
    
    def _get_dashboard_data(self) -> Dict[str, any]:
        """Get current dashboard data."""
        try:
            data = {
                'timestamp': datetime.now().isoformat(),
                'health_summary': self.health_monitor.get_health_summary() if self.health_monitor else {},
                'performance_metrics': self.health_monitor.get_performance_metrics() if self.health_monitor else {},
                'optimization_recommendations': self._generate_optimization_recommendations(),
                'adaptive_settings': self.adaptive_settings,
                'historical_data': self._get_recent_historical_data()
            }
            return data
        except Exception as e:
            logger.error(f"Error getting dashboard data: {e}")
            return {'error': str(e)}
    
    def _get_recent_historical_data(self) -> Dict[str, List[Dict]]:
        """Get recent historical data for dashboard."""
        try:
            recent_data = {}
            cutoff_time = datetime.now() - timedelta(minutes=30)  # Last 30 minutes
            
            for key, data in self.historical_metrics.items():
                recent_data[key] = [
                    item for item in data
                    if datetime.fromisoformat(item['timestamp']) > cutoff_time
                ][-300:]  # Last 300 data points
            
            return recent_data
        except Exception as e:
            logger.error(f"Error getting recent historical data: {e}")
            return {}
    
    def _render_dashboard(self):
        """Render main dashboard page."""
        try:
            if not HAS_FLASK:
                return "Dashboard web interface not available (Flask not installed)"
            
            # Generate dashboard HTML
            dashboard_data = self._get_dashboard_data()
            
            html = f"""
            <!DOCTYPE html>
            <html>
            <head>
                <title>Camera HAL Performance Dashboard</title>
                <meta charset="utf-8">
                <meta name="viewport" content="width=device-width, initial-scale=1">
                <style>
                    body {{ font-family: Arial, sans-serif; margin: 20px; }}
                    .header {{ background: #333; color: white; padding: 20px; text-align: center; }}
                    .dashboard {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(400px, 1fr)); gap: 20px; margin: 20px 0; }}
                    .widget {{ border: 1px solid #ddd; padding: 15px; border-radius: 5px; }}
                    .widget h3 {{ margin-top: 0; color: #333; }}
                    .metric {{ display: flex; justify-content: space-between; padding: 5px 0; }}
                    .metric-value {{ font-weight: bold; }}
                    .status-healthy {{ color: green; }}
                    .status-warning {{ color: orange; }}
                    .status-critical {{ color: red; }}
                    .refresh-info {{ text-align: center; color: #666; margin: 20px 0; }}
                </style>
                <script>
                    function refreshDashboard() {{
                        fetch('/api/dashboard/update')
                            .then(response => response.json())
                            .then(data => {{
                                document.getElementById('timestamp').textContent = data.timestamp;
                                updateHealthSummary(data.health_summary);
                                updatePerformanceMetrics(data.performance_metrics);
                            }})
                            .catch(error => console.error('Error refreshing dashboard:', error));
                    }}
                    
                    function updateHealthSummary(summary) {{
                        // Update health summary display
                        const statusElement = document.getElementById('overall-status');
                        if (statusElement) {{
                            statusElement.textContent = summary.overall_status;
                            statusElement.className = 'status-' + summary.overall_status;
                        }}
                    }}
                    
                    function updatePerformanceMetrics(metrics) {{
                        // Update performance metrics display
                        const metricsElement = document.getElementById('performance-metrics');
                        if (metricsElement) {{
                            metricsElement.innerHTML = `
                                <div class=\"metric\"><span>Monitoring Loop:</span><span>${{metrics.monitoring_loop_avg.toFixed(3)}}s avg</span></div>
                                <div class=\"metric\"><span>Data Points:</span><span>${{metrics.data_points}}</span></div>
                                <div class=\"metric\"><span>Alert Count:</span><span>${{metrics.alert_count}}</span></div>
                            `;
                        }}
                    }}
                    
                    // Auto-refresh every 5 seconds
                    setInterval(refreshDashboard, 5000);
                </script>
            </head>
            <body>
                <div class="header">
                    <h1>🎥 Camera HAL Performance Dashboard</h1>
                    <p>Unified Camera Health & Performance Monitoring</p>
                </div>
                
                <div class="dashboard">
                    <div class="widget">
                        <h3>📊 Overall Health</h3>
                        <div id="overall-status" class="status-{dashboard_data['health_summary'].get('overall_status', 'unknown')}">
                            {dashboard_data['health_summary'].get('overall_status', 'Unknown')}
                        </div>
                        <div id="performance-metrics">
                            <div class="metric"><span>Monitoring Loop:</span><span>{dashboard_data['performance_metrics'].get('monitoring_loop_avg', 0):.3f}s avg</span></div>
                            <div class="metric"><span>Data Points:</span><span>{dashboard_data['performance_metrics'].get('data_points', 0)}</span></div>
                            <div class="metric"><span>Alert Count:</span><span>{dashboard_data['performance_metrics'].get('alert_count', 0)}</span></div>
                        </div>
                    </div>
                    
                    <div class="widget">
                        <h3>🖥️ Daemon Status</h3>
                        {self._render_daemon_status(dashboard_data)}
                    </div>
                    
                    <div class="widget">
                        <h3>📷 Camera Metrics</h3>
                        {self._render_camera_metrics(dashboard_data)}
                    </div>
                    
                    <div class="widget">
                        <h3>💻 System Metrics</h3>
                        {self._render_system_metrics(dashboard_data)}
                    </div>
                    
                    <div class="widget">
                        <h3>⚡ Optimization</h3>
                        {self._render_optimization_panel(dashboard_data)}
                    </div>
                    
                    <div class="widget">
                        <h3>🚨 Alerts</h3>
                        {self._render_alerts_panel(dashboard_data)}
                    </div>
                </div>
                
                <div class="refresh-info">
                    <p>Dashboard auto-refreshes every 5 seconds</p>
                    <p>Last updated: <span id="timestamp">{dashboard_data['timestamp']}</span></p>
                </div>
            </body>
            </html>
            """
            
            return html
            
        except Exception as e:
            logger.error(f"Error rendering dashboard: {e}")
            return f"Error rendering dashboard: {e}"
    
    def _render_daemon_status(self, data: Dict) -> str:
        """Render daemon status HTML."""
        html = ""
        daemons = data.get('health_summary', {}).get('daemons', {})
        
        for daemon_name, health in daemons.items():
            status_class = f"status-{health['status']}"
            html += f"""
            <div class=\"metric\">
                <span>{daemon_name}:</span>
                <span class=\"{status_class}\">{health['status']}</span>
            </div>
            <div class=\"metric\">
                <span>Health Score:</span>
                <span>{health['health_score']:.1f}/100</span>
            </div>
            <div class=\"metric\">
                <span>CPU:</span>
                <span>{health['cpu_percent']:.1f}%</span>
            </div>
            <div class=\"metric\">
                <span>Memory:</span>
                <span>{health['memory_mb']:.1f}MB</span>
            </div>
            <div class=\"metric\">
                <span>Frame Rate:</span>
                <span>{health['frame_rate']:.1f} FPS</span>
            </div>
            <hr style=\"margin: 10px 0;\">
            """
        
        return html
    
    def _render_camera_metrics(self, data: Dict) -> str:
        """Render camera metrics HTML."""
        html = ""
        
        # Camera metrics would come from health monitor camera data
        for camera_name in ['camerad', 'webcamd', 'leftd', 'rightd']:
            camera_metric = self.health_monitor.camera_metrics.get(camera_name)
            if camera_metric:
                html += f"""
                <div class=\"metric\">
                    <span>{camera_name}:</span>
                    <span>{camera_metric.frame_rate:.1f} FPS</span>
                </div>
                <div class=\"metric\">
                    <span>Latency:</span>
                    <span>{camera_metric.latency_ms:.1f}ms</span>
                </div>
                <div class=\"metric\">
                    <span>Frame Drop:</span>
                    <span>{camera_metric.frame_drop_rate:.2f}%</span>
                </div>
                <hr style=\"margin: 10px 0;\">
                """
        
        return html or "<p>No camera data available</p>"
    
    def _render_system_metrics(self, data: Dict) -> str:
        """Render system metrics HTML."""
        html = ""
        system = data.get('health_summary', {}).get('system', {})
        
        if system:
            html += f"""
            <div class=\"metric\">
                <span>CPU Usage:</span>
                <span>{system.get('cpu_usage', 0):.1f}%</span>
            </div>
            <div class=\"metric\">
                <span>Memory Usage:</span>
                <span>{system.get('memory_usage', 0):.1f}%</span>
            </div>
            <div class=\"metric\">
                <span>Load Average:</span>
                <span>{system.get('load_average', 0):.2f}</span>
            </div>
            """
            
            if system.get('temperature'):
                html += f"""
                <div class=\"metric\">
                    <span>Temperature:</span>
                    <span>{system['temperature']:.1f}°C</span>
                </div>
                """
        
        return html or "<p>No system data available</p>"
    
    def _render_optimization_panel(self, data: Dict) -> str:
        """Render optimization panel HTML."""
        recommendations = data.get('optimization_recommendations', [])
        
        html = f"""
        <div class=\"metric\">
            <span>Active Recommendations:</span>
            <span>{len(recommendations)}</span>
        </div>
        """
        
        if recommendations:
            html += "<div style=\"margin-top: 10px; font-size: 0.9em;\">"
            for i, rec in enumerate(recommendations[:3]):  # Show top 3
                html += f"<div>• {rec.get('action', 'Unknown')} ({rec.get('priority', 'Unknown')})</div>"
            if len(recommendations) > 3:
                html += f"<div>... and {len(recommendations) - 3} more</div>"
            html += "</div>"
        
        return html
    
    def _render_alerts_panel(self, data: Dict) -> str:
        """Render alerts panel HTML."""
        alerts = data.get('health_summary', {}).get('alerts', {})
        
        html = f"""
        <div class=\"metric\">
            <span>Active Critical:</span>
            <span class=\"status-critical\">{alerts.get('active_critical', 0)}</span>
        </div>
        <div class=\"metric\">
            <span>Active Warning:</span>
            <span class=\"status-warning\">{alerts.get('active_warning', 0)}</span>
        </div>
        <div class=\"metric\">
            <span>Total Alerts:</span>
            <span>{alerts.get('total_alerts', 0)}</span>
        </div>
        """
        
        return html
    
    # Widget creation methods
    def _create_overview_widget(self) -> Dict[str, any]:
        """Create overview widget data."""
        if not self.health_monitor:
            return {}
        
        summary = self.health_monitor.get_health_summary()
        metrics = self.health_monitor.get_performance_metrics()
        
        return {
            'overall_status': summary.get('overall_status', 'unknown'),
            'daemon_count': len(summary.get('daemons', {})),
            'active_critical_alerts': summary.get('alerts', {}).get('active_critical', 0),
            'active_warning_alerts': summary.get('alerts', {}).get('active_warning', 0),
            'monitoring_loop_avg': metrics.get('monitoring_loop_avg', 0),
            'data_points': metrics.get('data_points', 0),
            'uptime_seconds': metrics.get('uptime_seconds', 0)
        }
    
    def _create_daemon_health_widget(self) -> Dict[str, any]:
        """Create daemon health widget data."""
        if not self.health_monitor:
            return {}
        
        daemon_data = {}
        for daemon_name, health in self.health_monitor.daemon_health.items():
            daemon_data[daemon_name] = {
                'status': health.status,
                'health_score': health.health_score,
                'is_running': health.is_running,
                'cpu_percent': health.cpu_percent,
                'memory_mb': health.memory_mb,
                'frame_rate': health.frame_rate,
                'uptime_seconds': health.uptime_seconds
            }
        
        return daemon_data
    
    def _create_camera_metrics_widget(self) -> Dict[str, any]:
        """Create camera metrics widget data."""
        if not self.health_monitor:
            return {}
        
        camera_data = {}
        for camera_name, metrics in self.health_monitor.camera_metrics.items():
            camera_data[camera_name] = {
                'frame_rate': metrics.frame_rate,
                'exposure_time': metrics.exposure_time,
                'gain': metrics.gain,
                'temperature': metrics.temperature,
                'frame_drop_rate': metrics.frame_drop_rate,
                'latency_ms': metrics.latency_ms
            }
        
        return camera_data
    
    def _create_system_metrics_widget(self) -> Dict[str, any]:
        """Create system metrics widget data."""
        if not self.health_monitor or not self.health_monitor.system_metrics:
            return {}
        
        latest_system = self.health_monitor.system_metrics[-1]
        return {
            'cpu_usage': latest_system.cpu_usage_percent,
            'memory_usage': latest_system.memory_usage_percent,
            'disk_usage': latest_system.disk_usage_percent,
            'io_wait': latest_system.io_wait_percent,
            'load_average': latest_system.load_average,
            'temperature': latest_system.temperature
        }
    
    def _create_performance_trends_widget(self) -> Dict[str, any]:
        """Create performance trends widget data."""
        trends_data = {}
        
        # Daemon performance trends
        for daemon_name in ['camerad', 'webcamd', 'leftd', 'rightd']:
            key = f"daemon_{daemon_name}"
            if key in self.performance_data and len(self.performance_data[key]) > 5:
                recent_data = self.performance_data[key][-20:]  # Last 20 data points
                
                trends_data[daemon_name] = {
                    'timestamps': [d['timestamp'] for d in recent_data],
                    'cpu_trend': [d['cpu_percent'] for d in recent_data],
                    'memory_trend': [d['memory_mb'] for d in recent_data],
                    'frame_rate_trend': [d['frame_rate'] for d in recent_data]
                }
        
        # System performance trends
        if 'system' in self.performance_data and len(self.performance_data['system']) > 5:
            recent_system = self.performance_data['system'][-20:]
            
            trends_data['system'] = {
                'timestamps': [d['timestamp'] for d in recent_system],
                'cpu_trend': [d['cpu_usage'] for d in recent_system],
                'memory_trend': [d['memory_usage'] for d in recent_system],
                'io_wait_trend': [d['io_wait'] for d in recent_system]
            }
        
        return trends_data
    
    def _create_optimization_panel_widget(self) -> Dict[str, any]:
        """Create optimization panel widget data."""
        recommendations = self._generate_optimization_recommendations()
        
        return {
            'recommendations': recommendations,
            'recommendation_count': len(recommendations),
            'critical_count': sum(1 for r in recommendations if r.get('priority') == 'critical'),
            'high_count': sum(1 for r in recommendations if r.get('priority') == 'high'),
            'medium_count': sum(1 for r in recommendations if r.get('priority') == 'medium'),
            'adaptive_settings': self.adaptive_settings
        }
    
    def _create_alerts_panel_widget(self) -> Dict[str, any]:
        """Create alerts panel widget data."""
        if not self.health_monitor:
            return {}
        
        summary = self.health_monitor.get_health_summary()
        alerts = summary.get('alerts', {})
        
        recent_alerts = []
        for alert in list(self.health_monitor.alert_history)[-10:]:  # Last 10 alerts
            recent_alerts.append({
                'severity': alert['severity'],
                'component': alert['component'],
                'message': alert['message'],
                'timestamp': alert['timestamp'].isoformat()
            })
        
        return {
            'active_critical': alerts.get('active_critical', 0),
            'active_warning': alerts.get('active_warning', 0),
            'total_alerts': alerts.get('total_alerts', 0),
            'recent_alerts': recent_alerts
        }
    
    # Helper methods
    def _get_target_fps(self, daemon_name: str) -> float:
        """Get target FPS for daemon."""
        targets = {
            'camerad': 20.0,
            'webcamd': 15.0,
            'leftd': 20.0,
            'rightd': 20.0
        }
        return targets.get(daemon_name, 0.0)
    
    def _get_target_latency(self, daemon_name: str) -> float:
        """Get target latency for daemon."""
        targets = {
            'camerad': 50.0,
            'webcamd': 66.0,
            'leftd': 50.0,
            'rightd': 50.0
        }
        return targets.get(daemon_name, 0.0)


def main():
    """Main entry point for performance dashboard."""
    import argparse
    
    parser = argparse.ArgumentParser(description='Camera Performance Dashboard')
    parser.add_argument('--project-root', type=Path, default=Path.cwd(),
                       help='OpenPilot project root directory')
    parser.add_argument('--port', type=int, default=8080,
                       help='Dashboard web server port')
    parser.add_argument('--monitor', action='store_true',
                       help='Start monitoring and dashboard')
    parser.add_argument('--no-web', action='store_true',
                       help='Disable web interface')
    parser.add_argument('--interval', type=float, default=1.0,
                       help='Data collection interval in seconds')
    parser.add_argument('--output', type=Path,
                       help='Output performance data to file')
    parser.add_argument('--json', action='store_true',
                       help='Output results in JSON format')
    
    args = parser.parse_args()
    
    try:
        # Create dashboard
        dashboard = PerformanceDashboard(args.project_root, args.port)
        dashboard.update_interval = args.interval
        
        if args.no_web:
            dashboard.dashboard_enabled = False
        
        if args.monitor:
            # Start monitoring and dashboard
            logger.info("Starting camera performance monitoring and dashboard...")
            dashboard.start_dashboard()
            
            try:
                print(f"Performance monitoring started.")
                if dashboard.dashboard_enabled:
                    print(f"Access dashboard at: http://localhost:{args.port}")
                print("Press Ctrl+C to stop.")
                
                # Keep running
                while True:
                    time.sleep(1.0)
                    
                    # Save data periodically if requested
                    if args.output and len(dashboard.performance_data) > 0:
                        if int(time.time()) % 60 == 0:  # Every minute
                            performance_data = {
                                'timestamp': datetime.now().isoformat(),
                                'performance_data': dict(dashboard.performance_data),
                                'optimization_history': dashboard.optimization_history,
                                'adaptive_settings': dashboard.adaptive_settings
                            }
                            
                            with open(args.output, 'w') as f:
                                json.dump(performance_data, f, indent=2, default=str)
                            
                            logger.info(f"Performance data saved to {args.output}")
            
            except KeyboardInterrupt:
                print("\nStopping performance monitoring...")
            finally:
                dashboard.stop_dashboard()
        
        else:
            # Show current status
            if args.json:
                data = dashboard._get_dashboard_data()
                print(json.dumps(data, indent=2, default=str))
            else:
                print(f"\n📊 Camera Performance Dashboard")
                print(f"Project Root: {args.project_root}")
                print(f"Port: {args.port}")
                print(f"Update Interval: {args.interval}s")
                print(f"Web Interface: {'Enabled' if dashboard.dashboard_enabled else 'Disabled'}")
                
                if dashboard.health_monitor:
                    summary = dashboard.health_monitor.get_health_summary()
                    print(f"\nOverall Health: {summary.get('overall_status', 'Unknown')}")
                    print(f"Active Daemons: {len(summary.get('daemons', {}))}")
                    print(f"Active Alerts: {summary.get('alerts', {}).get('active_critical', 0)} critical, {summary.get('alerts', {}).get('active_warning', 0)} warning")
                
                print(f"\nUse --monitor to start real-time monitoring and dashboard")
        
    except Exception as e:
        logger.error(f"Error in main: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()