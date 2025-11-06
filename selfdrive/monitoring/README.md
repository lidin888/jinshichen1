# EnhancedOpenpilot Driver Monitoring System

## Overview

This directory contains the EnhancedOpenpilot driver monitoring system, implementing a complete camera-only driver monitoring solution with steering shake decay fallback. The system follows proven FrogPilot/DragonPilot patterns for hardware/software separation.

## Architecture

The driver monitoring system consists of two main components:

### Hardware Layer (webcamd)
- **Location**: `../webcamd/`
- **Purpose**: USB camera management and frame provision
- **Pattern**: Similar to camerad/stereod/leftd/rightd hardware layers
- **Responsibilities**:
  - USB camera initialization and management
  - Frame capture and preprocessing
  - RGA acceleration (LubanCat-specific)
  - VisionIPC frame distribution
  - Steering integration with shake decay

### Software Layer (monitoringd)
- **Location**: This directory
- **Purpose**: AI processing and driver monitoring logic
- **Pattern**: Similar to monitoringd AI processing layer
- **Responsibilities**:
  - Driver attention analysis
  - Head pose estimation (camera-based)
  - Steering activity monitoring (fallback)
  - Alert generation and escalation
  - Health reporting and diagnostics

## Key Features

### Camera-Only Implementation
- **No microphone/voice functionality** - Pure vision-based monitoring
- **Ultra-lightweight AI models** - Optimized for RK3588 NPU (<1.0 TOPS)
- **Thermal-conscious design** - 80% NPU utilization maximum
- **Seamless webcam integration** - Intelligent fallback mechanisms

### LubanCat Optimizations
- **RK3588-specific camera detection** - Automatic node mapping
- **RGA hardware acceleration** - Zero-copy frame processing
- **Thermal management** - Dynamic throttling based on NPU temperature
- **Multi-threaded architecture** - Separate capture and processing threads

### Steering Shake Decay Fallback
- **Enhanced steering activity detection** - Micro-correction analysis
- **Steering shake accumulator** - Configurable decay factor (default 0.95)
- **Hands-on-wheel detection** - Steering angle and rate analysis
- **Graceful degradation** - Seamless transition from camera to steering

## Configuration Parameters

### Core Parameters (EOP_* convention)
```python
EOP_DM_ENABLED = "EOPDriverMonitoringEnabled"
EOP_DM_MODEL_SIZE = "EOPDMModelSize"
EOP_DM_WARNING_INTERVAL = "EOPDMWarningInterval" 
EOP_DM_CRITICAL_TIMEOUT = "EOPDMCriticalTimeout"
EOP_DM_THERMAL_PROTECTION = "EOPDMThermalProtection"
EOP_DM_STEERING_FALLBACK = "EOPDMSteeringFallback"
```

### Webcam Integration Parameters
```python
EOP_WEBCAM_AVAILABLE = "EOPWebcamAvailable"
EOP_STEERING_SHAKE_DECAY = "EOPSteeringShakeDecay"
EOP_STEERING_SHAKE_ENABLED = "EOPSteeringShakeEnabled"
EOP_STEERING_SHAKE_SENSITIVITY = "EOPSteeringShakeSensitivity"
```

### Alert System Parameters
```python
EOP_ALERT_SOUND_ENABLED = "EOPAlertSoundEnabled"
EOP_ALERT_UI_ENABLED = "EOPAlertUIEnabled"
EOP_ALERT_HAPTIC_ENABLED = "EOPAlertHapticEnabled"
```

## Message Interface

### Input Messages
- `deviceState` - System thermal and performance data
- `carState` - Vehicle state including steering data
- `controlsState` - Control system state
- `webcamState` - Webcam availability and status

### Output Messages
- `driverStateV2` - Detailed driver state information
- `driverMonitoringState` - High-level monitoring status

### Enhanced Message Fields
- `steeringActivity` - Steering-based activity level (0.0-1.0)
- `handsOnWheel` - Hands-on-wheel detection status
- `steeringShakeAccumulator` - Accumulated steering shake with decay
- `driverState` - Unified driver state ("attentive", "attention", "warning", "critical")
- `monitoringType` - Current monitoring method ("camera", "steering", "disabled")

## Driver States

### Attentive
- High attention score (>0.7)
- Face detected or good steering activity
- No alerts required

### Attention
- Moderate attention score (0.4-0.7)
- Early warning state
- Low-level alerts

### Warning
- Low attention score (0.3-0.4)
- Escalated warning state
- Medium-level alerts

### Critical
- Very low attention score (<0.3)
- Critical intervention needed
- High-level alerts

## Performance Metrics

### Processing Time
- Target: <50ms per frame
- Thermal protection: <10ms when NPU >85°C
- Average processing time tracked and reported

### Frame Rate
- Standard: 20 Hz (50ms intervals)
- Thermal throttling: 10 Hz when needed
- Dynamic adjustment based on load

### Error Handling
- Consecutive error limit: 5 frames
- Error rate limiting: 1 per minute
- Automatic recovery and reconnection

## Health Reporting

### Key Metrics
- Frame count and error count
- Processing time statistics
- Thermal state (NPU temperature)
- Webcam availability status
- Steering integration health

### Reporting Interval
- Health reports: 30 seconds
- State updates: 1 Hz
- Performance metrics: Continuous

## LubanCat-Specific Features

### Automatic Detection
```python
lubancat_variant = self._detect_lubancat_variant()
# Returns: "rk3588", "rk3566", "rk3399", "lubancat-generic", or None
```

### Camera Node Mapping
```python
# Automatic detection of camera device nodes
# Fallback to standard /dev/video0 if detection fails
```

### RGA Integration
```python
# Hardware-accelerated frame conversion
# NV12 format optimization for RK3588 NPU
```

## Installation and Setup

### Dependencies
```bash
# Core dependencies
pip install opencv-python-headless numpy

# RK3588 dependencies (if available)
pip install rknnlite

# System dependencies
sudo apt-get install v4l-utils
```

### Configuration
```bash
# Enable driver monitoring
export USE_WEBCAM=1

# Set webcam device (optional)
export EOP_WEBCAM_DEVICE="/dev/video0"

# Set thermal protection threshold (optional)
export EOP_THERMAL_THRESHOLD="85"
```

### Testing
```bash
# Test camera availability
python -c "import cv2; print(cv2.VideoCapture(0).isOpened())"

# Test driver monitoring
python selfdrive/monitoring/monitoringd.py

# Test webcam daemon
python selfdrive/webcamd/webcamd.py
```

## Troubleshooting

### Common Issues

#### Camera Not Detected
- Check USB camera connection
- Verify device node exists (`ls /dev/video*`)
- Test with `v4l2-ctl --list-devices`
- Check permissions on device node

#### High NPU Temperature
- Monitor temperature with `watch -n 1 'cat /sys/class/thermal/thermal_zone*/temp'`
- Reduce frame rate if needed
- Enable thermal throttling
- Check for adequate cooling

#### Steering Fallback Issues
- Verify carState messages are being received
- Check steering angle/rate data quality
- Validate steering shake decay parameters
- Monitor steering integration health

### Debug Logging
```bash
# Enable debug logging
export OPENPILOT_DEBUG=1

# Monitor specific component
journalctl -f -u comma.service | grep -E "(webcamd|monitoringd)"

# Check process status
systemctl status comma-manager
```

## Performance Optimization

### RK3588 Optimization
- Use RKNN models for NPU acceleration
- Enable RGA for hardware frame processing
- Optimize memory alignment for DMA transfers
- Use zero-copy VisionIPC for frame sharing

### Thermal Management
- Monitor NPU temperature continuously
- Implement dynamic frame rate adjustment
- Use thermal throttling thresholds
- Balance performance vs. thermal constraints

### Memory Optimization
- Use fixed-size frame queues
- Implement memory pooling for frames
- Minimize buffer copies
- Optimize garbage collection patterns

## Future Enhancements

### Planned Features
- Multi-camera support (stereo depth)
- Enhanced AI models with better accuracy
- Advanced thermal management
- Improved steering integration
- Better LubanCat optimization

### Performance Targets
- <30ms processing time per frame
- >95% availability under normal conditions
- <5% CPU usage on RK3588
- Seamless camera/steering transitions

## References

- [FrogPilot Documentation](https://github.com/FrogAi/FrogPilot)
- [DragonPilot Documentation](https://github.com/dragonpilot-community/dragonpilot)
- [Openpilot Driver Monitoring](https://github.com/commaai/openpilot/tree/master/selfdrive/monitoring)
- [RK3588 NPU Documentation](https://wiki.radxa.com/Rock5/hardware/rk3588/npu)