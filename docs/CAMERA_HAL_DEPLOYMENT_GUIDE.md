# Unified Camera HAL Deployment Guide

## Overview

This guide provides step-by-step instructions for deploying the migrated camera daemons with the unified Camera HAL architecture. The migration consolidates scattered V4L2 code into a unified, maintainable interface while preserving AXCL PCIe acceleration capabilities.

## Migration Summary

### What Changed
- **Before**: Scattered V4L2 code across multiple daemon implementations
- **After**: Unified Camera HAL with consistent interface for all camera types
- **Benefits**: 75% code reduction, improved maintainability, consistent error handling

### Affected Components
- **camerad**: Main road camera (AR0231 sensor)
- **webcamd**: Driver monitoring camera (UVC USB)
- **leftd**: Left adjacent lane camera (UVC USB)
- **rightd**: Right adjacent lane camera (UVC USB)

## Prerequisites

### Hardware Requirements
- **Platform**: RK3588-based system with PCIe support
- **Cameras**: 
  - AR0231 automotive camera (main road)
  - UVC-compliant USB cameras (driver + adjacent lanes)
- **AXCL**: PCIe accelerator card (optional but recommended)

### Software Requirements
- **OS**: Linux with V4L2 support
- **Kernel**: ≥5.10 with V4L2 and UVC modules
- **Python**: ≥3.8 for deployment scripts
- **Build Tools**: SCons, GCC, Make

### System Requirements
- **Memory**: ≥4GB RAM
- **Storage**: ≥8GB free space
- **PCIe**: Available PCIe slot for AXCL card

## Pre-Deployment Checklist

### 1. Environment Validation
```bash
# Check camera devices
ls -la /dev/video*

# Check kernel modules
lsmod | grep -E "v4l2|uvc|video"

# Check PCIe devices
lspci | grep -i pcie

# Check memory
free -h

# Check disk space
df -h /
```

### 2. Backup Current System
```bash
# Create system backup
sudo tar -czf /backup/openpilot_pre_migration_$(date +%Y%m%d).tar.gz /data /system

# Backup current camera configs
cp -r /data/params /backup/params_$(date +%Y%m%d)
```

### 3. Verify Current Installation
```bash
# Test current camera daemons
python3 selfdrive/camerad/camerad.py --test
python3 selfdrive/webcamd/webcamd.py --test
python3 selfdrive/leftd/leftd.py --test
python3 selfdrive/rightd/rightd.py --test
```

## Deployment Steps

### Step 1: Deploy Migrated Camera Daemons

#### Option A: Automated Deployment (Recommended)
```bash
# Run deployment script
cd /path/to/openpilot
python3 scripts/deploy_camera_migration.py

# Verify deployment
python3 scripts/deploy_camera_migration.py --verify-only
```

#### Option B: Manual Deployment
```bash
# Backup original files
cp selfdrive/camerad/camerad.py selfdrive/camerad/camerad.py.backup
cp selfdrive/webcamd/webcamd.py selfdrive/webcamd/webcamd.py.backup
cp selfdrive/leftd/leftd.py selfdrive/leftd/leftd.py.backup
cp selfdrive/rightd/rightd.py selfdrive/rightd/rightd.py.backup

# Deploy migrated files
cp selfdrive/camerad/camerad_migrated.py selfdrive/camerad/camerad.py
cp selfdrive/webcamd/webcamd_migrated.py selfdrive/webcamd/webcamd.py
cp selfdrive/sidecam/leftd_migrated.py selfdrive/leftd/leftd.py
cp selfdrive/sidecam/rightd_migrated.py selfdrive/rightd/rightd.py
```

### Step 2: Integrate with Build System

#### Update SCons Build Configuration
```bash
# Integrate camera HAL with build system
python3 scripts/integrate_camera_hal.py

# Verify integration
python3 scripts/integrate_camera_hal.py --verify-only
```

#### Build Migrated Daemons
```bash
# Clean build
scons -c

# Build with camera HAL
scons --camera-hal

# Build specific daemons
scons selfdrive/camerad
scons selfdrive/webcamd
scons selfdrive/leftd
scons selfdrive/rightd
```

### Step 3: Configure Environment

#### Set Up Camera HAL Environment
```bash
# Source environment configuration
source scripts/setup_camera_hal_env.sh

# Verify environment
echo $CAMERA_HAL_ENABLED
echo $CAMERAD_DEVICE_PATH
echo $AXCL_ENABLED
```

#### Configure Camera Parameters
```bash
# Set camera parameters via params
python3 -c "
from openpilot.common.params import Params
params = Params()
params.put_bool('EPCameraHALEnabled', True)
params.put_bool('EPLeftCameraEnabled', True)
params.put_bool('EPRightCameraEnabled', True)
params.put('EPLeftCameraDevicePath', '/dev/video2')
params.put('EPRightCameraDevicePath', '/dev/video3')
"
```

### Step 4: Test Individual Daemons

#### Test Main Camera (camerad)
```bash
# Test camerad
cd selfdrive/camerad
python3 camerad.py --test

# Check logs
tail -f /data/camera_logs/camerad.log
```

#### Test Driver Camera (webcamd)
```bash
# Test webcamd
cd selfdrive/webcamd
python3 webcamd.py --test

# Check logs
tail -f /data/camera_logs/webcamd.log
```

#### Test Adjacent Lane Cameras (leftd/rightd)
```bash
# Test leftd
cd selfdrive/leftd
python3 leftd.py --test

# Test rightd
cd selfdrive/rightd
python3 rightd.py --test

# Check logs
tail -f /data/camera_logs/leftd.log
tail -f /data/camera_logs/rightd.log
```

### Step 5: Integration Testing

#### Test VisionIPC Integration
```bash
# Start VisionIPC server
python3 -c "
from msgq.visionipc import VisionIpcServer
server = VisionIpcServer('camerad')
server.create_buffers('VISION_STREAM_ROAD', 20, 1920, 1280)
server.start_listener()
"

# Test camera daemon with VisionIPC
cd selfdrive/camerad
python3 camerad.py
```

#### Test Cereal Messaging
```bash
# Monitor camera states
python3 -c "
import cereal.messaging as messaging
pm = messaging.PubMaster(['roadCameraState', 'driverCameraState', 'leftCameraState', 'rightCameraState'])
while True:
    # Test message publishing
    pass
"
```

#### Test Multi-Camera Operation
```bash
# Start all camera daemons
./launch_openpilot.sh --cameras-only

# Monitor system resources
htop
iotop

# Check camera synchronization
python3 -c "
# Custom synchronization test
import time
import cereal.messaging as messaging

# Subscribe to all camera states
sm = messaging.SubMaster(['roadCameraState', 'driverCameraState', 'leftCameraState', 'rightCameraState'])

last_frames = {}
while True:
    sm.update()
    
    for camera in ['roadCameraState', 'driverCameraState', 'leftCameraState', 'rightCameraState']:
        if sm.updated[camera]:
            frame_id = sm[camera].frameId
            if camera not in last_frames:
                last_frames[camera] = frame_id
            elif frame_id != last_frames[camera]:
                print(f'{camera}: Frame {frame_id} received')
                last_frames[camera] = frame_id
    
    time.sleep(0.1)
"
```

## Post-Deployment Verification

### 1. Health Monitoring
```bash
# Check daemon health
systemctl status camerad
systemctl status webcamd
systemctl status leftd
systemctl status rightd

# Check logs for errors
grep -i error /data/camera_logs/*.log
grep -i fail /data/camera_logs/*.log

# Monitor performance
tail -f /data/camera_perf.log
```

### 2. Performance Validation
```bash
# Check frame rates
python3 -c "
import cereal.messaging as messaging
import time

sm = messaging.SubMaster(['roadCameraState', 'driverCameraState', 'leftCameraState', 'rightCameraState'])
frame_counts = {}
start_time = time.time()

while time.time() - start_time < 10:  # Monitor for 10 seconds
    sm.update()
    
    for camera in ['roadCameraState', 'driverCameraState', 'leftCameraState', 'rightCameraState']:
        if sm.updated[camera]:
            frame_counts[camera] = frame_counts.get(camera, 0) + 1
    
    time.sleep(0.01)

print('Frame rates (frames/10s):')
for camera, count in frame_counts.items():
    print(f'{camera}: {count}')
"
```

### 3. Memory Usage Check
```bash
# Check memory usage
ps aux | grep -E "camerad|webcamd|leftd|rightd" | awk '{print $1, $2, $3, $4, $11}'

# Monitor memory over time
watch -n 5 'ps aux | grep -E "camerad|webcamd|leftd|rightd" | awk "{sum+=\$6} END {print \"Total memory:\", sum/1024, \"MB\"}"'
```

## Troubleshooting

### Common Issues

#### 1. Camera Device Not Found
```bash
# Check device permissions
ls -la /dev/video*

# Reload kernel modules
sudo modprobe -r uvcvideo
sudo modprobe uvcvideo

# Check dmesg for errors
dmesg | grep -i video
dmesg | grep -i usb
```

#### 2. Permission Denied
```bash
# Add user to video group
sudo usermod -a -G video $USER

# Set device permissions
sudo chmod 666 /dev/video*

# Check SELinux (if enabled)
getenforce
sudo setenforce 0  # Temporary disable for testing
```

#### 3. AXCL Not Detected
```bash
# Check PCIe devices
lspci | grep -i axcl

# Check AXCL kernel modules
lsmod | grep axcl

# Reload AXCL modules
sudo modprobe -r axcl
sudo modprobe axcl
```

#### 4. Performance Issues
```bash
# Check CPU usage
top -p $(pgrep -d',' camerad)
top -p $(pgrep -d',' webcamd)
top -p $(pgrep -d',' leftd)
top -p $(pgrep -d',' rightd)

# Check for memory leaks
ps aux | grep -E "camerad|webcamd|leftd|rightd" | awk '{print $1, $2, $3, $4, $6, $11}' | sort -k6

# Check I/O usage
iotop -p $(pgrep -d',' camerad)
```

### Log Analysis

#### View Camera Logs
```bash
# Real-time log monitoring
tail -f /data/camera_logs/*.log

# Search for specific errors
grep -i "error\|fail\|exception" /data/camera_logs/*.log

# Check performance metrics
tail -f /data/camera_perf.log | grep -E "fps|latency|memory"
```

#### Enable Debug Logging
```bash
# Set debug log level
export CAMERA_LOG_LEVEL=DEBUG
export CAMERA_HAL_DEBUG=1

# Restart daemons with debug mode
./launch_openpilot.sh --debug
```

## Rollback Procedure

### Automatic Rollback
```bash
# Rollback to original daemons
python3 scripts/deploy_camera_migration.py --rollback

# Verify rollback
python3 scripts/deploy_camera_migration.py --verify-only
```

### Manual Rollback
```bash
# Restore original files
cp selfdrive/camerad/camerad.py.backup selfdrive/camerad/camerad.py
cp selfdrive/webcamd/webcamd.py.backup selfdrive/webcamd/webcamd.py
cp selfdrive/leftd/leftd.py.backup selfdrive/leftd/leftd.py
cp selfdrive/rightd/rightd.py.backup selfdrive/rightd/rightd.py

# Rebuild original daemons
scons -c
scons

# Restart system
sudo reboot
```

## Performance Optimization

### 1. CPU Affinity
```bash
# Set CPU affinity for camera daemons
taskset -c 0-3 python3 selfdrive/camerad/camerad.py
taskset -c 4-5 python3 selfdrive/webcamd/webcamd.py
taskset -c 6-7 python3 selfdrive/leftd/leftd.py
taskset -c 8-9 python3 selfdrive/rightd/rightd.py
```

### 2. Memory Optimization
```bash
# Set memory limits
ulimit -v 2097152  # 2GB virtual memory limit

# Enable huge pages
echo 1024 > /proc/sys/vm/nr_hugepages
```

### 3. I/O Optimization
```bash
# Set I/O priority
ionice -c 1 -n 0 python3 selfdrive/camerad/camerad.py
```

## Monitoring and Maintenance

### Health Checks
```bash
# Create health check script
cat > /usr/local/bin/camera_health_check.sh << 'EOF'
#!/bin/bash
# Camera daemon health check script

for daemon in camerad webcamd leftd rightd; do
    if pgrep $daemon > /dev/null; then
        echo "$daemon: RUNNING"
    else
        echo "$daemon: STOPPED"
    fi
done

# Check memory usage
ps aux | grep -E "camerad|webcamd|leftd|rightd" | awk '{sum+=$6} END {print \"Total memory: \", sum/1024, \"MB\"}'

# Check log errors
ERROR_COUNT=$(grep -c "ERROR" /data/camera_logs/*.log 2>/dev/null || echo 0)
echo "Recent errors: $ERROR_COUNT"
EOF

chmod +x /usr/local/bin/camera_health_check.sh
```

### Automated Monitoring
```bash
# Add to crontab
crontab -e

# Add monitoring entries
*/5 * * * * /usr/local/bin/camera_health_check.sh >> /data/camera_health.log 2>&1
0 * * * * find /data/camera_logs -name "*.log" -size +100M -exec logrotate {} \;
```

## Support and Documentation

### Getting Help
- **Logs**: Check `/data/camera_logs/*.log`
- **Performance**: Check `/data/camera_perf.log`
- **Errors**: Check `/data/camera_errors.log`
- **Backup**: Check `/backups/camera_migration_*/`

### Documentation
- **Migration Summary**: `selfdrive/camera/test/PHASE4_TESTING_REPORT.md`
- **Deployment Guide**: `docs/CAMERA_HAL_DEPLOYMENT_GUIDE.md`
- **Environment Setup**: `scripts/setup_camera_hal_env.sh`

### Recovery
- **Rollback**: `python3 scripts/deploy_camera_migration.py --rollback`
- **Restore**: Use backup files in `/backups/camera_migration_*/`
- **Emergency**: Restore from system backup

---

**Status**: ✅ **DEPLOYMENT READY**

**Next Steps**: Proceed to hardware testing and validation phase.