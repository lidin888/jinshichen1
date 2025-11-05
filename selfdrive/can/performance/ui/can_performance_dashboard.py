#!/usr/bin/env python3
"""
CAN Performance Monitoring Dashboard UI
Real-time visualization of CAN performance metrics with RK3588 optimizations
Following lubancat reference patterns for UI design
"""

import os
import time
import threading
import numpy as np
from collections import defaultdict, deque
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple, Deque
import cereal.messaging as messaging
from cereal import log

# UI Framework imports (simulated for now)
try:
    from PyQt5.QtWidgets import *
    from PyQt5.QtCore import *
    from PyQt5.QtGui import *
    from PyQt5.QtCharts import *
    PYQT_AVAILABLE = True
except ImportError:
    PYQT_AVAILABLE = False
    print("PyQt5 not available, using text-based UI simulation")


@dataclass
class CanBusVisualizationData:
    """Data for CAN bus visualization"""
    bus_id: int
    utilization_history: Deque[float] = field(default_factory=lambda: deque(maxlen=100))
    message_rate_history: Deque[float] = field(default_factory=lambda: deque(maxlen=100))
    error_rate_history: Deque[float] = field(default_factory=lambda: deque(maxlen=100))
    latency_history: Deque[float] = field(default_factory=lambda: deque(maxlen=100))
    
    # Real-time metrics
    current_utilization: float = 0.0
    current_message_rate: float = 0.0
    current_error_rate: float = 0.0
    current_latency: float = 0.0
    
    # Status indicators
    status: str = "normal"  # normal, warning, error
    last_update: float = 0.0


@dataclass
class CanMessageVisualizationData:
    """Data for CAN message visualization"""
    message_address: int
    bus_id: int
    frequency_history: Deque[float] = field(default_factory=lambda: deque(maxlen=100))
    latency_history: Deque[float] = field(default_factory=lambda: deque(maxlen=100))
    error_history: Deque[int] = field(default_factory=lambda: deque(maxlen=100))
    
    # Real-time metrics
    current_frequency: float = 0.0
    current_latency: float = 0.0
    current_error_count: int = 0
    
    # Message info
    message_name: str = ""
    dbc_name: str = ""
    last_update: float = 0.0


class CanPerformanceDashboard:
    """
    CAN Performance Dashboard with real-time visualization
    Optimized for RK3588 display capabilities
    """
    
    def __init__(self, 
                 update_rate_hz: int = 10,
                 max_messages_display: int = 20,
                 use_dark_theme: bool = True):
        
        self.update_rate_hz = update_rate_hz
        self.max_messages_display = max_messages_display
        self.use_dark_theme = use_dark_theme
        self.update_interval = 1.0 / update_rate_hz
        
        self.running = False
        self.dashboard_thread = None
        
        # Visualization data
        self.bus_visualization: Dict[int, CanBusVisualizationData] = {}
        self.message_visualization: Dict[Tuple[int, int], CanMessageVisualizationData] = {}
        
        # UI components (created in init_ui)
        self.app = None
        self.main_window = None
        self.charts = {}
        self.labels = {}
        self.status_indicators = {}
        
        # Messaging
        self.perf_sock = None
        self.rk3588_perf_sock = None
        self.latency_sock = None
        
        # Performance tracking
        self.start_time = time.monotonic()
        self.last_update = self.start_time
        self.frame_count = 0
        
        # RK3588-specific optimizations
        self.use_hardware_acceleration = True
        self.enable_anti_aliasing = True
        
    def start_dashboard(self):
        """Start the performance dashboard"""
        if self.running:
            return
            
        self.running = True
        
        # Initialize messaging
        self.perf_sock = messaging.sub_sock('canPerformance')
        self.rk3588_perf_sock = messaging.sub_sock('rk3588CanPerformance')
        self.latency_sock = messaging.sub_sock('canLatency')
        
        # Initialize UI
        if PYQT_AVAILABLE:
            self._init_ui()
            
        # Start dashboard thread
        self.dashboard_thread = threading.Thread(target=self._dashboard_loop, daemon=True)
        self.dashboard_thread.start()
        
    def stop_dashboard(self):
        """Stop the performance dashboard"""
        self.running = False
        if self.dashboard_thread:
            self.dashboard_thread.join(timeout=1.0)
            
        if self.app and PYQT_AVAILABLE:
            self.app.quit()
            
    def _init_ui(self):
        """Initialize the UI components"""
        if not PYQT_AVAILABLE:
            return
            
        self.app = QApplication([])
        
        # Set application style
        if self.use_dark_theme:
            self.app.setStyleSheet(self._get_dark_theme_stylesheet())
            
        # Create main window
        self.main_window = QMainWindow()
        self.main_window.setWindowTitle("CAN Performance Dashboard")
        self.main_window.setGeometry(100, 100, 1200, 800)
        
        # Create central widget and layout
        central_widget = QWidget()
        self.main_window.setCentralWidget(central_widget)
        main_layout = QVBoxLayout(central_widget)
        
        # Create tab widget for different views
        tab_widget = QTabWidget()
        main_layout.addWidget(tab_widget)
        
        # Create tabs
        self._create_bus_overview_tab(tab_widget)
        self._create_message_details_tab(tab_widget)
        self._create_latency_analysis_tab(tab_widget)
        self._create_rk3588_hardware_tab(tab_widget)
        
        # Create status bar
        self.status_bar = QStatusBar()
        self.main_window.setStatusBar(self.status_bar)
        self.status_bar.showMessage("CAN Performance Dashboard - Ready")
        
        # Show main window
        self.main_window.show()
        
    def _create_bus_overview_tab(self, tab_widget):
        """Create bus overview tab"""
        bus_tab = QWidget()
        bus_layout = QVBoxLayout(bus_tab)
        
        # Bus utilization chart
        utilization_group = QGroupBox("Bus Utilization")
        utilization_layout = QVBoxLayout(utilization_group)
        
        if PYQT_AVAILABLE:
            self.charts['bus_utilization'] = QtCharts.QChart()
            self.charts['bus_utilization'].setTitle("CAN Bus Utilization (%)")
            
            chart_view = QtCharts.QChartView(self.charts['bus_utilization'])
            chart_view.setRenderHint(QPainter.Antialiasing, self.enable_anti_aliasing)
            utilization_layout.addWidget(chart_view)
            
        bus_layout.addWidget(utilization_group)
        
        # Message rate chart
        message_rate_group = QGroupBox("Message Rates")
        message_rate_layout = QVBoxLayout(message_rate_group)
        
        if PYQT_AVAILABLE:
            self.charts['message_rate'] = QtCharts.QChart()
            self.charts['message_rate'].setTitle("Message Rate (messages/sec)")
            
            chart_view = QtCharts.QChartView(self.charts['message_rate'])
            chart_view.setRenderHint(QPainter.Antialiasing, self.enable_anti_aliasing)
            message_rate_layout.addWidget(chart_view)
            
        bus_layout.addWidget(message_rate_group)
        
        # Status indicators
        status_group = QGroupBox("Bus Status")
        status_layout = QGridLayout(status_group)
        
        for i, bus_id in enumerate(range(3)):
            bus_label = QLabel(f"Bus {bus_id}:")
            status_label = QLabel("Normal")
            status_label.setStyleSheet("color: green; font-weight: bold;")
            
            status_layout.addWidget(bus_label, i, 0)
            status_layout.addWidget(status_label, i, 1)
            
            self.status_indicators[f'bus_{bus_id}'] = status_label
            
        bus_layout.addWidget(status_group)
        
        tab_widget.addTab(bus_tab, "Bus Overview")
        
    def _create_message_details_tab(self, tab_widget):
        """Create message details tab"""
        message_tab = QWidget()
        message_layout = QVBoxLayout(message_tab)
        
        # Message table
        if PYQT_AVAILABLE:
            self.message_table = QTableWidget()
            self.message_table.setColumnCount(6)
            self.message_table.setHorizontalHeaderLabels([
                "Address", "Name", "Bus", "Frequency (Hz)", "Latency (ms)", "Errors"
            ])
            self.message_table.setSortingEnabled(True)
            message_layout.addWidget(self.message_table)
            
        tab_widget.addTab(message_tab, "Message Details")
        
    def _create_latency_analysis_tab(self, tab_widget):
        """Create latency analysis tab"""
        latency_tab = QWidget()
        latency_layout = QVBoxLayout(latency_tab)
        
        # Latency histogram chart
        latency_hist_group = QGroupBox("Latency Distribution")
        latency_hist_layout = QVBoxLayout(latency_hist_group)
        
        if PYQT_AVAILABLE:
            self.charts['latency_histogram'] = QtCharts.QChart()
            self.charts['latency_histogram'].setTitle("Latency Distribution (ms)")
            
            chart_view = QtCharts.QChartView(self.charts['latency_histogram'])
            chart_view.setRenderHint(QPainter.Antialiasing, self.enable_anti_aliasing)
            latency_hist_layout.addWidget(chart_view)
            
        latency_layout.addWidget(latency_hist_group)
        
        # Latency percentiles
        percentiles_group = QGroupBox("Latency Percentiles")
        percentiles_layout = QGridLayout(percentiles_group)
        
        percentile_labels = [
            ("P50", "0.000"),
            ("P90", "0.000"),
            ("P95", "0.000"),
            ("P99", "0.000"),
            ("P99.9", "0.000"),
            ("Max", "0.000")
        ]
        
        for i, (name, value) in enumerate(percentile_labels):
            label = QLabel(f"{name}:")
            value_label = QLabel(value)
            value_label.setStyleSheet("font-family: monospace;")
            
            percentiles_layout.addWidget(label, i // 2, (i % 2) * 2)
            percentiles_layout.addWidget(value_label, i // 2, (i % 2) * 2 + 1)
            
            self.labels[f'latency_{name.lower()}'] = value_label
            
        latency_layout.addWidget(percentiles_group)
        
        tab_widget.addTab(latency_tab, "Latency Analysis")
        
    def _create_rk3588_hardware_tab(self, tab_widget):
        """Create RK3588 hardware-specific tab"""
        hardware_tab = QWidget()
        hardware_layout = QVBoxLayout(hardware_tab)
        
        # Hardware metrics table
        if PYQT_AVAILABLE:
            self.hardware_table = QTableWidget()
            self.hardware_table.setColumnCount(8)
            self.hardware_table.setHorizontalHeaderLabels([
                "Core", "Interrupt Rate", "Reset Count", "RX Overflows", 
                "TX Underflows", "Bit Errors", "CRC Errors", "Status"
            ])
            hardware_layout.addWidget(self.hardware_table)
            
        tab_widget.addTab(hardware_tab, "RK3588 Hardware")
        
    def _dashboard_loop(self):
        """Main dashboard update loop"""
        while self.running:
            try:
                # Process incoming performance data
                self._process_performance_data()
                
                # Update visualizations
                current_time = time.monotonic()
                if current_time - self.last_update >= self.update_interval:
                    self._update_visualizations()
                    self.last_update = current_time
                    self.frame_count += 1
                    
                # Small sleep for responsiveness
                time.sleep(0.001)
                
            except Exception as e:
                print(f"Dashboard update error: {e}")
                time.sleep(0.1)
                
    def _process_performance_data(self):
        """Process incoming performance data from all sources"""
        # Process CAN performance data
        perf_msgs = messaging.drain_sock(self.perf_sock, wait_for_one=False)
        for msg in perf_msgs:
            if msg.which() == 'canPerformance':
                self._update_bus_metrics(msg.canPerformance)
                self._update_message_metrics(msg.canPerformance)
                
        # Process RK3588 hardware data
        rk3588_msgs = messaging.drain_sock(self.rk3588_perf_sock, wait_for_one=False)
        for msg in rk3588_msgs:
            if msg.which() == 'rk3588CanPerformance':
                self._update_hardware_metrics(msg.rk3588CanPerformance)
                
        # Process latency data
        latency_msgs = messaging.drain_sock(self.latency_sock, wait_for_one=False)
        for msg in latency_msgs:
            if msg.which() == 'canLatency':
                self._update_latency_metrics(msg.canLatency)
                
    def _update_bus_metrics(self, perf_data):
        """Update bus metrics visualization data"""
        for bus_metric in perf_data.busMetrics:
            bus_id = bus_metric.busId
            
            if bus_id not in self.bus_visualization:
                self.bus_visualization[bus_id] = CanBusVisualizationData(bus_id=bus_id)
                
            bus_data = self.bus_visualization[bus_id]
            
            # Update current metrics
            bus_data.current_utilization = bus_metric.busUtilization
            bus_data.current_message_rate = bus_metric.messagesPerSecond
            bus_data.current_error_rate = bus_metric.errorRate
            bus_data.current_latency = bus_metric.avgLatency * 1000  # Convert to ms
            bus_data.last_update = time.monotonic()
            
            # Update history
            bus_data.utilization_history.append(bus_data.current_utilization)
            bus_data.message_rate_history.append(bus_data.current_message_rate)
            bus_data.error_rate_history.append(bus_data.current_error_rate)
            bus_data.latency_history.append(bus_data.current_latency)
            
            # Update status
            if bus_data.current_error_rate > 0.1:  # >10% error rate
                bus_data.status = "error"
            elif bus_data.current_utilization > 80:  # >80% utilization
                bus_data.status = "warning"
            else:
                bus_data.status = "normal"
                
    def _update_message_metrics(self, perf_data):
        """Update message metrics visualization data"""
        for msg_metric in perf_data.messageMetrics:
            address = msg_metric.address
            bus_id = msg_metric.busId
            msg_key = (address, bus_id)
            
            if msg_key not in self.message_visualization:
                self.message_visualization[msg_key] = CanMessageVisualizationData(
                    message_address=address,
                    bus_id=bus_id,
                    message_name=f"0x{address:03X}"  # Default name
                )
                
            msg_data = self.message_visualization[msg_key]
            
            # Update current metrics
            msg_data.current_frequency = msg_metric.frequency
            msg_data.current_latency = msg_metric.avgLatency * 1000  # Convert to ms
            msg_data.current_error_count = msg_metric.errorCount
            msg_data.last_update = time.monotonic()
            
            # Update history
            msg_data.frequency_history.append(msg_data.current_frequency)
            msg_data.latency_history.append(msg_data.current_latency)
            msg_data.error_history.append(msg_data.current_error_count)
            
    def _update_hardware_metrics(self, hw_data):
        """Update RK3588 hardware metrics"""
        # Hardware metrics would be processed here
        pass
        
    def _update_latency_metrics(self, latency_data):
        """Update latency metrics"""
        # Update latency statistics
        for msg_latency in latency_data.messageLatencies:
            address = msg_latency.messageAddress
            bus_id = msg_latency.busId
            msg_key = (address, bus_id)
            
            if msg_key in self.message_visualization:
                msg_data = self.message_visualization[msg_key]
                msg_data.current_latency = msg_latency.avgLatencyNs / 1_000_000.0  # Convert to ms
                
    def _update_visualizations(self):
        """Update all visualizations"""
        if not PYQT_AVAILABLE:
            self._update_text_display()
            return
            
        # Update bus utilization chart
        self._update_bus_utilization_chart()
        
        # Update message rate chart
        self._update_message_rate_chart()
        
        # Update latency histogram
        self._update_latency_histogram()
        
        # Update status indicators
        self._update_status_indicators()
        
        # Update tables
        self._update_tables()
        
        # Update status bar
        self._update_status_bar()
        
    def _update_text_display(self):
        """Fallback text-based display when PyQt5 is not available"""
        os.system('clear' if os.name == 'posix' else 'cls')
        
        print("=" * 80)
        print("CAN Performance Dashboard - Text Mode")
        print("=" * 80)
        
        current_time = time.monotonic()
        print(f"Update Rate: {self.frame_count / max(1, current_time - self.start_time):.1f} Hz")
        print(f"Frame Count: {self.frame_count}")
        print()
        
        # Bus overview
        print("Bus Overview:")
        print("-" * 40)
        for bus_id, bus_data in sorted(self.bus_visualization.items()):
            age = current_time - bus_data.last_update
            if age < 5.0:  # Only show recent data
                status_symbol = "✓" if bus_data.status == "normal" else "⚠" if bus_data.status == "warning" else "✗"
                print(f"Bus {bus_id}: {status_symbol} Util: {bus_data.current_utilization:5.1f}% "
                      f"Msg/s: {bus_data.current_message_rate:6.1f} Lat: {bus_data.current_latency:6.2f}ms")
        
        print()
        
        # Top messages
        print("Top Messages (by frequency):")
        print("-" * 60)
        top_messages = sorted(
            self.message_visualization.items(),
            key=lambda x: x[1].current_frequency,
            reverse=True
        )[:10]
        
        for (address, bus_id), msg_data in top_messages:
            age = current_time - msg_data.last_update
            if age < 5.0 and msg_data.current_frequency > 0:
                print(f"0x{address:03X} (Bus {bus_id}): {msg_data.current_frequency:6.1f} Hz "
                      f"Lat: {msg_data.current_latency:6.2f}ms Err: {msg_data.current_error_count}")
        
        print()
        
        # Latency summary
        latencies = [msg_data.current_latency for msg_data in self.message_visualization.values() 
                    if msg_data.current_latency > 0 and current_time - msg_data.last_update < 5.0]
        
        if latencies:
            print("Latency Summary:")
            print("-" * 30)
            print(f"Min: {min(latencies):6.2f}ms")
            print(f"Max: {max(latencies):6.2f}ms")
            print(f"Avg: {sum(latencies)/len(latencies):6.2f}ms")
        
    def _update_bus_utilization_chart(self):
        """Update bus utilization chart"""
        if 'bus_utilization' not in self.charts:
            return
            
        chart = self.charts['bus_utilization']
        chart.removeAllSeries()
        
        # Create line series for each bus
        series_dict = {}
        for bus_id in range(3):
            series = QtCharts.QLineSeries()
            series.setName(f"Bus {bus_id}")
            series_dict[bus_id] = series
            
        # Add data points
        for bus_id, bus_data in self.bus_visualization.items():
            if bus_id in series_dict:
                series = series_dict[bus_id]
                for i, utilization in enumerate(bus_data.utilization_history):
                    series.append(i, utilization)
                    
        # Add series to chart
        for series in series_dict.values():
            chart.addSeries(series)
            
        # Create and set axes
        axis_x = QtCharts.QValueAxis()
        axis_x.setTitleText("Time (samples)")
        axis_x.setRange(0, 100)
        
        axis_y = QtCharts.QValueAxis()
        axis_y.setTitleText("Utilization (%)")
        axis_y.setRange(0, 100)
        
        chart.setAxisX(axis_x)
        chart.setAxisY(axis_y)
        
    def _update_message_rate_chart(self):
        """Update message rate chart"""
        if 'message_rate' not in self.charts:
            return
            
        chart = self.charts['message_rate']
        chart.removeAllSeries()
        
        # Create line series for each bus
        series_dict = {}
        for bus_id in range(3):
            series = QtCharts.QLineSeries()
            series.setName(f"Bus {bus_id}")
            series_dict[bus_id] = series
            
        # Add data points
        for bus_id, bus_data in self.bus_visualization.items():
            if bus_id in series_dict:
                series = series_dict[bus_id]
                for i, rate in enumerate(bus_data.message_rate_history):
                    series.append(i, rate)
                    
        # Add series to chart
        for series in series_dict.values():
            chart.addSeries(series)
            
        # Create and set axes
        axis_x = QtCharts.QValueAxis()
        axis_x.setTitleText("Time (samples)")
        axis_x.setRange(0, 100)
        
        axis_y = QtCharts.QValueAxis()
        axis_y.setTitleText("Message Rate (msg/s)")
        axis_y.setRange(0, max(100, max(
            (max(bus_data.message_rate_history) for bus_data in self.bus_visualization.values()),
            default=100
        )))
        
        chart.setAxisX(axis_x)
        chart.setAxisY(axis_y)
        
    def _update_latency_histogram(self):
        """Update latency histogram"""
        if 'latency_histogram' not in self.charts:
            return
            
        chart = self.charts['latency_histogram']
        chart.removeAllSeries()
        
        # Collect all latency data
        all_latencies = []
        for msg_data in self.message_visualization.values():
            all_latencies.extend(msg_data.latency_history)
            
        if not all_latencies:
            return
            
        # Create histogram
        histogram = QtCharts.QBarSeries()
        
        # Create bins for histogram
        min_latency = min(all_latencies)
        max_latency = max(all_latencies)
        bin_count = 20
        bin_width = (max_latency - min_latency) / bin_count
        
        bins = [0] * bin_count
        for latency in all_latencies:
            bin_index = min(int((latency - min_latency) / bin_width), bin_count - 1)
            bins[bin_index] += 1
            
        # Create bar set
        bar_set = QtCharts.QBarSet("Latency Distribution")
        for count in bins:
            bar_set.append(count)
            
        histogram.append(bar_set)
        chart.addSeries(histogram)
        
        # Create and set axes
        axis_x = QtCharts.QBarCategoryAxis()
        axis_x.setTitleText("Latency (ms)")
        categories = [f"{min_latency + i * bin_width:.1f}" for i in range(bin_count)]
        axis_x.append(categories)
        
        axis_y = QtCharts.QValueAxis()
        axis_y.setTitleText("Frequency")
        axis_y.setRange(0, max(bins))
        
        chart.setAxisX(axis_x)
        chart.setAxisY(axis_y)
        
    def _update_status_indicators(self):
        """Update status indicators"""
        current_time = time.monotonic()
        
        for bus_id, bus_data in self.bus_visualization.items():
            indicator_key = f'bus_{bus_id}'
            if indicator_key in self.status_indicators:
                indicator = self.status_indicators[indicator_key]
                
                # Update status based on data age
                age = current_time - bus_data.last_update
                if age > 5.0:
                    indicator.setText("Offline")
                    indicator.setStyleSheet("color: gray;")
                else:
                    if bus_data.status == "error":
                        indicator.setText("Error")
                        indicator.setStyleSheet("color: red; font-weight: bold;")
                    elif bus_data.status == "warning":
                        indicator.setText("Warning")
                        indicator.setStyleSheet("color: orange; font-weight: bold;")
                    else:
                        indicator.setText("Normal")
                        indicator.setStyleSheet("color: green; font-weight: bold;")
                        
    def _update_tables(self):
        """Update data tables"""
        # Update message table
        if hasattr(self, 'message_table'):
            self.message_table.setRowCount(len(self.message_visualization))
            
            for row, ((address, bus_id), msg_data) in enumerate(self.message_visualization.items()):
                self.message_table.setItem(row, 0, QTableWidgetItem(f"0x{address:03X}"))
                self.message_table.setItem(row, 1, QTableWidgetItem(msg_data.message_name))
                self.message_table.setItem(row, 2, QTableWidgetItem(str(bus_id)))
                self.message_table.setItem(row, 3, QTableWidgetItem(f"{msg_data.current_frequency:.1f}"))
                self.message_table.setItem(row, 4, QTableWidgetItem(f"{msg_data.current_latency:.2f}"))
                self.message_table.setItem(row, 5, QTableWidgetItem(str(msg_data.current_error_count)))
                
        # Update hardware table
        if hasattr(self, 'hardware_table'):
            # Hardware table would be updated here
            pass
            
    def _update_status_bar(self):
        """Update status bar"""
        if hasattr(self, 'status_bar'):
            current_time = time.monotonic()
            update_rate = self.frame_count / max(1, current_time - self.start_time)
            
            message_count = len(self.message_visualization)
            bus_count = len(self.bus_visualization)
            
            self.status_bar.showMessage(
                f"Update Rate: {update_rate:.1f} Hz | "
                f"Messages: {message_count} | "
                f"Buses: {bus_count} | "
                f"Frame: {self.frame_count}"
            )
            
    def _get_dark_theme_stylesheet(self):
        """Get dark theme stylesheet"""
        return """
        QMainWindow {
            background-color: #2b2b2b;
            color: #ffffff;
        }
        QGroupBox {
            border: 2px solid #555555;
            border-radius: 5px;
            margin-top: 10px;
            padding-top: 10px;
            color: #ffffff;
        }
        QGroupBox::title {
            subcontrol-origin: margin;
            left: 10px;
            padding: 0 5px 0 5px;
        }
        QLabel {
            color: #ffffff;
        }
        QTableWidget {
            background-color: #1e1e1e;
            color: #ffffff;
            gridline-color: #555555;
            selection-background-color: #3a3a3a;
        }
        QHeaderView::section {
            background-color: #3a3a3a;
            color: #ffffff;
            padding: 5px;
            border: 1px solid #555555;
        }
        QStatusBar {
            background-color: #3a3a3a;
            color: #ffffff;
        }
        """


def main():
    """Main function for standalone testing"""
    dashboard = CanPerformanceDashboard(
        update_rate_hz=10,
        max_messages_display=20,
        use_dark_theme=True
    )
    
    try:
        dashboard.start_dashboard()
        print("CAN Performance Dashboard started.")
        
        if PYQT_AVAILABLE:
            # Run Qt event loop
            dashboard.app.exec_()
        else:
            # Run text-based dashboard
            while dashboard.running:
                time.sleep(1)
                
    except KeyboardInterrupt:
        print("\nStopping CAN Performance Dashboard...")
    finally:
        dashboard.stop_dashboard()


if __name__ == "__main__":
    main()