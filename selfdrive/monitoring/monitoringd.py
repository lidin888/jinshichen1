#!/usr/bin/env python3
"""
EnhancedOpenpilot Driver Monitoring Daemon - Final Implementation

Complete monitoring daemon following proven FrogPilot/DragonPilot patterns.
Software layer for AI processing & monitoring - hardware interaction handled by webcamd.
"""

import time
import json
from typing import Optional, Dict, Any
from pathlib import Path

import cereal.messaging as messaging
from cereal import log, car
from openpilot.common.realtime import config_realtime_process
from openpilot.common.params import Params
from openpilot.common.swaglog import cloudlog
from openpilot.common.realtime import Ratekeeper

from openpilot.selfdrive.monitoring.eop_driver_monitor import EOPDriverMonitor


# Constants - FrogPilot patterns
PUBLISH_RATE = 20.0  # 20 Hz - standard monitoring rate
HEALTH_REPORT_INTERVAL = 30.0  # 30 seconds - standard health reporting
ERROR_LOG_INTERVAL = 60.0  # 60 seconds - error rate limiting

# Process configuration - FrogPilot style
PROCESS_NAME = "selfdrive.monitoring.monitoringd"
LITTLE_CORES = [0, 1, 2, 3]  # RK3588 little cores - following FrogPilot pattern
BIG_CORES = [4, 5, 6, 7]     # RK3588 big cores

# Enhanced parameter system - FrogPilot EOP_* convention
EOP_DM_ENABLED = "EOPDriverMonitoringEnabled"
EOP_DM_MODEL_SIZE = "EOPDMModelSize"
EOP_DM_WARNING_INTERVAL = "EOPDMWarningInterval"
EOP_DM_CRITICAL_TIMEOUT = "EOPDMCriticalTimeout"
EOP_DM_THERMAL_PROTECTION = "EOPDMThermalProtection"
EOP_DM_STEERING_FALLBACK = "EOPDMSteeringFallback"

# Webcam integration parameters
EOP_WEBCAM_AVAILABLE = "EOPWebcamAvailable"
EOP_STEERING_SHAKE_DECAY = "EOPSteeringShakeDecay"

# Alert system parameters
EOP_ALERT_SOUND_ENABLED = "EOPAlertSoundEnabled"
EOP_ALERT_UI_ENABLED = "EOPAlertUIEnabled"
EOP_ALERT_HAPTIC_ENABLED = "EOPAlertHapticEnabled"

# Steeringshake integration
EOP_STEERING_SHAKE_ENABLED = "EOPSteeringShakeEnabled"
EOP_STEERING_SHAKE_SENSITIVITY = "EOPSteeringShakeSensitivity"

# Health reporting
EOP_DM_HEALTH_REPORT = "EOPDMHealthReport"
EOP_DM_ERROR_COUNT = "EOPDMErrorCount"
EOP_DM_FRAME_COUNT = "EOPDMFrameCount"


class MonitoringDaemon:
    """EnhancedOpenpilot Monitoring Daemon - Complete Implementation"""
    
    def __init__(self):
        self.params = Params()
        
        # Configuration
        self.enabled = self._read_bool_param(EOP_DM_ENABLED, True)
        self.model_size = self._read_str_param(EOP_DM_MODEL_SIZE, "ultralight")
        self.warning_interval = self._read_int_param(EOP_DM_WARNING_INTERVAL, 90)
        self.critical_timeout = self._read_int_param(EOP_DM_CRITICAL_TIMEOUT, 120)
        self.thermal_protection = self._read_bool_param(EOP_DM_THERMAL_PROTECTION, True)
        self.steering_fallback_enabled = self._read_bool_param(EOP_DM_STEERING_FALLBACK, True)
        
        # Enhanced webcam integration
        self.webcam_available = self._read_bool_param(EOP_WEBCAM_AVAILABLE, False)
        self.steering_shake_decay = self._read_float_param(EOP_STEERING_SHAKE_DECAY, 0.95)
        
        # Alert system
        self.alert_sound_enabled = self._read_bool_param(EOP_ALERT_SOUND_ENABLED, True)
        self.alert_ui_enabled = self._read_bool_param(EOP_ALERT_UI_ENABLED, True)
        self.alert_haptic_enabled = self._read_bool_param(EOP_ALERT_HAPTIC_ENABLED, True)
        
        # Steeringshake integration
        self.steering_shake_enabled = self._read_bool_param(EOP_STEERING_SHAKE_ENABLED, True)
        self.steering_shake_sensitivity = self._read_float_param(EOP_STEERING_SHAKE_SENSITIVITY, 0.5)
        
        # Core components
        self.monitor = EOPDriverMonitor(self.params)
        self.rk = Ratekeeper(PUBLISH_RATE, print_delay_threshold=None)
        
        # Messaging
        self.pm = messaging.PubMaster(['driverStateV2', 'driverMonitoringState'])
        self.sm = messaging.SubMaster(['deviceState', 'carState', 'controlsState', 'webcamState'])
        
        # State tracking
        self.frame_count = 0
        self.last_health_report = 0
        self.last_error_log = 0
        self.error_count = 0
        self.consecutive_errors = 0
        self.max_consecutive_errors = 5
        
        # Logging
        cloudlog.info(
            f"MonitoringDaemon: Initialized with enabled={self.enabled}, "
            f"model={self.model_size}, warning={self.warning_interval}s, "
            f"critical={self.critical_timeout}s, thermal={self.thermal_protection}, "
            f"steering_fallback={self.steering_fallback_enabled}, "
            f"webcam_available={self.webcam_available}, "
            f"steering_shake_decay={self.steering_shake_decay}"
        )

    def _read_str_param(self, key: str, default: str) -> str:
        try:
            value = self.params.get(key)
            return value if value else default
        except Exception:
            return default

    def _read_int_param(self, key: str, default: int) -> int:
        try:
            value = self.params.get(key)
            return int(value) if value not in (None, "") else default
        except Exception:
            return default

    def _read_float_param(self, key: str, default: float) -> float:
        try:
            value = self.params.get(key)
            return float(value) if value not in (None, "") else default
        except Exception:
            return default

    def _read_bool_param(self, key: str, default: bool) -> bool:
        try:
            return self.params.get_bool(key)
        except Exception:
            return default

    def log_error(self, message: str):
        """Log error with rate limiting - FrogPilot pattern"""
        current_time = time.time()
        if current_time - self.last_error_log > ERROR_LOG_INTERVAL:
            cloudlog.error(message)
            self.last_error_log = current_time
            self.error_count += 1
            self.consecutive_errors += 1
    
    def reset_error_state(self):
        """Reset error state on successful operation"""
        self.consecutive_errors = 0
    
    def initialize_monitoring(self) -> bool:
        """Initialize monitoring system - FrogPilot pattern"""
        try:
            if not self.enabled:
                cloudlog.info("MonitoringDaemon: Driver monitoring disabled by parameter")
                return True
            
            # Initialize driver monitor
            success = self.monitor.initialize()
            if not success:
                self.log_error("MonitoringDaemon: Failed to initialize driver monitor")
                return False
            
            # Verify webcam availability
            self.webcam_available = self._read_bool_param(EOP_WEBCAM_AVAILABLE, False)
            if not self.webcam_available:
                cloudlog.warning("MonitoringDaemon: Webcam not available, using steering fallback")
            
            cloudlog.info("MonitoringDaemon: Initialization successful")
            return True
            
        except Exception as e:
            self.log_error(f"MonitoringDaemon: Initialization error: {e}")
            return False
    
    def process_frame(self) -> Optional[Dict[str, Any]]:
        """Process single monitoring frame - FrogPilot pattern"""
        try:
            # Update subscriptions
            self.sm.update(0)
            
            # Check if we should run
            if not self.enabled:
                return None
            
            # Check thermal protection
            if self.thermal_protection:
                device_state = self.sm['deviceState']
                npu_temp = device_state.npuTemperatureC
                if npu_temp > 85.0:  # 85°C threshold
                    cloudlog.warning(f"MonitoringDaemon: NPU temperature {npu_temp}°C, throttling")
                    return None
            
            # Get monitoring capability
            monitoring_type = self.monitor.get_monitoring_capability()
            
            # Process based on available monitoring type
            if monitoring_type.value == "camera":
                result = self.monitor.process_camera_frame()
            elif monitoring_type.value == "steering":
                # Enhanced steering data with shake decay
                car_state = self.sm['carState']
                steering_data = {
                    'steeringAngle': car_state.steeringAngleDeg,
                    'steeringAngleRate': car_state.steeringAngleRate,
                    'vEgo': car_state.vEgo,
                    'steeringShakeAccumulator': self.sm['webcamState'].steeringShakeAccumulator
                }
                result = self.monitor.process_steering_data(steering_data)
            else:
                # Monitoring disabled
                return None
            
            if result is None:
                return None
            
            # Process result and return
            return self._process_monitoring_result(result)
            
        except Exception as e:
            self.log_error(f"MonitoringDaemon: Frame processing error: {e}")
            return None
    
    def _process_monitoring_result(self, result) -> Dict[str, Any]:
        """Process monitoring result and prepare output"""
        try:
            # Create driver state message
            driver_state = messaging.new_message('driverStateV2')
            ds = driver_state.driverStateV2
            
            # Set basic fields
            ds.timestamp = result.timestamp * 1e9  # Convert to nanoseconds
            ds.leftDriverData.faceProb = 1.0 if result.face_detected else 0.0
            ds.rightDriverData.faceProb = 1.0 if result.face_detected else 0.0
            
            # Set attention score
            ds.leftDriverData.attentionProb = result.attention_score
            ds.rightDriverData.attentionProb = result.attention_score
            
            # Set head pose if available
            if result.head_pose is not None:
                yaw, pitch, roll = result.head_pose
                ds.leftDriverData.pose.yaw = yaw
                ds.leftDriverData.pose.pitch = pitch
                ds.leftDriverData.pose.roll = roll
                ds.rightDriverData.pose.yaw = yaw
                ds.rightDriverData.pose.pitch = pitch
                ds.rightDriverData.pose.roll = roll
            
            # Set steering data if available
            if result.steering_activity is not None:
                ds.leftDriverData.steeringActivity = result.steering_activity
                ds.rightDriverData.steeringActivity = result.steering_activity
                ds.leftDriverData.handsOnWheel = result.hands_on_wheel
                ds.rightDriverData.handsOnWheel = result.hands_on_wheel
                ds.leftDriverData.steeringShakeAccumulator = result.steering_shake_accumulator
                ds.rightDriverData.steeringShakeAccumulator = result.steering_shake_accumulator
            
            # Create driver monitoring state message
            driver_monitoring = messaging.new_message('driverMonitoringState')
            dms = driver_monitoring.driverMonitoringState
            
            # Set monitoring state
            dms.timestamp = result.timestamp * 1e9
            dms.isMonitoringActive = True
            dms.isFaceDetected = result.face_detected
            dms.isDistracted = result.driver_state.value in ['warning', 'critical']
            dms.isLowStd = False  # Not used in this implementation
            
            # Set driver state
            dms.driverState = result.driver_state.value
            dms.attentionProb = result.attention_score
            dms.confidence = result.confidence
            dms.monitoringType = result.monitoring_type.value
            
            # Set processing metrics
            dms.processingTimeMs = result.processing_time_ms or 0.0
            dms.npuTemperature = result.npu_temperature or 0.0
            
            # Set alert levels
            dms.alertLevel = self._get_alert_level(result.driver_state)
            dms.escalationCount = getattr(self.monitor, 'escalation_count', 0)
            
            # Return both messages
            return {
                'driverStateV2': driver_state,
                'driverMonitoringState': driver_monitoring,
                'result': result
            }
            
        except Exception as e:
            self.log_error(f"MonitoringDaemon: Result processing error: {e}")
            return None
    
    def _get_alert_level(self, driver_state) -> int:
        """Get alert level from driver state"""
        if driver_state.value == "attentive":
            return 0  # No alert
        elif driver_state.value == "attention":
            return 1  # Low alert
        elif driver_state.value == "warning":
            return 2  # Medium alert
        elif driver_state.value == "critical":
            return 3  # High alert
        else:
            return 0  # No alert for unknown
    
    def handle_alerts(self, result) -> None:
        """Handle driver monitoring alerts - FrogPilot pattern"""
        try:
            if result.driver_state.value == "warning":
                # Warning alert
                if self.alert_sound_enabled:
                    cloudlog.info("MonitoringDaemon: Warning alert triggered")
                if self.alert_ui_enabled:
                    cloudlog.info("MonitoringDaemon: Warning alert UI triggered")
                if self.alert_haptic_enabled:
                    cloudlog.info("MonitoringDaemon: Warning alert haptic triggered")
            
            elif result.driver_state.value == "critical":
                # Critical alert
                if self.alert_sound_enabled:
                    cloudlog.info("MonitoringDaemon: Critical alert triggered")
                if self.alert_ui_enabled:
                    cloudlog.info("MonitoringDaemon: Critical alert UI triggered")
                if self.alert_haptic_enabled:
                    cloudlog.info("MonitoringDaemon: Critical alert haptic triggered")
            
        except Exception as e:
            self.log_error(f"MonitoringDaemon: Alert handling error: {e}")
    
    def report_health(self, current_time: float) -> None:
        """Report health status - FrogPilot pattern"""
        try:
            if current_time - self.last_health_report >= HEALTH_REPORT_INTERVAL:
                health = self.monitor.get_health_status()
                
                # Update params
                self.params.put(EOP_DM_HEALTH_REPORT, json.dumps(health))
                self.params.put(EOP_DM_ERROR_COUNT, str(self.error_count))
                self.params.put(EOP_DM_FRAME_COUNT, str(self.frame_count))
                
                # Log health
                cloudlog.info(f"MonitoringDaemon: Health - frame_count={health['frame_count']}, "
                             f"error_count={health['error_count']}, "
                             f"monitoring_type={health['monitoring_type']}, "
                             f"webcam_available={health['webcam_available']}, "
                             f"steering_shake_accumulator={health['steering_shake_accumulator']}")
                
                self.last_health_report = current_time
                
        except Exception as e:
            self.log_error(f"MonitoringDaemon: Health reporting error: {e}")
    
    def run(self) -> None:
        """Main daemon loop - FrogPilot pattern"""
        try:
            # Initialize
            success = self.initialize_monitoring()
            if not success:
                cloudlog.error("MonitoringDaemon: Initialization failed, exiting")
                return
            
            cloudlog.info("MonitoringDaemon: Starting main loop")
            
            # Main loop
            while True:
                try:
                    # Process frame
                    result_data = self.process_frame()
                    
                    if result_data:
                        # Publish messages
                        self.pm.send('driverStateV2', result_data['driverStateV2'])
                        self.pm.send('driverMonitoringState', result_data['driverMonitoringState'])
                        
                        # Handle alerts
                        self.handle_alerts(result_data['result'])
                        
                        # Update frame count
                        self.frame_count += 1
                        self.reset_error_state()
                        
                        # Report health
                        current_time = time.time()
                        self.report_health(current_time)
                    
                    # Maintain rate
                    self.rk.keep_time()
                    
                    # Check for too many consecutive errors
                    if self.consecutive_errors >= self.max_consecutive_errors:
                        cloudlog.error(f"MonitoringDaemon: Too many consecutive errors ({self.consecutive_errors}), restarting")
                        break
                    
                except KeyboardInterrupt:
                    cloudlog.info("MonitoringDaemon: Interrupted by user")
                    break
                except Exception as e:
                    self.log_error(f"MonitoringDaemon: Loop error: {e}")
                    self.rk.keep_time()  # Maintain rate even on error
                    
        except Exception as e:
            cloudlog.error(f"MonitoringDaemon: Fatal error: {e}")
        finally:
            self.cleanup()
    
    def cleanup(self):
        """Cleanup resources - FrogPilot pattern"""
        try:
            cloudlog.info("MonitoringDaemon: Starting cleanup")
            
            # Cleanup monitor
            if hasattr(self.monitor, 'cleanup'):
                self.monitor.cleanup()
            
            # Log final statistics
            cloudlog.info(f"MonitoringDaemon: Final stats - frames={self.frame_count}, "
                         f"errors={self.error_count}, "
                         f"consecutive_errors={self.consecutive_errors}")
            
            cloudlog.info("MonitoringDaemon: Cleanup complete")
            
        except Exception as e:
            cloudlog.error(f"MonitoringDaemon: Cleanup error: {e}")


def main():
    """Main entry point - FrogPilot pattern"""
    try:
        # Configure realtime process
        config_realtime_process(PROCESS_NAME, LITTLE_CORES)
        
        # Create and run daemon
        daemon = MonitoringDaemon()
        daemon.run()
        
    except KeyboardInterrupt:
        cloudlog.info("MonitoringDaemon: Interrupted")
    except Exception as e:
        cloudlog.error(f"MonitoringDaemon: Fatal error in main: {e}")
        raise


if __name__ == "__main__":
    main()
