#!/usr/bin/env python3
"""
EnhancedPilot Driver Monitor - Final Clean Implementation

Complete driver monitoring implementation following proven FrogPilot/DragonPilot patterns.
Pure software layer for AI processing & monitoring - hardware interaction handled by webcamd.
"""

import time
from enum import Enum
from typing import Optional, Dict, Any, Tuple
from dataclasses import dataclass
from collections import deque
from pathlib import Path

import numpy as np
from openpilot.common.params import Params
from openpilot.common.realtime import DT_MDL
from openpilot.common.swaglog import cloudlog
from openpilot.common.basedir import BASEDIR
from msgq.visionipc import VisionIpcClient, VisionStreamType

# Constants following FrogPilot patterns
PUBLISH_RATE = 1.0 / DT_MDL  # 20 Hz (50ms) - standard monitoring rate
THERMAL_CHECK_INTERVAL = 5.0  # 5 seconds - standard thermal monitoring
HEALTH_CHECK_INTERVAL = 30.0  # 30 seconds - standard health reporting

# Driver monitoring parameters (EP prefix following FrogPilot convention)
EP_DM_ENABLED = "EPDriverMonitoringEnabled"
EP_DM_MODEL_SIZE = "EPDMModelSize"
EP_DM_WARNING_INTERVAL = "EPDMWarningInterval"
EP_DM_CRITICAL_TIMEOUT = "EPDMCriticalTimeout"
EP_DM_THERMAL_PROTECTION = "EPDMThermalProtection"
EP_DM_STEERING_FALLBACK = "EPDMSteeringFallback"

# Enhanced webcam integration parameters
EP_WEBCAM_AVAILABLE = "EPWebcamAvailable"  # Webcam availability status
EP_STEERING_SHAKE_DECAY = "EPSteeringShakeDecay"  # Shake decay factor
EP_WEBCAM_FALLBACK_ENABLED = "EPWebcamFallbackEnabled"

# Alert system parameters (FrogPilot style)
EP_ALERT_SOUND_ENABLED = "EPAlertSoundEnabled"
EP_ALERT_UI_ENABLED = "EPAlertUIEnabled"
EP_ALERT_HAPTIC_ENABLED = "EPAlertHapticEnabled"
EP_STEERING_SHAKE_ENABLED = "EPSteeringShakeEnabled"
EP_STEERING_SHAKE_SENSITIVITY = "EPSteeringShakeSensitivity"

# Steering fallback parameters
STEERING_ACTIVITY_THRESHOLD = 0.1      # radians - minimum detectable activity
STEERING_WARNING_INTERVAL = 90         # seconds - 1.5 minutes
STEERING_CRITICAL_TIMEOUT = 120        # seconds - 2 minutes  
STEERING_HANDS_THRESHOLD = 0.05        # radians - hands-on-wheel detection
STEERING_HISTORY_SIZE = 100            # samples for pattern analysis
STEERING_SHAKE_DECAY_DEFAULT = 0.95    # Default decay factor for shake detection

# Performance parameters
MAX_PROCESSING_TIME = 50.0  # milliseconds - thermal protection
THERMAL_THROTTLE_THRESHOLD = 85.0  # Celsius


@dataclass
class SteeringActivityData:
    """Steering activity tracking data"""
    timestamp: float
    steering_angle: float
    steering_rate: float
    hands_on_wheel: bool
    activity_level: float


# Core data structures - simplified for single file
class DriverState(Enum):
    """Driver attention states - FrogPilot pattern"""
    ATTENTIVE = "attentive"
    ATTENTION = "attention"      # Early warning
    WARNING = "warning"          # Escalated warning  
    CRITICAL = "critical"        # Critical intervention needed
    UNKNOWN = "unknown"          # System uncertainty


class MonitoringType(Enum):
    """Monitoring method types"""
    CAMERA = "camera"            # Vision-based monitoring
    STEERING = "steering"        # Steering activity monitoring
    DISABLED = "disabled"        # Monitoring disabled


@dataclass
class DriverMonitoringResult:
    """Unified driver monitoring result"""
    timestamp: float
    driver_state: DriverState
    attention_score: float  # 0.0 to 1.0
    monitoring_type: MonitoringType
    confidence: float  # 0.0 to 1.0
    
    # Head pose data (when camera available)
    head_pose: Optional[Tuple[float, float, float]] = None  # yaw, pitch, roll
    face_detected: bool = False
    
    # Steering data (when camera unavailable)
    steering_activity: Optional[float] = None
    last_steering_time: Optional[float] = None
    hands_on_wheel: Optional[bool] = None
    steering_shake_accumulator: Optional[float] = None  # For shake decay detection
    
    # Performance metrics
    processing_time_ms: Optional[float] = None
    npu_temperature: Optional[float] = None


# Utility functions
def calculate_attention_score(head_pose: Optional[Tuple[float, float, float]]) -> float:
    """Calculate attention score from head pose angles"""
    if head_pose is None:
        return 0.5  # Neutral score if no head pose data
    
    yaw, pitch, roll = head_pose
    
    # Thresholds (optimized for automotive use)
    YAW_THRESHOLD = 20.0      # degrees
    PITCH_THRESHOLD = 15.0    # degrees  
    ROLL_THRESHOLD = 10.0     # degrees
    
    # Calculate attention score (1.0 = fully attentive)
    attention_score = 1.0
    attention_score -= min(abs(yaw) / YAW_THRESHOLD, 1.0) * 0.4
    attention_score -= min(abs(pitch) / PITCH_THRESHOLD, 1.0) * 0.3
    attention_score -= min(abs(roll) / ROLL_THRESHOLD, 1.0) * 0.2
    
    return max(0.0, min(1.0, attention_score))

def is_driver_distracted(attention_score: float, head_pose: Optional[Tuple[float, float, float]]) -> bool:
    """Determine if driver is distracted based on attention score and head pose"""
    if attention_score < 0.3:  # Very low attention
        return True
    
    if head_pose is not None:
        yaw, pitch, roll = head_pose
        # Check for extreme head positions
        if abs(yaw) > 25 or abs(pitch) > 20 or abs(roll) > 15:
            return True
    
    return False


class EPDriverMonitor:
    """EnhancedPilot Driver Monitor - Complete Implementation"""
    
    def __init__(self, params: Params):
        self.params = params
        
        # Configuration sourced from params with safe defaults
        self.enabled = self._read_bool_param(EP_DM_ENABLED, True)
        self.model_size = self._read_str_param(EP_DM_MODEL_SIZE, "ultralight")
        self.warning_interval = self._read_int_param(EP_DM_WARNING_INTERVAL, 90)
        self.critical_timeout = self._read_int_param(EP_DM_CRITICAL_TIMEOUT, 120)
        self.steering_fallback_enabled = self._read_bool_param(EP_DM_STEERING_FALLBACK, True)
        self.thermal_protection = self._read_bool_param(EP_DM_THERMAL_PROTECTION, True)
        
        # Enhanced webcam integration
        self.webcam_available = self._read_bool_param(EP_WEBCAM_AVAILABLE, False)
        self.steering_shake_decay = self._read_float_param(EP_STEERING_SHAKE_DECAY, STEERING_SHAKE_DECAY_DEFAULT)
        
        # Validate parameters
        self.warning_interval = max(60, min(180, self.warning_interval))
        self.critical_timeout = max(90, min(240, self.critical_timeout))
        
        # Vision-based monitoring
        self.webcamd_client: Optional[VisionIpcClient] = None
        self.ultralight_model = None
        self.face_detected = False
        self.last_head_pose = None
        
        # Steering-based monitoring (integrated)
        self.steering_history = deque(maxlen=STEERING_HISTORY_SIZE)
        self.last_steering_activity = time.time()
        self.last_steering_angle = 0.0
        self.hands_on_wheel = True
        self.hands_off_start_time = None
        self.recent_steering_activity = 0.0
        self.steering_shake_accumulator = 0.0  # For shake decay detection
        self.camera_lost_time = None
        self.camera_unavailable_count = 0
        
        # Alert system
        self.alert_count = 0
        self.escalation_count = 0
        self.alert_sound_enabled = self._read_bool_param(EP_ALERT_SOUND_ENABLED, True)
        self.alert_ui_enabled = self._read_bool_param(EP_ALERT_UI_ENABLED, True)
        self.alert_haptic_enabled = self._read_bool_param(EP_ALERT_HAPTIC_ENABLED, True)
        self.steering_shake_enabled = self._read_bool_param(EP_STEERING_SHAKE_ENABLED, True)
        self.steering_shake_sensitivity = self._read_float_param(EP_STEERING_SHAKE_SENSITIVITY, 0.5)
        
        # Performance tracking
        self.frame_count = 0
        self.processing_times = deque(maxlen=100)
        self.npu_temperature = 0.0
        self.thermal_throttle_active = False
        self.error_count = 0
        self.last_error_time = 0
        self.current_monitoring_type = MonitoringType.DISABLED
        self.last_driver_state = DriverState.UNKNOWN
        
        cloudlog.info(f"EPDriverMonitor: Initialized with model={self.model_size}, "
                     f"warning={self.warning_interval}s, critical={self.critical_timeout}s, "
                     f"steering_fallback={self.steering_fallback_enabled}, "
                     f"steering_shake_decay={self.steering_shake_decay}, "
                     f"webcam_available={self.webcam_available}")
    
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

    def _wait_for_webcam_stream(self, timeout: float = 5.0) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                available = VisionIpcClient.available_streams("webcamd", block=False)
            except Exception:
                available = []
            if VisionStreamType.VISION_STREAM_DRIVER in available:
                return True
            time.sleep(0.1)
        return False

    def _connect_webcam_client(self, timeout: float = 5.0) -> bool:
        if not self.webcamd_client:
            return False
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.webcamd_client.connect(False):
                return True
            time.sleep(0.1)
        return False

    def record_error(self, error_msg: str):
        """Record error with rate limiting"""
        current_time = time.time()
        if current_time - self.last_error_time > 60:  # Rate limit to 1 per minute
            cloudlog.error(f"EPDriverMonitor: {error_msg}")
            self.error_count += 1
            self.last_error_time = current_time
    
    def initialize(self) -> bool:
        """Initialize driver monitoring system - FrogPilot pattern"""
        try:
            if not self.enabled:
                cloudlog.info("EPDriverMonitor: Disabled by parameter")
                return True
            
            # Wait for webcam stream before attempting connection
            stream_ready = self._wait_for_webcam_stream()
            if stream_ready:
                self.webcamd_client = VisionIpcClient("webcamd", VisionStreamType.VISION_STREAM_DRIVER, True)
                if not self._connect_webcam_client():
                    cloudlog.warning("EPDriverMonitor: Unable to connect to webcamd stream, using steering fallback")
                    self.webcamd_client = None
            else:
                cloudlog.warning("EPDriverMonitor: Webcam stream not available, using steering fallback")
                self.webcamd_client = None
                self.camera_lost_time = time.time()

            # Initialize ultra-lightweight model
            self._initialize_ultralight_model()
            
            # Reset steering state
            self._reset_steering_state()
            
            # Check initial webcam availability
            self.webcam_available = self._read_bool_param(EP_WEBCAM_AVAILABLE, False)
            
            cloudlog.info("EPDriverMonitor: Initialization successful")
            return True
            
        except Exception as e:
            self.record_error(f"Initialization failed: {e}")
            return False
    
    def _initialize_ultralight_model(self):
        """Initialize ultra-lightweight head pose model"""
        try:
            from rknnlite.api import RKNNLite
            
            model_path = Path(BASEDIR) / "selfdrive/modeld/models/headpose_ultra_light.rknn"
            if not model_path.exists():
                cloudlog.warning("EPDriverMonitor: Ultra-lightweight model not found, camera monitoring disabled")
                self.ultralight_model = None
                return
            
            # Load RKNN model
            rknn = RKNNLite(verbose=False)
            ret = rknn.load_rknn(str(model_path))
            if ret != 0:
                cloudlog.error(f"EPDriverMonitor: Failed to load RKNN model: {ret}")
                self.ultralight_model = None
                return
            
            ret = rknn.init_runtime()
            if ret != 0:
                cloudlog.error(f"EPDriverMonitor: Failed to init RKNN runtime: {ret}")
                rknn.release()
                self.ultralight_model = None
                return
            
            self.ultralight_model = rknn
            cloudlog.info("EPDriverMonitor: Ultra-lightweight model initialized successfully")
            
        except ImportError:
            cloudlog.warning("EPDriverMonitor: RKNNLite not available, camera monitoring disabled")
            self.ultralight_model = None
        except Exception as e:
            self.record_error(f"Ultra-lightweight model initialization error: {e}")
            self.ultralight_model = None
    
    def _reset_steering_state(self):
        """Reset steering monitoring state"""
        self.steering_history.clear()
        self.last_steering_activity = time.time()
        self.last_steering_angle = 0.0
        self.hands_on_wheel = True
        self.hands_off_start_time = None
        self.recent_steering_activity = 0.0
        self.steering_shake_accumulator = 0.0
        self.camera_lost_time = None
        self.camera_unavailable_count = 0
    
    def get_monitoring_capability(self) -> MonitoringType:
        """Determine available monitoring capability with webcam integration"""
        if not self.enabled:
            self.current_monitoring_type = MonitoringType.DISABLED
            return self.current_monitoring_type
        
        # Update webcam availability status
        self.webcam_available = self._read_bool_param(EP_WEBCAM_AVAILABLE, False)
        fallback_enabled = self.steering_fallback_enabled and self._read_bool_param(EP_WEBCAM_FALLBACK_ENABLED, True)
        camera_ready = (
            self.webcamd_client is not None and
            self.webcamd_client.is_connected() and
            self.ultralight_model is not None and
            self.webcam_available
        )
        
        if self.thermal_throttle_active:
            capability = MonitoringType.CAMERA if camera_ready else (MonitoringType.STEERING if fallback_enabled else MonitoringType.DISABLED)
        else:
            if camera_ready:
                capability = MonitoringType.CAMERA
            elif fallback_enabled:
                capability = MonitoringType.STEERING
            else:
                capability = MonitoringType.DISABLED
        
        self.current_monitoring_type = capability
        return capability
    
    def process_camera_frame(self) -> Optional[DriverMonitoringResult]:
        """Process camera frame for head pose monitoring with enhanced integration"""
        if not self.webcamd_client or not self.webcamd_client.is_connected() or not self.ultralight_model:
            return None
        
        try:
            # Get frame from webcamd with enhanced availability tracking
            frame = self.webcamd_client.recv(timeout_ms=50)
            if frame is None:
                self.camera_unavailable_count += 1
                if self.camera_unavailable_count == 1:
                    self.camera_lost_time = time.time()
                self.webcam_available = False
                
                # Enhanced logging for debugging
                if self.camera_unavailable_count > 5:
                    cloudlog.warning(f"EPDriverMonitor: Camera unavailable ({self.camera_unavailable_count} times), "
                                     f"webcam_available={self.webcam_available}")
                
                # Check if we should switch to steering monitoring
                if self.camera_unavailable_count > 15 and self.steering_fallback_enabled:
                 cloudlog.info("EPDriverMonitor: Switching to steering monitoring due to camera unavailability")
                
                return None
            
            # Reset camera failure counter on success
            self.camera_unavailable_count = 0
            self.webcam_available = True  # Confirm webcam is working
            self.camera_lost_time = None
            self.current_monitoring_type = MonitoringType.CAMERA
            
            # Convert NV12 to grayscale for head pose model
            gray_frame = self._convert_frame_to_grayscale(frame)
            if gray_frame is None:
                return None
            
            # Resize to model input size (64x64)
            resized_frame = self._resize_frame(gray_frame, (64, 64))
            if resized_frame is None:
                return None
            
            # Normalize
            normalized_frame = resized_frame.astype(np.float32) / 255.0
            input_data = np.expand_dims(np.expand_dims(normalized_frame, axis=0), axis=0)
            
            # Run inference
            start_time = time.time()
            outputs = self.ultralight_model.inference(inputs=[input_data])
            processing_time = (time.time() - start_time) * 1000  # ms
            self.processing_times.append(processing_time)
            self.frame_count += 1
            
            # Extract head pose
            pose_angles = outputs[0][0]
            yaw = pose_angles[0] * 90   # -90 to 90 degrees
            pitch = pose_angles[1] * 90  # -90 to 90 degrees
            roll = pose_angles[2] * 90   # -90 to 90 degrees
            
            self.last_head_pose = (yaw, pitch, roll)
            self.face_detected = True
            
            # Calculate attention score
            attention_score = calculate_attention_score(self.last_head_pose)
            confidence = 0.9  # High confidence for camera-based detection
            
            # Determine driver state
            if is_driver_distracted(attention_score, self.last_head_pose):
                driver_state = DriverState.WARNING
            elif attention_score < 0.4:  # Conservative threshold
                driver_state = DriverState.ATTENTION
            else:
                driver_state = DriverState.ATTENTIVE
            
            self.last_driver_state = driver_state
            self.steering_shake_accumulator = 0.0
            
            return DriverMonitoringResult(
                timestamp=time.time(),
                driver_state=driver_state,
                attention_score=attention_score,
                monitoring_type=MonitoringType.CAMERA,
                confidence=confidence,
                head_pose=self.last_head_pose,
                face_detected=True,
                processing_time_ms=processing_time
            )
            
        except Exception as e:
            self.record_error(f"Camera processing error: {e}")
            return None
    
    def process_steering_data(self, car_state: Dict[str, Any]) -> Optional[DriverMonitoringResult]:
        """Process steering data for activity monitoring with enhanced shake decay"""
        try:
            # Extract steering information
            steering_angle = car_state.get('steeringAngle', 0.0)
            steering_rate = car_state.get('steeringAngleRate', 0.0)
            vehicle_speed = car_state.get('vEgo', 0.0)
            
            # Get shake accumulator from enhanced state
            shake_accumulator = car_state.get('steeringShakeAccumulator', 0.0)
            
            current_time = time.time()
            self.current_monitoring_type = MonitoringType.STEERING
            
            # Detect hands-on-wheel state
            hands_on = self._detect_hands_on_wheel(steering_angle, steering_rate, vehicle_speed)
            
            # Calculate activity level with shake decay enhancement
            activity_level = self._calculate_steering_activity_with_decay(steering_angle, steering_rate, vehicle_speed, shake_accumulator)
            
            # Create activity data point
            activity_data = SteeringActivityData(
                timestamp=current_time,
                steering_angle=steering_angle,
                steering_rate=steering_rate,
                hands_on_wheel=hands_on,
                activity_level=activity_level
            )
            
            # Add to history
            self.steering_history.append(activity_data)
            
            # Update activity tracking
            self._update_steering_activity_tracking(activity_data, current_time)
            
            # Update hands-off tracking
            self._update_hands_off_tracking(hands_on, current_time)
            
            # Store current values
            self.last_steering_angle = steering_angle
            self.recent_steering_activity = activity_level
            
            # Determine driver state based on steering activity with shake decay
            time_since_activity = current_time - self.last_steering_activity
            
            # Critical state: very long inactivity (2 minutes)
            if time_since_activity > self.critical_timeout:
                driver_state = DriverState.CRITICAL
                attention_score = 0.1
                confidence = 0.9
            
            # Warning state: moderate inactivity (1.5 minutes)
            elif time_since_activity > self.warning_interval:
                driver_state = DriverState.WARNING
                attention_score = 0.3
                confidence = 0.8
            
            # Attention state: low activity or hands off wheel
            elif activity_level < STEERING_ACTIVITY_THRESHOLD:
                driver_state = DriverState.ATTENTION
                attention_score = 0.5
                confidence = 0.7
            elif not hands_on:
                driver_state = DriverState.ATTENTION
                attention_score = 0.4
                confidence = 0.6
            
            # Attentive state: good activity
            else:
                driver_state = DriverState.ATTENTIVE
                attention_score = 0.8
                confidence = 0.9
            
            # Adjust for hands-off state
            if not hands_on:
                hands_off_duration = current_time - (self.hands_off_start_time or current_time)
                if hands_off_duration > 10.0:  # 10 second grace period
                    attention_score *= 0.7  # Reduce attention score when hands off
                    confidence *= 0.8       # Reduce confidence when hands off
            
            self.last_driver_state = driver_state
            self.frame_count += 1
            self.steering_shake_accumulator = shake_accumulator
            
            return DriverMonitoringResult(
                timestamp=current_time,
                driver_state=driver_state,
                attention_score=attention_score,
                monitoring_type=MonitoringType.STEERING,
                confidence=confidence,
                steering_activity=activity_level,
                last_steering_time=self.last_steering_activity,
                hands_on_wheel=hands_on,
                steering_shake_accumulator=shake_accumulator  # Include enhanced shake data
            )
            
        except Exception as e:
            self.record_error(f"Steering processing with decay error: {e}")
            return None
    
    def _convert_frame_to_grayscale(self, frame) -> Optional['np.ndarray']:
        """Convert NV12 frame to grayscale"""
        try:
            import cv2
            
            # Convert NV12 to BGR first
            height = frame.height
            width = frame.width
            expected_size = width * height * 3 // 2
            
            raw = np.array(frame.data[:expected_size], dtype=np.uint8, copy=True)
            if raw.size < expected_size:
                return None
            
            nv12_frame = raw.reshape((height * 3 // 2, width))
            bgr_frame = cv2.cvtColor(nv12_frame, cv2.COLOR_YUV2BGR_NV12)
            
            # Convert BGR to grayscale
            gray_frame = cv2.cvtColor(bgr_frame, cv2.COLOR_BGR2GRAY)
            
            return gray_frame
            
        except Exception as e:
            self.record_error(f"Frame conversion error: {e}")
            return None
    
    def _resize_frame(self, frame: 'np.ndarray', target_size: tuple) -> 'np.ndarray':
        """Resize frame to target size"""
        try:
            import cv2
            return cv2.resize(frame, target_size, interpolation=cv2.INTER_LINEAR)
        except Exception as e:
            self.record_error(f"Frame resize error: {e}")
            return None
    
    def _calculate_steering_activity_with_decay(self, steering_angle: float, steering_rate: float, vehicle_speed: float, shake_accumulator: float) -> float:
        """Calculate steering activity level with shake decay enhancement"""
        try:
            # Base activity from steering rate
            rate_activity = min(abs(steering_rate) / 0.5, 1.0)  # Normalize to 0-1
            
            # Angle change activity (micro-corrections)
            if len(self.steering_history) >= 2:
                angle_change = abs(steering_angle - self.last_steering_angle)
                angle_activity = min(angle_change / 0.2, 1.0)  # Normalize to 0-1
            else:
                angle_activity = 0.0
            
            # Vehicle speed factor (more activity expected at higher speeds)
            speed_factor = min(vehicle_speed / 60.0, 1.0)  # Normalize to highway speed
            
            # Enhanced shake factor from accumulator
            shake_factor = min(shake_accumulator / 1.0, 1.0)  # Normalize accumulated shake
            
            # Combined activity score with shake enhancement
            combined_activity = (rate_activity * 0.3 + angle_activity * 0.3 + speed_factor * 0.2 + shake_factor * 0.2)
            
            return max(0.0, min(1.0, combined_activity))
            
        except Exception as e:
            self.record_error(f"Steering activity calculation error: {e}")
            return 0.0
    
    def _update_steering_activity_tracking(self, activity_data: SteeringActivityData) -> None:
        """Update steering activity tracking and drowsiness detection"""
        try:
            # Update recent activity average (exponential moving average)
            alpha = 0.1  # Smoothing factor
            self.recent_steering_activity = (alpha * activity_data.activity_level + 
                                           (1 - alpha) * self.recent_steering_activity)
            
            # Update last activity time if significant activity detected
            if activity_data.activity_level > STEERING_ACTIVITY_THRESHOLD:
                self.last_steering_activity = activity_data.timestamp
                
        except Exception as e:
            self.record_error(f"Steering activity tracking error: {e}")
    
    def _update_hands_off_tracking(self, hands_on: bool, current_time: float) -> None:
        """Track hands-off-wheel periods"""
        try:
            if not hands_on:
                if self.hands_off_start_time is None:
                    self.hands_off_start_time = current_time
                    cloudlog.info("EPDriverMonitor: Hands off wheel detected")
            else:
                if self.hands_off_start_time is not None:
                    hands_off_duration = current_time - self.hands_off_start_time
                    if hands_off_duration > 10.0:  # 10 second grace period
                        cloudlog.info(f"EPDriverMonitor: Hands returned to wheel after {hands_off_duration:.1f}s")
                    self.hands_off_start_time = None
            
            self.hands_on_wheel = hands_on
            
        except Exception as e:
            self.record_error(f"Hands-off tracking error: {e}")
    
    def get_health_status(self) -> Dict[str, Any]:
        """Get comprehensive health status"""
        return {
            'enabled': self.enabled,
            'monitoring_type': self.current_monitoring_type.value,
            'current_driver_state': getattr(self, 'last_driver_state', DriverState.UNKNOWN).value,
            'frame_count': self.frame_count,
            'error_count': self.error_count,
            'thermal_throttle_active': self.thermal_throttle_active,
            'camera_fallback_active': self.camera_lost_time is not None,
            'webcam_available': self.webcam_available,
            'steering_shake_accumulator': self.steering_shake_accumulator
       }
    
    def cleanup(self):
        """Cleanup resources - FrogPilot pattern"""
        cloudlog.info("EPDriverMonitor: Starting cleanup")
        
        try:
            # Cleanup model if exists
            if self.ultralight_model:
                try:
                    self.ultralight_model.release()
                except:
                    pass
            self.ultralight_model = None
            self.webcamd_client = None
            
            # Log final statistics
            health = self.get_health_status()
            cloudlog.info(f"EPDriverMonitor: Final stats - frames={health['frame_count']}, "
                         f"errors={health['error_count']}, "
                         f"monitoring_type={health['monitoring_type']}, "
                         f"webcam_available={health['webcam_available']}")
            
        except Exception as e:
            cloudlog.error(f"EPDriverMonitor: Cleanup error: {e}")
