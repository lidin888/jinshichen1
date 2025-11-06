# CAN Performance Monitoring System - Production Deployment Guide

## Overview

This guide provides comprehensive instructions for deploying the CAN Performance Monitoring System in production environments, with specific focus on RK3588 hardware optimization and <1ms latency monitoring capabilities.

## System Requirements

### Hardware Requirements

#### Minimum Requirements
- **CPU**: RK3588 (8-core ARM Cortex-A76/A55)
- **Memory**: 4GB LPDDR4X RAM
- **Storage**: 32GB eMMC or NVMe SSD
- **CAN Interfaces**: 3x CAN FD controllers (integrated)
- **Network**: Gigabit Ethernet for remote monitoring

#### Recommended Requirements
- **CPU**: RK3588 with active cooling
- **Memory**: 8GB LPDDR4X RAM
- **Storage**: 64GB NVMe SSD
- **CAN Interfaces**: 3x CAN FD with galvanic isolation
- **Network**: Dual Gigabit Ethernet with redundancy

### Software Requirements

#### Operating System
- **Distribution**: Ubuntu 20.04 LTS or Debian 11
- **Kernel**: Real-time kernel (PREEMPT_RT) recommended
- **Architecture**: ARM64 (aarch64)

#### Dependencies
```bash
# Core dependencies
sudo apt update
sudo apt install -y python3 python3-pip python3-venv
sudo apt install -y build-essential cmake git

# Real-time dependencies
sudo apt install -y rt-tests stress-ng

# CAN utilities
sudo apt install -y can-utils iproute2

# Performance monitoring
sudo apt install -y linux-tools-generic linux-perf
```

## Installation Guide

### 1. System Preparation

#### Kernel Configuration
```bash
# Check current kernel
uname -r

# Install real-time kernel (optional but recommended)
sudo apt install -y linux-image-$(uname -r)-rt-amd64

# Configure kernel parameters
echo "kernel.sched_rt_runtime_us = 950000" | sudo tee -a /etc/sysctl.conf
echo "kernel.sched_rt_period_us = 1000000" | sudo tee -a /etc/sysctl.conf
sudo sysctl -p
```

#### CAN Interface Setup
```bash
# Enable CAN interfaces
sudo modprobe can
sudo modprobe can_raw
sudo modprobe can_dev
sudo modprobe mttcan  # For TI CAN controllers

# Configure CAN interfaces
sudo ip link set can0 type can bitrate 1000000
sudo ip link set can1 type can bitrate 500000
sudo ip link set can2 type can bitrate 250000

# Bring up interfaces
sudo ip link set up can0
sudo ip link set up can1
sudo ip link set up can2

# Verify configuration
ip -details link show can0
```

### 2. Python Environment Setup

#### Virtual Environment
```bash
# Create virtual environment
python3 -m venv /opt/can-performance
source /opt/can-performance/bin/activate

# Upgrade pip
pip install --upgrade pip setuptools wheel

# Install Python dependencies
pip install numpy psutil pyserial
pip install cereal-messaging capnp

# Install optional UI dependencies
pip install PyQt5 pyqtgraph
```

#### System-wide Installation
```bash
# Copy source code
sudo mkdir -p /opt/can-performance/src
sudo cp -r selfdrive/can/performance/* /opt/can-performance/src/
sudo cp -r cereal /opt/can-performance/
sudo cp -r opendbc /opt/can-performance/

# Set permissions
sudo chown -R root:root /opt/can-performance
sudo chmod -R 755 /opt/can-performance
```

### 3. Configuration

#### System Configuration File
Create `/etc/can-performance.conf`:

```ini
[system]
bus_count = 3
update_rate_hz = 10
log_level = INFO
log_file = /var/log/can-performance.log

[can_buses]
bus0_speed = 1000000
bus1_speed = 500000
bus2_speed = 250000

[performance]
performance_window = 1.0
target_precision_ns = 100
alert_threshold_ms = 0.5
max_samples_per_message = 1000

[rk3588]
can_controller_ids = 0,1,2
hardware_polling_rate = 100
simulate_hardware = false

[ui]
enable_ui = false
use_dark_theme = true
max_messages_display = 20

[logging]
log_level = INFO
log_file = /var/log/can-performance.log
max_log_size_mb = 100
log_rotation_count = 5
```

#### Environment Variables
```bash
# Add to /etc/environment
echo 'CAN_PERFORMANCE_CONFIG=/etc/can-performance.conf' | sudo tee -a /etc/environment
echo 'CAN_PERFORMANCE_LOG_LEVEL=INFO' | sudo tee -a /etc/environment
```

### 4. Service Installation

#### Systemd Service
Create `/etc/systemd/system/can-performance.service`:

```ini
[Unit]
Description=CAN Performance Monitoring System
After=network.target can0.service can1.service can2.service
Wants=can0.service can1.service can2.service

[Service]
Type=simple
User=root
WorkingDirectory=/opt/can-performance
Environment=PYTHONPATH=/opt/can-performance/src
ExecStart=/opt/can-performance/bin/python3 /opt/can-performance/src/can_performance_main.py --config /etc/can-performance.conf --daemon
ExecReload=/bin/kill -HUP $MAINPID
Restart=always
RestartSec=5
StandardOutput=journal
StandardError=journal

# Security settings
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true
ReadWritePaths=/var/log /tmp

# Resource limits
LimitNOFILE=65536
LimitNPROC=32
MemoryMax=512M
CPUQuota=50%

# Real-time priorities
CPUSchedulingPolicy=fifo
CPUSchedulingPriority=50

[Install]
WantedBy=multi-user.target
```

#### Service Management
```bash
# Reload systemd
sudo systemctl daemon-reload

# Enable service
sudo systemctl enable can-performance

# Start service
sudo systemctl start can-performance

# Check status
sudo systemctl status can-performance

# View logs
sudo journalctl -u can-performance -f
```

## Performance Optimization

### 1. CPU Affinity and Isolation

#### CPU Isolation
```bash
# Add to /etc/default/grub
GRUB_CMDLINE_LINUX_DEFAULT="... isolcpus=2,3 nohz_full=2,3 rcu_nocbs=2,3"

# Update grub
sudo update-grub
sudo reboot
```

#### CPU Affinity Configuration
```bash
# Create CPU affinity script /opt/can-performance/bin/set_affinity.sh
#!/bin/bash
# Set CPU affinity for CAN performance monitoring
# Pin monitoring threads to isolated cores (2,3)

echo "Setting CPU affinity for CAN performance monitoring..."

# Find CAN performance process
PID=$(pgrep -f "can_performance_main.py")
if [ -n "$PID" ]; then
    taskset -pc 2,3 $PID
    echo "Set CPU affinity for PID $PID to cores 2,3"
fi

# Set interrupt affinity for CAN controllers
echo 4 > /proc/irq/32/smp_affinity  # CAN0 interrupt
echo 8 > /proc/irq/33/smp_affinity  # CAN1 interrupt
echo 10 > /proc/irq/34/smp_affinity # CAN2 interrupt
```

### 2. Memory Optimization

#### Huge Pages
```bash
# Enable huge pages
echo 512 > /proc/sys/vm/nr_hugepages

# Add to /etc/sysctl.conf
echo "vm.nr_hugepages = 512" | sudo tee -a /etc/sysctl.conf

# Mount huge pages
mkdir -p /mnt/huge
mount -t hugetlbfs nodev /mnt/huge
```

#### Memory Locking
```python
# Add to can_performance_main.py
import ctypes
import resource

# Lock memory to prevent swapping
def lock_memory():
    libc = ctypes.CDLL("libc.so.6")
    MCL_CURRENT = 1
    MCL_FUTURE = 2
    
    # Lock current and future memory allocations
    libc.mlockall(MCL_CURRENT | MCL_FUTURE)
    
    # Increase memory limits
    resource.setrlimit(resource.RLIMIT_MEMLOCK, 
                      (resource.RLIM_INFINITY, resource.RLIM_INFINITY))
```

### 3. Real-time Scheduling

#### Priority Configuration
```bash
# Set real-time priorities in service file
[Service]
CPUSchedulingPolicy=fifo
CPUSchedulingPriority=90
Nice=-20

# Or use chrt command
sudo chrt -f -p 90 $(pgrep -f "can_performance_main.py")
```

#### Interrupt Priorities
```bash
# Configure interrupt priorities
echo 90 > /proc/irq/32/rt_priority  # CAN0
echo 90 > /proc/irq/33/rt_priority  # CAN1  
echo 90 > /proc/irq/34/rt_priority  # CAN2
```

### 4. Kernel Parameters

#### Network and CAN Tuning
```bash
# Add to /etc/sysctl.conf

# Network optimization
net.core.rmem_max = 134217728
net.core.wmem_max = 134217728
net.core.rmem_default = 134217728
net.core.wmem_default = 134217728

# CAN bus optimization
net.core.netdev_max_backlog = 5000
net.core.netdev_budget = 600

# Real-time optimization
kernel.sched_rt_runtime_us = 950000
kernel.sched_rt_period_us = 1000000
kernel.hz = 1000
```

## Monitoring and Alerting

### 1. Health Monitoring

#### Health Check Script
Create `/opt/can-performance/bin/health_check.sh`:

```bash
#!/bin/bash
# CAN Performance System Health Check

LOG_FILE="/var/log/can-performance-health.log"
ALERT_EMAIL="admin@example.com"

# Check if service is running
if ! systemctl is-active --quiet can-performance; then
    echo "$(date): CRITICAL - CAN performance service not running" >> $LOG_FILE
    echo "Service down" | mail -s "CAN Performance Alert" $ALERT_EMAIL
    exit 1
fi

# Check memory usage
MEMORY_USAGE=$(ps aux | grep "can_performance_main.py" | grep -v grep | awk '{print $4}')
if (( $(echo "$MEMORY_USAGE > 80" | bc -l) )); then
    echo "$(date): WARNING - High memory usage: $MEMORY_USAGE%" >> $LOG_FILE
fi

# Check CPU usage
CPU_USAGE=$(ps aux | grep "can_performance_main.py" | grep -v grep | awk '{print $3}')
if (( $(echo "$CPU_USAGE > 70" | bc -l) )); then
    echo "$(date): WARNING - High CPU usage: $CPU_USAGE%" >> $LOG_FILE
fi

# Check log for errors
ERROR_COUNT=$(grep -c "ERROR" /var/log/can-performance.log 2>/dev/null || echo 0)
if [ $ERROR_COUNT -gt 10 ]; then
    echo "$(date): WARNING - High error count: $ERROR_COUNT" >> $LOG_FILE
fi

echo "$(date): Health check passed" >> $LOG_FILE
```

#### Cron Job Setup
```bash
# Add to crontab
*/5 * * * * /opt/can-performance/bin/health_check.sh
```

### 2. Performance Metrics Collection

#### Metrics Export Script
Create `/opt/can-performance/bin/export_metrics.sh`:

```bash
#!/bin/bash
# Export CAN performance metrics

METRICS_DIR="/var/lib/can-performance/metrics"
TIMESTAMP=$(date +%Y%m%d_%H%M%S)

mkdir -p $METRICS_DIR

# Get system metrics
echo "# CAN Performance Metrics - $TIMESTAMP" > $METRICS_DIR/metrics_$TIMESTAMP.txt
echo "timestamp=$(date +%s)" >> $METRICS_DIR/metrics_$TIMESTAMP.txt

# CPU and memory usage
PID=$(pgrep -f "can_performance_main.py")
if [ -n "$PID" ]; then
    echo "cpu_percent=$(ps -p $PID -o %cpu --no-headers | tr -d ' ')" >> $METRICS_DIR/metrics_$TIMESTAMP.txt
    echo "memory_percent=$(ps -p $PID -o %mem --no-headers | tr -d ' ')" >> $METRICS_DIR/metrics_$TIMESTAMP.txt
    echo "memory_rss=$(ps -p $PID -o rss --no-headers | tr -d ' ')" >> $METRICS_DIR/metrics_$TIMESTAMP.txt
fi

# CAN bus statistics
for bus in can0 can1 can2; do
    if [ -e "/sys/class/net/$bus/statistics/rx_packets" ]; then
        echo "${bus}_rx_packets=$(cat /sys/class/net/$bus/statistics/rx_packets)" >> $METRICS_DIR/metrics_$TIMESTAMP.txt
        echo "${bus}_tx_packets=$(cat /sys/class/net/$bus/statistics/tx_packets)" >> $METRICS_DIR/metrics_$TIMESTAMP.txt
        echo "${bus}_rx_errors=$(cat /sys/class/net/$bus/statistics/rx_errors)" >> $METRICS_DIR/metrics_$TIMESTAMP.txt
        echo "${bus}_tx_errors=$(cat /sys/class/net/$bus/statistics/tx_errors)" >> $METRICS_DIR/metrics_$TIMESTAMP.txt
    fi
done

# Compress old metrics
find $METRICS_DIR -name "metrics_*.txt" -mtime +7 -exec gzip {} \;
```

### 3. Grafana Integration

#### Prometheus Exporter
Create `/opt/can-performance/bin/prometheus_exporter.py`:

```python
#!/usr/bin/env python3
"""Prometheus exporter for CAN performance metrics"""

import time
import json
from prometheus_client import start_http_server, Gauge, Counter, Histogram
import cereal.messaging as messaging

# Metrics definitions
can_messages_total = Counter('can_messages_total', 'Total CAN messages processed', ['bus', 'address'])
can_latency_ms = Histogram('can_latency_ms', 'CAN message latency in milliseconds', ['bus', 'address'])
can_bus_utilization = Gauge('can_bus_utilization_percent', 'CAN bus utilization percentage', ['bus'])
can_error_rate = Gauge('can_error_rate_percent', 'CAN error rate percentage', ['bus'])
can_interrupt_rate = Gauge('can_interrupt_rate_hz', 'CAN interrupt rate in Hz', ['core'])
can_temperature_celsius = Gauge('can_temperature_celsius', 'CAN controller temperature', ['core'])

class CanMetricsExporter:
    def __init__(self, port=9100):
        self.port = port
        self.running = False
        
    def start(self):
        """Start the Prometheus exporter"""
        self.running = True
        start_http_server(self.port)
        
        # Subscribe to performance messages
        self.perf_sock = messaging.sub_sock('canPerformance')
        self.rk3588_perf_sock = messaging.sub_sock('rk3588CanPerformance')
        self.latency_sock = messaging.sub_sock('canLatency')
        
        print(f"Prometheus exporter started on port {self.port}")
        
        while self.running:
            self._update_metrics()
            time.sleep(1.0)
            
    def _update_metrics(self):
        """Update Prometheus metrics"""
        # Process CAN performance data
        can_msgs = messaging.drain_sock(self.perf_sock, wait_for_one=False)
        for msg in can_msgs:
            if msg.which() == 'canPerformance':
                for bus_metric in msg.canPerformance.busMetrics:
                    bus_id = str(bus_metric.busId)
                    can_bus_utilization.labels(bus=bus_id).set(bus_metric.busUtilization)
                    can_error_rate.labels(bus=bus_id).set(bus_metric.errorRate)
                    
                for msg_metric in msg.canPerformance.messageMetrics:
                    bus_id = str(msg_metric.busId)
                    address = hex(msg_metric.address)
                    can_messages_total.labels(bus=bus_id, address=address).inc(msg_metric.messageCount)
                    
        # Process RK3588 hardware data
        rk3588_msgs = messaging.drain_sock(self.rk3588_perf_sock, wait_for_one=False)
        for msg in rk3588_msgs:
            if msg.which() == 'rk3588CanPerformance':
                for core_metric in msg.rk3588CanPerformance.coreMetrics:
                    core_id = str(core_metric.coreId)
                    can_interrupt_rate.labels(core=core_id).set(core_metric.interruptRate)
                    
        # Process latency data
        latency_msgs = messaging.drain_sock(self.latency_sock, wait_for_one=False)
        for msg in latency_msgs:
            if msg.which() == 'canLatency':
                for msg_latency in msg.canLatency.messageLatencies:
                    bus_id = str(msg_latency.busId)
                    address = hex(msg_latency.messageAddress)
                    latency_ms = msg_latency.avgLatencyNs / 1_000_000.0
                    can_latency_ms.labels(bus=bus_id, address=address).observe(latency_ms)

if __name__ == "__main__":
    exporter = CanMetricsExporter(port=9100)
    exporter.start()
```

#### Grafana Dashboard
Create `/opt/can-performance/grafana/dashboard.json`:

```json
{
  "dashboard": {
    "title": "CAN Performance Monitoring",
    "panels": [
      {
        "title": "CAN Bus Utilization",
        "type": "graph",
        "targets": [
          {
            "expr": "can_bus_utilization_percent",
            "legendFormat": "Bus {{bus}}"
          }
        ],
        "yAxes": [
          {
            "max": 100,
            "unit": "percent"
          }
        ]
      },
      {
        "title": "CAN Message Rate",
        "type": "graph",
        "targets": [
          {
            "expr": "rate(can_messages_total[1m])",
            "legendFormat": "Bus {{bus}} - Address {{address}}"
          }
        ],
        "yAxes": [
          {
            "unit": "reqps"
          }
        ]
      },
      {
        "title": "CAN Latency",
        "type": "heatmap",
        "targets": [
          {
            "expr": "can_latency_ms_bucket",
            "legendFormat": "{{le}}"
          }
        ]
      },
      {
        "title": "CAN Interrupt Rate",
        "type": "graph",
        "targets": [
          {
            "expr": "can_interrupt_rate_hz",
            "legendFormat": "Core {{core}}"
          }
        ],
        "yAxes": [
          {
            "unit": "Hz"
          }
        ]
      }
    ]
  }
}
```

## Security Considerations

### 1. Service Hardening

#### File Permissions
```bash
# Secure configuration files
sudo chmod 600 /etc/can-performance.conf
sudo chown root:root /etc/can-performance.conf

# Secure application directory
sudo chmod 755 /opt/can-performance
sudo chown -R root:root /opt/can-performance
```

#### Capabilities
```bash
# Add required capabilities to service
[Service]
AmbientCapabilities=CAP_NET_RAW CAP_NET_ADMIN CAP_SYS_NICE CAP_IPC_LOCK
CapabilityBoundingSet=CAP_NET_RAW CAP_NET_ADMIN CAP_SYS_NICE CAP_IPC_LOCK
```

### 2. Network Security

#### Firewall Configuration
```bash
# Allow only necessary ports
sudo ufw allow from 192.168.1.0/24 to any port 9100  # Prometheus
sudo ufw allow from 192.168.1.0/24 to any port 8080  # Dashboard
sudo ufw deny 9100  # Deny external access
sudo ufw deny 8080  # Deny external access
```

#### TLS Configuration
```bash
# Generate self-signed certificates
sudo openssl req -x509 -nodes -days 365 -newkey rsa:2048 \
  -keyout /etc/ssl/private/can-performance.key \
  -out /etc/ssl/certs/can-performance.crt

# Configure Prometheus with TLS
--web.tls-cert-file=/etc/ssl/certs/can-performance.crt
--web.tls-key-file=/etc/ssl/private/can-performance.key
```

## Troubleshooting

### 1. Common Issues

#### Service Won't Start
```bash
# Check service status
sudo systemctl status can-performance

# Check logs
sudo journalctl -u can-performance -n 50

# Test configuration
sudo /opt/can-performance/bin/python3 /opt/can-performance/src/can_performance_main.py --test-config
```

#### High CPU Usage
```bash
# Check CPU affinity
taskset -pc $(pgrep -f "can_performance_main.py")

# Monitor CPU usage
top -p $(pgrep -f "can_performance_main.py")

# Check for memory leaks
valgrind --tool=memcheck /opt/can-performance/bin/python3 /opt/can-performance/src/can_performance_main.py
```

#### CAN Interface Issues
```bash
# Check CAN interfaces
ip link show can0 can1 can2

# Check CAN statistics
cat /sys/class/net/can0/statistics/*

# Test CAN connectivity
candump can0
```

### 2. Performance Issues

#### High Latency
```bash
# Check interrupt affinity
cat /proc/interrupts | grep -i can

# Check CPU frequency
cat /sys/devices/system/cpu/cpu*/cpufreq/scaling_cur_freq

# Check for thermal throttling
cat /sys/class/thermal/thermal_zone*/temp
```

#### Memory Issues
```bash
# Check memory usage
ps aux | grep can_performance

# Check for memory leaks
cat /proc/$(pgrep -f "can_performance_main.py")/status | grep Vm

# Monitor memory over time
watch -n 1 'ps -o pid,vsz,rss,comm -p $(pgrep -f "can_performance_main.py")'
```

## Maintenance

### 1. Regular Maintenance Tasks

#### Daily
- Check service status: `sudo systemctl status can-performance`
- Review error logs: `sudo journalctl -u can-performance --since "1 day ago" | grep ERROR`
- Monitor resource usage: `htop` or `top`

#### Weekly
- Review performance metrics: Check Grafana dashboard
- Clean old log files: `find /var/log -name "*.log.*" -mtime +7 -delete`
- Check disk space: `df -h`

#### Monthly
- Update system packages: `sudo apt update && sudo apt upgrade`
- Review security logs: `sudo journalctl --since "1 month ago" | grep -i "fail\|error\|warning"`
- Performance audit: Run comprehensive test suite

### 2. Backup and Recovery

#### Configuration Backup
```bash
# Backup configuration
sudo tar -czf /backup/can-performance-config-$(date +%Y%m%d).tar.gz \
  /etc/can-performance.conf \
  /etc/systemd/system/can-performance.service \
  /opt/can-performance/

# Backup logs
sudo tar -czf /backup/can-performance-logs-$(date +%Y%m%d).tar.gz \
  /var/log/can-performance.log* \
  /var/lib/can-performance/
```

#### Recovery Procedures
```bash
# Restore from backup
sudo systemctl stop can-performance
sudo tar -xzf /backup/can-performance-config-latest.tar.gz -C /
sudo systemctl daemon-reload
sudo systemctl start can-performance
```

## Performance Validation

### 1. Validation Tests

Run the comprehensive test suite to validate performance:

```bash
# Run all tests
cd /opt/can-performance/src
sudo python3 test_can_performance_comprehensive.py

# Run specific benchmarks
sudo python3 -c "
from test_can_performance_comprehensive import TestPerformanceBenchmarks
import unittest

suite = unittest.TestLoader().loadTestsFromTestCase(TestPerformanceBenchmarks)
runner = unittest.TextTestRunner(verbosity=2)
result = runner.run(suite)
"
```

### 2. Performance Targets

Ensure the following performance targets are met:

- **Message Processing Rate**: >10,000 messages/second
- **Latency Precision**: <100ns measurement accuracy
- **CPU Usage**: <15% under normal load
- **Memory Usage**: <512MB total system memory
- **Response Time**: <1ms for critical alerts
- **Uptime**: >99.9% availability

## Support and Documentation

### 1. Documentation
- User Manual: `/opt/can-performance/docs/user_manual.pdf`
- API Reference: `/opt/can-performance/docs/api_reference.html`
- Troubleshooting Guide: `/opt/can-performance/docs/troubleshooting.md`

### 2. Support Contacts
- Technical Support: support@example.com
- Emergency Contact: +1-xxx-xxx-xxxx
- Documentation: docs@example.com

### 3. Updates and Patches
- Check for updates: `cd /opt/can-performance && git pull`
- Apply security patches: Follow security advisory procedures
- Version management: Use git tags for version control

---

**Note**: This deployment guide is specifically optimized for RK3588 hardware and provides production-ready configuration for <1ms CAN performance monitoring. Regular maintenance and monitoring are essential for optimal performance.