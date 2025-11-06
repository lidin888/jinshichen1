#!/usr/bin/env python3
"""
EnhancedOpenpilot Webcam Daemon - Hardware Layer

Hardware interaction layer for USB webcam management following proven FrogPilot patterns.
Provides camera management, RGA processing, and frame provision to monitoringd.
"""

import time
import threading
from typing import Optional, Dict, Any
from collections import deque

import numpy as np
import cereal.messaging as messaging
from openpilot.common.realtime import config_realtime_process, Ratekeeper
from openpilot.common.params import Params
from openpilot.common.swaglog import cloudlog
from msgq.visionipc import VisionIpcServer, VisionStreamType

# Constants - FrogPilot patterns
PUBLISH_RATE = 20.0  # 20 Hz - standard camera rate
FRAME_WIDTH = 640    # Standard resolution
FRAME_HEIGHT = 480
FRAME_FORMAT = "NV12"  # Native format for RK3588

# Process configuration
PROCESS_NAME = "selfdrive.webcamd.webcamd"
LITTLE_CORES = [0, 1, 2, 3]  # RK3588 little cores
BIG_CORES = [4, 5, 6, 7]     # RK3588 big cores

# Enhanced parameter system - FrogPilot EOP_* convention
EOP_WEBCAM_ENABLED = "EOPWebcamEnabled"
EOP_WEBCAM_DEVICE = "EOPWebcamDevice"
EOP_WEBCAM_RESOLUTION = "EOPWebcamResolution"
EOP_WEBCAM_FPS = "EOPWebcamFPS"
EOP_WEBCAM_QUALITY = "EOPWebcamQuality"
EOP_WEBCAM_THERMAL_PROTECTION = "EOPWebcamThermalProtection"
EOP_WEBCAM_STEERING_INTEGRATION = "EOPWebcamSteeringIntegration"

# LubanCat-specific parameters
EOP_LUBANCAT_VARIANT = "EOPLubanCatVariant"
EOP_LUBANCAT_CAMERA_NODE = "EOPLubanCatCameraNode"
EOP_LUBANCAT_RGA_ENABLED = "EOPLubanCatRGAEnabled"

# Health reporting
EOP_WEBCAM_HEALTH_REPORT = "EOPWebcamHealthReport"
EOP_WEBCAM_ERROR_COUNT = "EOPWebcamErrorCount"
EOP_WEBCAM_FRAME_COUNT = "EOPWebcamFrameCount"
EOP_WEBCAM_AVAILABLE = "EOPWebcamAvailable"

# Steering integration
EOP_STEERING_SHAKE_ENABLED = "EOPSteeringShakeEnabled"
EOP_STEERING_SHAKE_SENSITIVITY = "EOPSteeringShakeSensitivity"
EOP_STEERING_SHAKE_DECAY = "EOPSteeringShakeDecay"


class WebcamManager:
    """EnhancedOpenpilot Webcam Manager - Hardware Layer"""
    
    def __init__(self):
        self.params = Params()
        
        # Configuration
        self.enabled = self._read_bool_param(EOP_WEBCAM_ENABLED, True)
        self.device_path = self._read_str_param(EOP_WEBCAM_DEVICE, "/dev/video0")
        self.resolution = self._read_str_param(EOP_WEBCAM_RESOLUTION, "640x480")
        self.fps = self._read_int_param(EOP_WEBCAM_FPS, 20)
        self.quality = self._read_int_param(EOP_WEBCAM_QUALITY, 80)
        self.thermal_protection = self._read_bool_param(EOP_WEBCAM_THERMAL_PROTECTION, True)
        self.steering_integration = self._read_bool_param(EOP_WEBCAM_STEERING_INTEGRATION, True)
        
        # LubanCat detection
        self.lubancat_variant = self._detect_lubancat_variant()
        self.camera_node = self._read_str_param(EOP_LUBANCAT_CAMERA_NODE, "0")
        self.rga_enabled = self._read_bool_param(EOP_LUBANCAT_RGA_ENABLED, True)
        
        # Steering integration
        self.steering_shake_enabled = self._read_bool_param(EOP_STEERING_SHAKE_ENABLED, True)
        self.steering_shake_sensitivity = self._read_float_param(EOP_STEERING_SHAKE_SENSITIVITY, 0.5)
        self.steering_shake_decay = self._read_float_param(EOP_STEERING_SHAKE_DECAY, 0.95)

        # Frame configuration
        self.frame_width, self.frame_height = self._parse_resolution(self.resolution)
        self.frame_interval = 1.0 / self.fps if self.fps > 0 else 1.0 / PUBLISH_RATE
        self.frame_bytes = self.frame_width * self.frame_height * 3 // 2
        
        # Core components
        self.camera = None
        self.rga_processor = None
        self.vision_server = None
        
        # Frame management
        self.frame_count = 0
        self.error_count = 0
        self.last_frame_time = time.time()
        self.missed_frame_count = 0
        self.disconnect_frame_threshold = max(int(self.fps * 1.5), 5)
        self.camera_available_flag = False
        
        # Performance tracking
        self.processing_times = deque(maxlen=100)
        self.npu_temperature = 0.0
        self.thermal_throttle_active = False
        
        # Steering integration
        self.steering_history = deque(maxlen=100)
        self.last_steering_angle = 0.0
        self.steering_shake_accumulator = 0.0
        self.last_steering_time = time.time()
        
        # Health tracking
        self.last_health_report = 0
        self.health_report_interval = 30.0
        
        # Threading
        self.running = False
        self.capture_thread = None
        self.processing_thread = None
        
        # Frame queue
        self.frame_queue = deque(maxlen=5)
        self.queue_lock = threading.Lock()
        
        cloudlog.info(f"WebcamManager: Initialized with enabled={self.enabled}, "
                     f"device={self.device_path}, resolution={self.resolution}, "
                     f"fps={self.fps}, lubancat={self.lubancat_variant}, "
                     f"steering_integration={self.steering_integration}")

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

    def _parse_resolution(self, resolution: str) -> tuple[int, int]:
        try:
            width_str, height_str = resolution.lower().split("x")
            width = int(width_str)
            height = int(height_str)
            if width > 0 and height > 0:
                return width, height
        except Exception:
            pass
        cloudlog.warning(f"WebcamManager: Invalid resolution '{resolution}', falling back to 640x480")
        return 640, 480

    def _update_available(self, available: bool) -> None:
        if self.camera_available_flag == available:
            return
        try:
            self.params.put_bool(EOP_WEBCAM_AVAILABLE, available)
        except Exception:
            pass
        if available:
            cloudlog.info("WebcamManager: Webcam feed available")
        else:
            cloudlog.warning("WebcamManager: Webcam feed unavailable")
        self.camera_available_flag = available

    def _finalize_camera_properties(self, cap) -> None:
        """Update frame geometry and timing based on the opened camera."""
        try:
            try:
                import cv2  # pylint: disable=import-error
                width_prop = cv2.CAP_PROP_FRAME_WIDTH
                height_prop = cv2.CAP_PROP_FRAME_HEIGHT
                fps_prop = cv2.CAP_PROP_FPS
            except ImportError:
                width_prop, height_prop, fps_prop = 3, 4, 5  # Fallback indices

            actual_width = int(cap.get(width_prop))
            actual_height = int(cap.get(height_prop))
            if actual_width > 0 and actual_height > 0:
                if (actual_width, actual_height) != (self.frame_width, self.frame_height):
                    cloudlog.info(f"WebcamManager: Camera resolution adjusted to {actual_width}x{actual_height}")
                self.frame_width = actual_width
                self.frame_height = actual_height
            actual_fps = cap.get(fps_prop)
            if actual_fps and actual_fps > 0:
                if int(round(actual_fps)) != self.fps:
                    cloudlog.info(f"WebcamManager: Camera FPS adjusted to {actual_fps:.2f}")
                self.fps = max(int(round(actual_fps)), 1)

        except Exception as e:
            cloudlog.warning(f"WebcamManager: Unable to read camera properties: {e}")
        finally:
            self.frame_interval = 1.0 / max(self.fps, 1)
            self.frame_bytes = self.frame_width * self.frame_height * 3 // 2
            self.disconnect_frame_threshold = max(int(self.fps * 1.5), 5)

    def _try_open_camera(self, source) -> Optional[object]:
        """Attempt to open a camera source using OpenCV and configure it."""
        try:
            import cv2  # pylint: disable=import-error
        except ImportError:
            cloudlog.error("WebcamManager: OpenCV not available, cannot open camera")
            return None

        cap = cv2.VideoCapture(source)
        if not cap.isOpened():
            cap.release()
            return None

        cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.frame_width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.frame_height)
        cap.set(cv2.CAP_PROP_FPS, self.fps)
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

        ret, frame = cap.read()
        if not ret or frame is None:
            cap.release()
            return None

        self._finalize_camera_properties(cap)
        return cap
    
    def _detect_lubancat_variant(self) -> Optional[str]:
        """Detect LubanCat variant and optimize accordingly"""
        try:
            # Check device tree
            with open('/proc/device-tree/model', 'r') as f:
                model = f.read().strip().lower()
                
                if 'lubancat' in model:
                    # Extract variant
                    if 'rk3588' in model:
                        return 'rk3588'
                    elif 'rk3566' in model:
                        return 'rk3566'
                    elif 'rk3399' in model:
                        return 'rk3399'
                    else:
                        return 'lubancat-generic'
                
        except Exception as e:
            cloudlog.warning(f"WebcamManager: LubanCat detection error: {e}")
            return None
        
        return None
    
    def initialize_camera(self) -> bool:
        """Initialize camera hardware - FrogPilot pattern"""
        try:
            if not self.enabled:
                cloudlog.info("WebcamManager: Camera disabled by parameter")
                self._update_available(False)
                return True
            
            # Initialize camera based on LubanCat variant
            if self.lubancat_variant:
                success = self._initialize_lubancat_camera()
            else:
                success = self._initialize_standard_camera()
            
            if not success:
                # Mark webcam as unavailable
                self._update_available(False)
                cloudlog.warning("WebcamManager: Camera initialization failed")
                return False

            # Camera ready, set up vision IPC
            self.vision_server = VisionIpcServer("webcamd")
            self.vision_server.create_buffers(VisionStreamType.VISION_STREAM_DRIVER, 4, self.frame_width, self.frame_height)
            self.vision_server.start_listener()

            # Mark webcam as available
            self._update_available(True)
            cloudlog.info("WebcamManager: Camera initialization successful")
            return True
                
        except Exception as e:
            cloudlog.error(f"WebcamManager: Camera initialization error: {e}")
            self._update_available(False)
            return False
    
    def _initialize_lubancat_camera(self) -> bool:
        """Initialize LubanCat-optimized camera"""
        try:
            # Try different camera indices for LubanCat
            camera_indices = [0, 1, 2, 3]  # Common indices
            
            for idx in camera_indices:
                try:
                    cap = self._try_open_camera(idx)
                    if cap:
                        self.camera = cap
                        self.device_path = f"/dev/video{idx}"
                        cloudlog.info(f"WebcamManager: LubanCat camera initialized on device {idx}")
                        return True
                except Exception as e:
                    cloudlog.warning(f"WebcamManager: Failed to initialize camera on device {idx}: {e}")
                    continue
            
            # If no camera found, try V4L2 backend
            if self._initialize_v4l2_camera():
                cap = self._try_open_camera(self.device_path)
                if cap:
                    self.camera = cap
                    cloudlog.info(f"WebcamManager: LubanCat camera initialized via V4L2 at {self.device_path}")
                    return True
            
            return False
            
        except ImportError:
            cloudlog.warning("WebcamManager: OpenCV not available, trying V4L2 backend")
            if self._initialize_v4l2_camera():
                cap = self._try_open_camera(self.device_path)
                if cap:
                    self.camera = cap
                    cloudlog.info(f"WebcamManager: LubanCat camera initialized via V4L2 at {self.device_path}")
                    return True
            return False
        except Exception as e:
            cloudlog.error(f"WebcamManager: LubanCat camera initialization error: {e}")
            return False
    
    def _initialize_standard_camera(self) -> bool:
        """Initialize standard camera"""
        try:
            cap = self._try_open_camera(self.device_path)
            if cap:
                self.camera = cap
                cloudlog.info(f"WebcamManager: Standard camera initialized at {self.device_path}")
                return True
            
            # Attempt discovery via V4L2
            if self._initialize_v4l2_camera():
                cap = self._try_open_camera(self.device_path)
                if cap:
                    self.camera = cap
                    cloudlog.info(f"WebcamManager: Camera initialized via V4L2 at {self.device_path}")
                    return True
            return False
                
        except ImportError:
            cloudlog.warning("WebcamManager: OpenCV not available, trying V4L2 backend")
            if self._initialize_v4l2_camera():
                cap = self._try_open_camera(self.device_path)
                if cap:
                    self.camera = cap
                    cloudlog.info(f"WebcamManager: Camera initialized via V4L2 at {self.device_path}")
                    return True
            return False
        except Exception as e:
            cloudlog.error(f"WebcamManager: Standard camera initialization error: {e}")
            return False
    
    def _initialize_v4l2_camera(self) -> bool:
        """Initialize V4L2 camera backend"""
        try:
            import subprocess
            import json
            
            # Check V4L2 capabilities
            result = subprocess.run(['v4l2-ctl', '--list-devices'], capture_output=True, text=True)
            if result.returncode == 0:
                # Find available cameras
                lines = result.stdout.split('\n')
                for line in lines:
                    if '/dev/video' in line:
                        device = line.strip()
                        cloudlog.info(f"WebcamManager: Found V4L2 device: {device}")
                        
                        # Try to get device info
                        info_result = subprocess.run(['v4l2-ctl', '-d', device, '--info'], 
                                                   capture_output=True, text=True)
                        if info_result.returncode == 0:
                            cloudlog.info(f"WebcamManager: V4L2 device {device} info available")
                            self.device_path = device
                            return True
            
            return False
            
        except Exception as e:
            cloudlog.error(f"WebcamManager: V4L2 camera initialization error: {e}")
            return False
    
    def initialize_rga(self) -> bool:
        """Initialize RGA (Raster Graphic Acceleration) for LubanCat"""
        try:
            if not self.rga_enabled:
                cloudlog.info("WebcamManager: RGA disabled by parameter")
                return True
            
            if not self.lubancat_variant:
                cloudlog.info("WebcamManager: Not LubanCat, skipping RGA initialization")
                return True
            
            # Try to import RGA library
            try:
                from rknnlite.api import RKNNLite
                cloudlog.info("WebcamManager: RGA library available")
                return True
            except ImportError:
                cloudlog.warning("WebcamManager: RGA library not available")
                return False
                
        except Exception as e:
            cloudlog.error(f"WebcamManager: RGA initialization error: {e}")
            return False
    
    def capture_frame(self) -> Optional['np.ndarray']:
        """Capture frame from camera - FrogPilot pattern"""
        try:
            if not self.camera:
                self.missed_frame_count += 1
                if self.missed_frame_count >= self.disconnect_frame_threshold:
                    self._update_available(False)
                return None
            
            # Capture frame
            ret, frame = self.camera.read()
            if not ret or frame is None:
                self.error_count += 1
                self.missed_frame_count += 1
                if self.missed_frame_count >= self.disconnect_frame_threshold:
                    self._update_available(False)
                return None
            
            # Update frame count
            self.frame_count += 1
            self.last_frame_time = time.time()
            self.missed_frame_count = 0
            self._update_available(True)
            
            return frame
            
        except Exception as e:
            cloudlog.error(f"WebcamManager: Frame capture error: {e}")
            self.error_count += 1
            return None
    
    def process_frame(self, frame: 'np.ndarray') -> Optional['np.ndarray']:
        """Process frame with RGA acceleration - FrogPilot pattern"""
        try:
            if frame is None:
                return None
            
            start_time = time.time()
            
            # Convert to NV12 format for RK3588
            processed_frame = self._convert_to_nv12(frame)
            if processed_frame is None:
                return None
            
            # Apply RGA acceleration if available
            if self.rga_enabled and self.lubancat_variant:
                processed_frame = self._apply_rga_acceleration(processed_frame)
            
            # Track processing time
            processing_time = (time.time() - start_time) * 1000  # ms
            self.processing_times.append(processing_time)
            
            return processed_frame
            
        except Exception as e:
            cloudlog.error(f"WebcamManager: Frame processing error: {e}")
            return None
    
    def _convert_to_nv12(self, frame: 'np.ndarray') -> 'np.ndarray':
        """Convert frame to NV12 format"""
        try:
            import cv2
            
            # Convert BGR to YUV
            yuv_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2YUV)
            
            # Extract Y channel (luminance)
            y_channel = yuv_frame[:, :, 0]
            
            # Extract U and V channels and subsample
            u_channel = yuv_frame[::2, ::2, 1]  # 2x2 subsampling
            v_channel = yuv_frame[::2, ::2, 2]  # 2x2 subsampling
            
            # Combine into NV12 format
            nv12_frame = np.concatenate([
                y_channel.flatten(),
                v_channel.flatten(),
                u_channel.flatten()
            ]).astype(np.uint8)
            
            return nv12_frame
            
        except Exception as e:
            cloudlog.error(f"WebcamManager: NV12 conversion error: {e}")
            return None
    
    def _apply_rga_acceleration(self, frame: 'np.ndarray') -> 'np.ndarray':
        """Apply RGA acceleration for LubanCat"""
        try:
            # For now, just return the frame
            # In a full implementation, this would use RGA hardware acceleration
            return frame
            
        except Exception as e:
            cloudlog.error(f"WebcamManager: RGA acceleration error: {e}")
            return frame
    
    def send_frame_to_monitoring(self, frame: 'np.ndarray') -> bool:
        """Send processed frame to monitoring daemon - FrogPilot pattern"""
        try:
            if frame is None or not self.vision_server:
                return False
            
            if frame.size != self.frame_bytes:
                cloudlog.warning(f"WebcamManager: Frame size mismatch ({frame.size} != {self.frame_bytes})")
                return False

            if frame.dtype != np.uint8:
                frame = frame.astype(np.uint8, copy=False)

            # Send frame via VisionIPC
            self.vision_server.send(VisionStreamType.VISION_STREAM_DRIVER, frame, int(time.time() * 1e9))
            
            return True
            
        except Exception as e:
            cloudlog.error(f"WebcamManager: Frame sending error: {e}")
            return False
    
    def update_steering_integration(self, steering_angle: float, steering_rate: float) -> None:
        """Update steering integration with shake decay - FrogPilot pattern"""
        try:
            if not self.steering_integration:
                return
            
            current_time = time.time()
            
            # Calculate steering activity
            angle_change = abs(steering_angle - self.last_steering_angle)
            rate_activity = abs(steering_rate)
            
            # Calculate shake factor
            shake_factor = (angle_change * 0.5 + rate_activity * 0.5) * self.steering_shake_sensitivity
            
            # Apply decay to accumulator
            self.steering_shake_accumulator = (
                self.steering_shake_accumulator * self.steering_shake_decay + 
                shake_factor * 0.1
            )
            
            # Clamp accumulator
            self.steering_shake_accumulator = max(0.0, min(1.0, self.steering_shake_accumulator))
            
            # Store steering data
            steering_data = {
                'timestamp': current_time,
                'steering_angle': steering_angle,
                'steering_rate': steering_rate,
                'shake_accumulator': self.steering_shake_accumulator
            }
            
            self.steering_history.append(steering_data)
            self.last_steering_angle = steering_angle
            self.last_steering_time = current_time
            
        except Exception as e:
            cloudlog.error(f"WebcamManager: Steering integration error: {e}")
    
    def capture_loop(self):
        """Frame capture loop - FrogPilot pattern"""
        while self.running:
            try:
                # Capture frame
                frame = self.capture_frame()
                if frame is not None:
                    # Add to queue
                    with self.queue_lock:
                        self.frame_queue.append(frame)
                
                # Rate limiting
                time.sleep(self.frame_interval)
                
            except Exception as e:
                cloudlog.error(f"WebcamManager: Capture loop error: {e}")
                time.sleep(0.1)  # Recovery delay
    
    def processing_loop(self):
        """Frame processing loop - FrogPilot pattern"""
        while self.running:
            try:
                # Get frame from queue
                frame = None
                with self.queue_lock:
                    if self.frame_queue:
                        frame = self.frame_queue.popleft()
                
                if frame is not None:
                    # Process frame
                    processed_frame = self.process_frame(frame)
                    
                    if processed_frame is not None:
                        # Send to monitoring
                        self.send_frame_to_monitoring(processed_frame)
                
                # Rate limiting
                time.sleep(self.frame_interval)
                
            except Exception as e:
                cloudlog.error(f"WebcamManager: Processing loop error: {e}")
                time.sleep(0.1)  # Recovery delay
    
    def get_health_status(self) -> Dict[str, Any]:
        """Get comprehensive health status"""
        return {
            'enabled': self.enabled,
            'device': self.device_path,
            'resolution': self.resolution,
            'fps': self.fps,
            'frame_count': self.frame_count,
            'error_count': self.error_count,
            'lubancat_variant': self.lubancat_variant,
            'rga_enabled': self.rga_enabled,
            'steering_integration': self.steering_integration,
            'steering_shake_accumulator': self.steering_shake_accumulator,
            'processing_time_avg': sum(self.processing_times) / len(self.processing_times) if self.processing_times else 0.0,
            'queue_size': len(self.frame_queue)
        }
    
    def report_health(self) -> None:
        """Report health status - FrogPilot pattern"""
        try:
            current_time = time.time()
            if current_time - self.last_health_report >= self.health_report_interval:
                health = self.get_health_status()
                
                # Update params
                self.params.put(EOP_WEBCAM_HEALTH_REPORT, str(health))
                self.params.put(EOP_WEBCAM_ERROR_COUNT, str(self.error_count))
                self.params.put(EOP_WEBCAM_FRAME_COUNT, str(self.frame_count))
                self.params.put_bool(EOP_WEBCAM_AVAILABLE, self.enabled and self.camera is not None)
                
                # Log health
                cloudlog.info(f"WebcamManager: Health - frame_count={health['frame_count']}, "
                             f"error_count={health['error_count']}, "
                             f"processing_time={health['processing_time_avg']:.1f}ms, "
                             f"queue_size={health['queue_size']}, "
                             f"steering_shake={health['steering_shake_accumulator']:.3f}")
                
                self.last_health_report = current_time
                
        except Exception as e:
            cloudlog.error(f"WebcamManager: Health reporting error: {e}")
    
    def run(self) -> None:
        """Main daemon loop - FrogPilot pattern"""
        try:
            # Initialize
            success = self.initialize_camera()
            if not success:
                cloudlog.error("WebcamManager: Camera initialization failed, exiting")
                return
            
            # Initialize RGA
            self.initialize_rga()
            
            # Start threads
            self.running = True
            
            self.capture_thread = threading.Thread(target=self.capture_loop, daemon=True)
            self.capture_thread.start()
            
            self.processing_thread = threading.Thread(target=self.processing_loop, daemon=True)
            self.processing_thread.start()
            
            cloudlog.info("WebcamManager: Started camera threads")
            
            # Main monitoring loop
            rk = Ratekeeper(PUBLISH_RATE, print_delay_threshold=None)
            
            while self.running:
                try:
                    # Report health
                    self.report_health()
                    
                    # Maintain rate
                    rk.keep_time()
                    
                except KeyboardInterrupt:
                    cloudlog.info("WebcamManager: Interrupted by user")
                    break
                except Exception as e:
                    cloudlog.error(f"WebcamManager: Main loop error: {e}")
                    rk.keep_time()
                    
        except Exception as e:
            cloudlog.error(f"WebcamManager: Fatal error: {e}")
        finally:
            self.cleanup()
    
    def cleanup(self):
        """Cleanup resources - FrogPilot pattern"""
        try:
            cloudlog.info("WebcamManager: Starting cleanup")
            
            # Stop threads
            self.running = False
            
            if self.capture_thread:
                self.capture_thread.join(timeout=2.0)
            
            if self.processing_thread:
                self.processing_thread.join(timeout=2.0)
            
            # Cleanup camera
            if self.camera:
                try:
                    self.camera.release()
                except:
                    pass
            self.camera = None
            self._update_available(False)
            self.vision_server = None
            
            # Log final statistics
            health = self.get_health_status()
            cloudlog.info(f"WebcamManager: Final stats - frames={health['frame_count']}, "
                         f"errors={health['error_count']}, "
                         f"processing_time={health['processing_time_avg']:.1f}ms")
            
            cloudlog.info("WebcamManager: Cleanup complete")
            
        except Exception as e:
            cloudlog.error(f"WebcamManager: Cleanup error: {e}")


class WebcamDaemon:
    """EnhancedOpenpilot Webcam Daemon - Complete Implementation"""
    
    def __init__(self):
        self.manager = WebcamManager()
        self.params = Params()
        
        # Messaging
        self.pm = messaging.PubMaster(['webcamState'])
        self.sm = messaging.SubMaster(['deviceState', 'carState'])
        
        # State tracking
        self.frame_count = 0
        self.error_count = 0
        self.last_state_report = 0
        self.state_report_interval = 1.0  # 1 Hz
        
        cloudlog.info("WebcamDaemon: Initialized")
    
    def publish_webcam_state(self, current_time: float) -> None:
        """Publish webcam state - FrogPilot pattern"""
        try:
            if current_time - self.last_state_report >= self.state_report_interval:
                # Update subscriptions
                self.sm.update(0)
                
                # Create webcam state message
                webcam_state = messaging.new_message('webcamState')
                ws = webcam_state.webcamState
                
                # Set basic fields
                ws.timestamp = int(current_time * 1e9)
                ws.isAvailable = self.manager.enabled and self.manager.camera is not None
                ws.devicePath = self.manager.device_path
                ws.resolution = self.manager.resolution
                ws.fps = self.manager.fps
                ws.frameCount = self.manager.frame_count
                ws.errorCount = self.manager.error_count
                
                # Set steering integration data
                if self.manager.steering_integration:
                    ws.steeringShakeAccumulator = self.manager.steering_shake_accumulator
                    ws.steeringHistorySize = len(self.manager.steering_history)
                    ws.lastSteeringTime = int(self.manager.last_steering_time * 1e9)
                
                # Set thermal data
                if self.sm.updated['deviceState']:
                    device_state = self.sm['deviceState']
                    ws.npuTemperature = device_state.npuTemperatureC
                    ws.cpuTemperature = device_state.cpuTempC[0]
                    ws.gpuTemperature = device_state.gpuTempC[0]
                
                # Set performance data
                if self.manager.processing_times:
                    ws.avgProcessingTimeMs = sum(self.manager.processing_times) / len(self.manager.processing_times)
                    ws.maxProcessingTimeMs = max(self.manager.processing_times)
                
                # Publish
                self.pm.send('webcamState', webcam_state)
                
                self.last_state_report = current_time
                
        except Exception as e:
            cloudlog.error(f"WebcamDaemon: State publishing error: {e}")
    
    def run(self) -> None:
        """Main daemon loop - FrogPilot pattern"""
        try:
            # Start webcam manager in separate thread
            webcam_thread = threading.Thread(target=self.manager.run, daemon=True)
            webcam_thread.start()
            
            cloudlog.info("WebcamDaemon: Starting main loop")
            
            # Main loop
            while True:
                try:
                    current_time = time.time()
                    
                    # Publish webcam state
                    self.publish_webcam_state(current_time)
                    
                    # Check if manager is still running
                    if not webcam_thread.is_alive():
                        cloudlog.error("WebcamDaemon: Webcam manager thread died")
                        break
                    
                    # Rate limiting
                    time.sleep(0.1)  # 10 Hz
                    
                except KeyboardInterrupt:
                    cloudlog.info("WebcamDaemon: Interrupted by user")
                    break
                except Exception as e:
                    cloudlog.error(f"WebcamDaemon: Loop error: {e}")
                    time.sleep(0.1)
                    
        except Exception as e:
            cloudlog.error(f"WebcamDaemon: Fatal error: {e}")
        finally:
            self.cleanup()
    
    def cleanup(self):
        """Cleanup resources - FrogPilot pattern"""
        try:
            cloudlog.info("WebcamDaemon: Starting cleanup")
            
            # Cleanup manager
            if hasattr(self.manager, 'cleanup'):
                self.manager.cleanup()
            
            cloudlog.info("WebcamDaemon: Cleanup complete")
            
        except Exception as e:
            cloudlog.error(f"WebcamDaemon: Cleanup error: {e}")


def main():
    """Main entry point - FrogPilot pattern"""
    try:
        # Configure realtime process
        config_realtime_process(PROCESS_NAME, LITTLE_CORES)
        
        # Create and run daemon
        daemon = WebcamDaemon()
        daemon.run()
        
    except KeyboardInterrupt:
        cloudlog.info("WebcamDaemon: Interrupted")
    except Exception as e:
        cloudlog.error(f"WebcamDaemon: Fatal error in main: {e}")
        raise


if __name__ == "__main__":
    main()
