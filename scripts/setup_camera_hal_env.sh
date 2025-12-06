#!/bin/bash
"""
Environment setup script for unified Camera HAL.
Configures environment variables and system settings for migrated camera daemons.
"""

set -e

# Script configuration
SCRIPT_NAME="$(basename "$0")"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Logging functions
log_info() {
    echo -e "${BLUE}[INFO]${NC} $1"
}

log_success() {
    echo -e "${GREEN}[SUCCESS]${NC} $1"
}

log_warning() {
    echo -e "${YELLOW}[WARNING]${NC} $1"
}

log_error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

# Camera HAL Configuration
camera_hal_config() {
    log_info "Configuring unified Camera HAL environment..."
    
    # Core camera HAL settings
    export CAMERA_HAL_ENABLED="1"
    export CAMERA_HAL_VERSION="unified_v1.0"
    export CAMERA_HAL_LOG_LEVEL="INFO"
    export CAMERA_HAL_DEBUG="0"
    
    # Performance tuning
    export CAMERA_HAL_BUFFER_COUNT="4"
    export CAMERA_HAL_MEMORY_STRATEGY="zero_copy"
    export CAMERA_HAL_THREAD_PRIORITY="high"
    
    log_success "Camera HAL core configuration set"
}

# Camera-specific configurations
camera_specific_config() {
    log_info "Configuring camera-specific settings..."
    
    # Main road camera (camerad)
    export CAMERAD_DEVICE_PATH="/dev/video0"
    export CAMERAD_WIDTH="1920"
    export CAMERAD_HEIGHT="1280"
    export CAMERAD_FPS="20"
    export CAMERAD_HAL_BACKEND="ar0231"
    export CAMERAD_PIXEL_FORMAT="NV12"
    export CAMERAD_MEMORY_TYPE="dma"
    
    # Driver monitoring camera (webcamd)
    export WEBCAMD_DEVICE_PATH="/dev/video1"
    export WEBCAMD_WIDTH="640"
    export WEBCAMD_HEIGHT="480"
    export WEBCAMD_FPS="15"
    export WEBCAMD_HAL_BACKEND="uvc"
    export WEBCAMD_PIXEL_FORMAT="YUYV"
    export WEBCAMD_MEMORY_TYPE="default"
    
    # Left adjacent lane camera (leftd)
    export LEFT_CAMERA_PATH="/dev/video2"
    export LEFT_CAMERA_WIDTH="1280"
    export LEFT_CAMERA_HEIGHT="720"
    export LEFT_CAMERA_FPS="20"
    export LEFTD_HAL_BACKEND="uvc"
    export LEFTD_PIXEL_FORMAT="YUYV"
    export LEFTD_MEMORY_TYPE="default"
    
    # Right adjacent lane camera (rightd)
    export RIGHT_CAMERA_PATH="/dev/video3"
    export RIGHT_CAMERA_WIDTH="1280"
    export RIGHT_CAMERA_HEIGHT="720"
    export RIGHT_CAMERA_FPS="20"
    export RIGHTD_HAL_BACKEND="uvc"
    export RIGHTD_PIXEL_FORMAT="YUYV"
    export RIGHTD_MEMORY_TYPE="default"
    
    log_success "Camera-specific configurations set"
}

# AXCL PCIe acceleration configuration
axcl_config() {
    log_info "Configuring AXCL PCIe acceleration..."
    
    # Core AXCL settings
    export AXCL_ENABLED="1"
    export AXCL_PCIE_DEVICE="auto"
    export AXCL_LOG_LEVEL="INFO"
    export AXCL_DEBUG_MODE="0"
    
    # Performance tuning
    export AXCL_BATCH_SIZE="1"
    export AXCL_NUM_THREADS="4"
    export AXCL_MEMORY_POOL_SIZE="512"
    export AXCL_COMPUTE_UNIT="auto"
    
    # Model configurations
    export CAMERAD_YOLO_MODEL_ID="road_yolo"
    export CAMERAD_DEPTH_MODEL_ID="road_depth"
    export WEBCAMD_YOLO_MODEL_ID="driver_yolo"
    export WEBCAMD_DEPTH_MODEL_ID="driver_depth"
    export LEFTD_YOLO_MODEL_ID="blindspot_yolo"
    export LEFTD_DEPTH_MODEL_ID="blindspot_depth"
    export RIGHTD_YOLO_MODEL_ID="blindspot_yolo"
    export RIGHTD_DEPTH_MODEL_ID="blindspot_depth"
    
    log_success "AXCL PCIe acceleration configured"
}

# System resource configuration
system_resource_config() {
    log_info "Configuring system resources..."
    
    # Memory settings
    export CAMERA_MEMORY_LIMIT="2G"
    export CAMERA_SHARED_MEMORY_SIZE="256M"
    export CAMERA_DMA_BUFFER_SIZE="32M"
    
    # CPU affinity settings
    export CAMERAD_CPU_AFFINITY="0-3"
    export WEBCAMD_CPU_AFFINITY="4-5"
    export LEFTD_CPU_AFFINITY="6-7"
    export RIGHTD_CPU_AFFINITY="8-9"
    
    # I/O priority settings
    export CAMERA_IONICE_CLASS="1"
    export CAMERA_IONICE_LEVEL="0"
    
    # Real-time scheduling
    export CAMERA_SCHED_POLICY="SCHED_FIFO"
    export CAMERA_SCHED_PRIORITY="50"
    
    log_success "System resource configuration set"
}

# V4L2 and kernel module configuration
v4l2_config() {
    log_info "Configuring V4L2 and kernel modules..."
    
    # V4L2 settings
    export V4L2_BUFFER_COUNT="4"
    export V4L2_BUFFER_TYPE="V4L2_BUF_TYPE_VIDEO_CAPTURE"
    export V4L2_MEMORY_TYPE="V4L2_MEMORY_MMAP"
    export V4L2_PIXEL_FORMAT="V4L2_PIX_FMT_NV12"
    
    # Kernel module settings
    export V4L2_LOOPBACK_DEVICES="4"
    export V4L2_LOOPBACK_VIDEO_NR="10,11,12,13"
    export V4L2_LOOPBACK_CARD_LABEL="OpenPilot Camera %d"
    
    # USB camera settings
    export USB_BUFFER_SIZE="2M"
    export USB_URB_BUFFER_SIZE="1M"
    export USB_MAX_PACKET_SIZE="3072"
    
    log_success "V4L2 and kernel module configuration set"
}

# Logging and debugging configuration
logging_config() {
    log_info "Configuring logging and debugging..."
    
    # General logging
    export CAMERA_LOG_LEVEL="INFO"
    export CAMERA_LOG_FORMAT="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
    export CAMERA_LOG_FILE="/data/camera_hal.log"
    export CAMERA_LOG_MAX_SIZE="100M"
    export CAMERA_LOG_BACKUP_COUNT="5"
    
    # Daemon-specific logging
    export CAMERAD_LOG_LEVEL="INFO"
    export WEBCAMD_LOG_LEVEL="INFO"
    export LEFTD_LOG_LEVEL="INFO"
    export RIGHTD_LOG_LEVEL="INFO"
    
    # Performance logging
    export CAMERA_PERF_LOGGING="1"
    export CAMERA_PERF_INTERVAL="10"
    export CAMERA_PERF_FILE="/data/camera_perf.log"
    
    # Debug settings
    export CAMERA_DEBUG_MODE="0"
    export CAMERA_DEBUG_DUMP_FRAMES="0"
    export CAMERA_DEBUG_SAVE_RAW="0"
    
    log_success "Logging and debugging configuration set"
}

# Health monitoring configuration
health_monitoring_config() {
    log_info "Configuring health monitoring..."
    
    # Health check settings
    export CAMERA_HEALTH_CHECK_INTERVAL="5"
    export CAMERA_HEALTH_CHECK_TIMEOUT="10"
    export CAMERA_HEALTH_RESTART_THRESHOLD="3"
    export CAMERA_HEALTH_RESTART_COOLDOWN="30"
    
    # Performance monitoring
    export CAMERA_PERF_MONITOR_INTERVAL="1"
    export CAMERA_PERF_ALERT_THRESHOLD="0.8"
    export CAMERA_PERF_METRICS="fps,latency,memory,cpu"
    
    # Error monitoring
    export CAMERA_ERROR_MONITOR_ENABLED="1"
    export CAMERA_ERROR_LOG_FILE="/data/camera_errors.log"
    export CAMERA_ERROR_ALERT_THRESHOLD="5"
    
    # Temperature monitoring
    export CAMERA_TEMP_MONITOR_ENABLED="1"
    export CAMERA_TEMP_ALERT_THRESHOLD="80"
    export CAMERA_TEMP_SHUTDOWN_THRESHOLD="90"
    
    log_success "Health monitoring configuration set"
}

# Network and IPC configuration
network_config() {
    log_info "Configuring network and IPC..."
    
    # VisionIPC settings
    export VISION_IPC_BUFFER_COUNT="20"
    export VISION_IPC_BUFFER_SIZE="auto"
    export VISION_IPC_TIMEOUT_MS="100"
    export VISION_IPC_RECONNECT_INTERVAL="5"
    
    # Messaging settings
    export MSGQ_BUFFER_SIZE="1024"
    export MSGQ_MAX_MESSAGES="1000"
    export MSGQ_TIMEOUT_MS="50"
    
    # Network settings
    export CAMERA_NETWORK_INTERFACE="eth0"
    export CAMERA_NETWORK_PRIORITY="6"
    export CAMERA_NETWORK_BANDWIDTH="1000"
    
    log_success "Network and IPC configuration set"
}

# Security and permissions
security_config() {
    log_info "Configuring security and permissions..."
    
    # File permissions
    export CAMERA_UMASK="0022"
    export CAMERA_FILE_MODE="0644"
    export CAMERA_DIR_MODE="0755"
    
    # User/group settings
    export CAMERA_USER="comma"
    export CAMERA_GROUP="comma"
    export CAMERA_SUPPLEMENTARY_GROUPS="video,i2c,gpio"
    
    # Capabilities
    export CAMERA_CAPABILITIES="cap_sys_nice,cap_ipc_lock,cap_net_raw"
    
    # SELinux context (if applicable)
    export CAMERA_SELINUX_CONTEXT="u:r:comma:camera"
    
    log_success "Security and permissions configured"
}

# Environment validation
validate_environment() {
    log_info "Validating environment..."
    
    # Check required devices
    local required_devices=(
        "/dev/video0"
        "/dev/video1"
        "/dev/video2"
        "/dev/video3"
    )
    
    for device in "${required_devices[@]}"; do
        if [[ -e "$device" ]]; then
            log_success "Camera device $device found"
        else
            log_warning "Camera device $device not found (may be optional)"
        fi
    done
    
    # Check kernel modules
    local required_modules=(
        "v4l2_common"
        "videodev"
        "uvcvideo"
    )
    
    for module in "${required_modules[@]}"; do
        if lsmod | grep -q "^$module"; then
            log_success "Kernel module $module loaded"
        else
            log_warning "Kernel module $module not loaded"
        fi
    done
    
    # Check system resources
    local available_memory=$(free -m | awk 'NR==2{print $7}')
    if [[ $available_memory -gt 1024 ]]; then
        log_success "Sufficient memory available: ${available_memory}MB"
    else
        log_warning "Low available memory: ${available_memory}MB"
    fi
    
    # Check disk space
    local available_space=$(df -m /data | awk 'NR==2{print $4}')
    if [[ $available_space -gt 5120 ]]; then
        log_success "Sufficient disk space available: ${available_space}MB"
    else
        log_warning "Low disk space: ${available_space}MB"
    fi
    
    log_success "Environment validation completed"
}

# Create runtime directories
create_runtime_directories() {
    log_info "Creating runtime directories..."
    
    local directories=(
        "/data/camera_logs"
        "/data/camera_dumps"
        "/data/camera_perf"
        "/tmp/camera_hal"
        "/var/run/camera"
    )
    
    for dir in "${directories[@]}"; do
        if [[ ! -d "$dir" ]]; then
            mkdir -p "$dir"
            chmod 755 "$dir"
            log_success "Created directory: $dir"
        fi
    done
    
    log_success "Runtime directories created"
}

# Main setup function
main() {
    log_info "🚀 Starting unified Camera HAL environment setup"
    log_info "Project root: $PROJECT_ROOT"
    
    # Run all configuration steps
    camera_hal_config
    camera_specific_config
    axcl_config
    system_resource_config
    v4l2_config
    logging_config
    health_monitoring_config
    network_config
    security_config
    
    # Validation and setup
    validate_environment
    create_runtime_directories
    
    log_success "🎉 Unified Camera HAL environment setup completed successfully!"
    
    # Summary
    log_info "📊 Configuration Summary:"
    log_info "   Camera HAL Version: $CAMERA_HAL_VERSION"
    log_info "   AXCL Acceleration: $AXCL_ENABLED"
    log_info "   Main Camera: $CAMERAD_DEVICE_PATH ($CAMERAD_WIDTHx$CAMERAD_HEIGHT@$CAMERAD_FPS)"
    log_info "   Driver Camera: $WEBCAMD_DEVICE_PATH ($WEBCAMD_WIDTHx$WEBCAMD_HEIGHT@$WEBCAMD_FPS)"
    log_info "   Left Camera: $LEFT_CAMERA_PATH ($LEFT_CAMERA_WIDTHx$LEFT_CAMERA_HEIGHT@$LEFT_CAMERA_FPS)"
    log_info "   Right Camera: $RIGHT_CAMERA_PATH ($RIGHT_CAMERA_WIDTHx$RIGHT_CAMERA_HEIGHT@$RIGHT_CAMERA_FPS)"
    log_info "   Log Level: $CAMERA_LOG_LEVEL"
    log_info "   Debug Mode: $CAMERA_DEBUG_MODE"
    
    # Export all variables for child processes
    export -f log_info log_success log_warning log_error
    export -f camera_hal_config camera_specific_config axcl_config
    export -f system_resource_config v4l2_config logging_config
    export -f health_monitoring_config network_config security_config
    export -f validate_environment create_runtime_directories
    
    # Return success
    return 0
}

# Script execution
if [[ "${BASH_SOURCE[0]}" == "${0}" ]]; then
    # Only run main if script is executed directly
    main "$@"
fi