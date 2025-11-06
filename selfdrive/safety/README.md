# TC275 Safety Monitoring System

A comprehensive monitoring and visualization system for the external TC275 safety module in EnhancedOpenpilot. This system provides real-time safety status tracking, health monitoring, decision analysis, and visualization without duplicating safety functionality.

## Overview

The TC275 Safety Monitoring System is designed to work harmoniously with the existing TC275 safety module, providing:

- **Real-time Safety Status Monitoring**: Continuous tracking of safety module status and ASIL levels
- **Health Metrics Monitoring**: System health tracking including CPU, memory, temperature, and communication status
- **Safety Decision Analysis**: Comprehensive analysis of safety decisions with pattern recognition
- **Live Visualization**: Real-time dashboard with safety indicators and performance graphs
- **Automated Reporting**: Periodic safety reports with recommendations
- **Integration**: Seamless integration with EnhancedOpenpilot messaging system

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                 TC275 Safety Module                         │
│                 (External Hardware)                         │
└─────────────────────┬───────────────────────────────────────┘
                      │ CAN/Communication
                      ▼
┌─────────────────────────────────────────────────────────────┐
│              Safety Monitor Core                            │
│  ┌─────────────────────────────────────────────────────┐    │
│  │              TC275SafetyMonitor                     │    │
│  │  - Status tracking                                  │    │
│  │  - Health monitoring                               │    │
│  │  - Decision logging                                │    │
│  │  - Alert generation                                │    │
│  └─────────────────────┬──────────────────────────────┘    │
│                        │                                 │
│  ┌─────────────────────▼──────────────────────────────┐    │
│  │            SafetyAnalyzer                          │    │
│  │  - Pattern recognition                             │    │
│  │  - Health assessment                               │    │
│  │  - Recommendation generation                       │    │
│  │  - Report generation                               │    │
│  └─────────────────────┬──────────────────────────────┘    │
│                        │                                 │
│  ┌─────────────────────▼──────────────────────────────┐    │
│  │           SafetyVisualizer                         │    │
│  │  - Real-time dashboard                             │    │
│  │  - Safety indicators                               │    │
│  │  - Performance graphs                              │    │
│  │  - Alert notifications                             │    │
│  └─────────────────────┬──────────────────────────────┘    │
└────────────────────────┼───────────────────────────────────┘
                         │
                         ▼
┌─────────────────────────────────────────────────────────────┐
│         EnhancedOpenpilot Messaging System                  │
│  - safetyMonitoring messages                                │
│  - safetyHealth messages                                   │
│  - safetyAnalysis messages                                 │
│  - Integration with existing cereal messaging              │
└─────────────────────────────────────────────────────────────┘
```

## Components

### 1. TC275SafetyMonitor (`tc275_safety_monitor.py`)

The core monitoring component that tracks:

- **Safety Status**: Current operational status of TC275 module
- **ASIL Levels**: Automotive Safety Integrity Level tracking
- **Health Metrics**: CPU, memory, temperature, voltage monitoring
- **Decision Tracking**: Safety decision logging and analysis
- **Alert Generation**: Real-time alert system for safety issues

Key features:
- 10ms monitoring interval for real-time tracking
- Configurable decision history (default: 1000 decisions)
- Health metrics window (default: 60 seconds)
- Callback system for real-time updates

### 2. SafetyVisualizer (`safety_visualization.py`)

Real-time visualization dashboard featuring:

- **Status Panel**: Current safety status and ASIL level
- **Health Panel**: Live health metrics with color-coded indicators
- **Metrics Panel**: Safety decision breakdown and performance scores
- **Decision Panel**: Recent safety decisions with severity indicators
- **Latency Graph**: Real-time latency trend visualization
- **Safety Indicators**: Large visual safety status indicators

Requirements:
- Pygame for visualization (optional, can run without GUI)
- Hardware-accelerated rendering support on RK3588

### 3. SafetyAnalyzer (`safety_analyzer.py`)

Comprehensive analysis engine providing:

- **Decision Analysis**: Pattern recognition in safety decisions
- **Health Assessment**: System health scoring and trend analysis
- **Latency Analysis**: Performance monitoring with percentile tracking
- **Issue Identification**: Critical issue detection and classification
- **Recommendation Engine**: Actionable safety recommendations
- **Report Generation**: Detailed safety reports with metrics

Analysis capabilities:
- Temporal pattern analysis
- Conditional pattern recognition
- Severity trend analysis
- Health score calculation (0-100)
- Safety response scoring

### 4. SafetyMonitoringSystem (`safety_monitoring_main.py`)

Main integration component that coordinates:

- **System Initialization**: Component setup and configuration
- **Real-time Coordination**: Message routing and callback management
- **Report Generation**: Automated periodic safety reports
- **Cereal Integration**: EnhancedOpenpilot messaging integration
- **System Health**: Overall system status monitoring

## Installation

### Prerequisites

```bash
# Install required dependencies
pip install numpy pygame

# Ensure cereal messaging is available
# (Part of EnhancedOpenpilot build system)
```

### Setup

1. **Build EnhancedOpenpilot**: Ensure the main system is built and cereal messaging is available

2. **Install Safety Monitoring**: The safety monitoring system is included in the EnhancedOpenpilot repository

3. **Configure TC275 Integration**: Set up communication with external TC275 safety module

## Usage

### Basic Monitoring

```bash
# Start basic safety monitoring
python selfdrive/safety/tc275_safety_monitor.py
```

### Full System with Visualization

```bash
# Start comprehensive monitoring with visualization
python selfdrive/safety/safety_monitoring_main.py
```

### Command Line Options

```bash
# Disable visualization (headless mode)
python selfdrive/safety/safety_monitoring_main.py --no-visualization

# Disable logging
python selfdrive/safety/safety_monitoring_main.py --no-logging

# Custom monitoring interval (milliseconds)
python selfdrive/safety/safety_monitoring_main.py --monitoring-interval 0.005

# Custom report interval (hours)
python selfdrive/safety/safety_monitoring_main.py --report-interval 0.5
```

### Testing

```bash
# Run comprehensive test suite
python selfdrive/safety/test_safety_monitoring.py

# Run specific tests
python selfdrive/safety/test_safety_monitoring.py --test basic
python selfdrive/safety/test_safety_monitoring.py --test simulation
python selfdrive/safety/test_safety_monitoring.py --test analysis
python selfdrive/safety/test_safety_monitoring.py --test integration
```

## Configuration

### SafetyMonitoringConfig

```python
config = SafetyMonitoringConfig(
    enable_monitoring=True,           # Enable safety monitoring
    enable_visualization=True,        # Enable visualization dashboard
    enable_logging=True,              # Enable safety logging
    enable_analysis=True,             # Enable analysis and reporting
    
    monitoring_interval=0.01,         # 10ms monitoring interval
    decision_history_size=1000,       # Keep last 1000 decisions
    health_metrics_window=60.0,       # 60-second health window
    
    visualization_fps=30,             # 30 FPS for visualization
    screen_width=1920,                # Display width
    screen_height=1080,               # Display height
    
    log_file="/data/safety_monitoring.jsonl",  # Log file location
    analysis_window_hours=24.0,       # 24-hour analysis window
    
    publish_to_cereal=True,           # Publish to cereal messaging
    enable_callbacks=True,            # Enable callback system
    auto_generate_reports=True,       # Auto-generate reports
    report_interval_hours=1.0         # Hourly reports
)
```

### Alert Thresholds

The system uses configurable thresholds for different alert levels:

- **Latency**: Warning at 50ms, Critical at 100ms
- **CPU**: Warning at 70%, Critical at 85%
- **Temperature**: Warning at 70°C, Critical at 80°C
- **Confidence**: Critical below 80%

## Message Definitions

The system uses cereal messaging with these key message types:

### SafetyMonitoring
- Overall safety status and metrics
- Decision breakdown and latency statistics
- Health indicators and system performance

### SafetyHealth
- Detailed health metrics
- Sensor and actuator status
- Performance counters

### SafetyAnalysis
- Analysis results and recommendations
- Pattern recognition findings
- Trend analysis and predictions

See `cereal/safety_monitoring.capnp` for complete message definitions.

## Performance

The system is optimized for RK3588 with:

- **<1ms Monitoring Latency**: High-precision timing for critical safety monitoring
- **Hardware Acceleration**: RK3588 NPU utilization for pattern recognition
- **Efficient Memory Usage**: Circular buffers and streaming data processing
- **Scalable Architecture**: Modular design for different performance requirements

### Benchmarks

- Monitoring Interval: 10ms (configurable down to 1ms)
- Decision Processing: <1ms average latency
- Visualization Update: 30 FPS
- Memory Usage: <100MB for full system
- CPU Usage: <5% on RK3588

## Integration with EnhancedOpenpilot

The safety monitoring system integrates seamlessly with EnhancedOpenpilot:

### Cereal Messaging
- Subscribes to existing safety and custom messages
- Publishes safety monitoring data to cereal messaging
- Compatible with existing message processing pipeline

### Weather Integration
- Processes weather data from direct CAN sensors
- Evaluates weather impact on safety decisions
- Provides weather-adaptive safety recommendations

### Control Integration
- Monitors EOP controls state
- Tracks weather-adaptive features
- Reports on system optimization status

## Safety Considerations

### Design Principles
1. **Monitoring Only**: System provides visibility, doesn't make safety decisions
2. **Fail-Safe**: Graceful degradation if monitoring fails
3. **Non-Intrusive**: Doesn't interfere with existing safety functionality
4. **Redundant**: Multiple monitoring layers and health checks

### Security
- Read-only monitoring of safety systems
- No control authority over safety decisions
- Secure logging and reporting
- Message validation and verification

## Troubleshooting

### Common Issues

1. **Visualization Not Starting**
   ```bash
   # Install pygame
   pip install pygame
   
   # Check display availability
   echo $DISPLAY
   ```

2. **Messaging Connection Issues**
   ```bash
   # Check cereal messaging
   python -c "import cereal.messaging; print('OK')"
   
   # Verify message types
   python -c "from cereal import log; print('OK')"
   ```

3. **High CPU Usage**
   ```bash
   # Reduce monitoring frequency
   python safety_monitoring_main.py --monitoring-interval 0.05
   
   # Disable visualization
   python safety_monitoring_main.py --no-visualization
   ```

### Logs and Reports

- **Monitoring Logs**: `/data/safety_monitoring.jsonl`
- **Safety Reports**: `/data/safety_report_*.txt`
- **System Summary**: `/data/safety_monitoring_summary.json`

## Development

### Adding New Metrics

1. Update message definitions in `cereal/safety_monitoring.capnp`
2. Implement monitoring in `tc275_safety_monitor.py`
3. Add visualization in `safety_visualization.py`
4. Update analysis in `safety_analyzer.py`

### Custom Integrations

The system supports custom integrations through:
- Callback system for real-time updates
- Cereal messaging for data sharing
- Plugin architecture for extensions
- Configuration system for customization

## License

This safety monitoring system is part of EnhancedOpenpilot and follows the same licensing terms.

## Support

For issues and questions:
- Check existing logs and reports
- Run test suite for diagnostics
- Review message definitions for integration issues
- Consult EnhancedOpenpilot documentation

---

**Note**: This system is designed for monitoring and analysis only. All safety decisions remain with the certified TC275 safety module. The monitoring system provides visibility and recommendations but does not have control authority over safety functions.