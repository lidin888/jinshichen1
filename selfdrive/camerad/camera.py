#!/usr/bin/env python3
"""
RK3588 V4L2 Camera Implementation for Dual OX03C10 Sensors
Based on proven webcam pattern but optimized for CSI cameras
"""

import cv2
import numpy as np
from typing import Generator

# Try to import av, fallback to manual conversion if not available
try:
    import av
    HAS_AV = True
except ImportError:
    HAS_AV = False
    print("⚠️ PyAV not available, using manual YUV conversion")

from openpilot.common.hwaccel import RGABackend, AccelerationTask, SessionHandle
from msgq.visionipc import VisionStreamType

class RK3588Camera:
    """
    V4L2 camera implementation specifically for RK3588 dual OX03C10 sensors
    """
    def __init__(self, cam_type_state: str, stream_type, device_path: str, cam_id: str):
        self.cam_type_state = cam_type_state
        self.stream_type = stream_type
        self.device_path = device_path
        self.cam_id = cam_id
        self.cur_frame_id = 0

        # OX03C10 sensor specifications (from sensors/ox03c10.cc)
        self.sensor_specs = {
            'frame_width': 1928,
            'frame_height': 1208,
            'bits_per_pixel': 12,
            'fps': 20,
            'pixel_size_mm': 0.003,
            'mclk_frequency': 24000000,  # 24MHz
            'mipi_format': 'RAW12',
            'bayer_pattern': 'GRGR'  # CAM_ISP_PATTERN_BAYER_GRGRGR
        }

        print(f"🎬 Initializing {cam_id} camera: {device_path}")
        self._init_v4l2_capture()
        self._configure_ox03c10_sensor()

        # Get actual configured resolution
        self.W = int(self.cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        self.H = int(self.cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        self.actual_fps = self.cap.get(cv2.CAP_PROP_FPS)

        # Initialize RGA hardware acceleration (BGR → NV12)
        self._rga_backend = RGABackend()
        self._rga_handle: SessionHandle | None = self._rga_backend.open(self.W, self.H, stream_type)
        self._rga_task = AccelerationTask(name=f"{cam_id}_nv12", priority=5)

        print(f"✅ {cam_id} configured: {self.W}x{self.H} @ {self.actual_fps}fps")

    def _init_v4l2_capture(self):
        """Initialize V4L2 capture with proper backend"""
        # Use V4L2 backend explicitly for RK3588 CSI cameras
        self.cap = cv2.VideoCapture(self.device_path, cv2.CAP_V4L2)

        if not self.cap.isOpened():
            raise IOError(f"❌ Cannot open RK3588 CSI camera: {self.device_path}")

    def _configure_ox03c10_sensor(self):
        """Configure OX03C10 sensor with optimal settings for RK3588"""
        try:
            # Prefer NV12 for zero-copy VisionIPC publishing, then fall back through raw formats
            formats_to_try = [
                cv2.VideoWriter_fourcc('N', 'V', '1', '2'),  # Native NV12
                cv2.VideoWriter_fourcc('R', 'G', '1', '2'),  # RAW12
                cv2.VideoWriter_fourcc('B', 'G', '1', '2'),
                cv2.VideoWriter_fourcc('G', 'R', 'B', 'G'),
                cv2.VideoWriter_fourcc('R', 'G', 'G', 'B'),
                cv2.VideoWriter_fourcc('Y', 'U', 'Y', 'V'),
                cv2.VideoWriter_fourcc('M', 'J', 'P', 'G'),
            ]

            format_set = False
            for fmt in formats_to_try:
                self.cap.set(cv2.CAP_PROP_FOURCC, fmt)
                actual_fmt = int(self.cap.get(cv2.CAP_PROP_FOURCC))
                if actual_fmt == fmt:
                    format_name = ''.join([chr((fmt >> 8 * i) & 0xFF) for i in range(4)])
                    print(f"✅ {self.cam_id} format: {format_name}")
                    format_set = True
                    self.current_format = format_name
                    if format_name == 'NV12':
                        self.cap.set(cv2.CAP_PROP_CONVERT_RGB, 0)
                    break

            if not format_set:
                print(f"⚠️ {self.cam_id}: Using default format")
                self.current_format = "DEFAULT"

            # Set resolution - prefer OX03C10 native resolution
            resolutions_to_try = [
                (1928, 1208),  # OX03C10 native resolution
                (1920, 1080),  # Full HD fallback
                (1280, 720),   # HD fallback
                (640, 480),    # VGA fallback
            ]

            resolution_set = False
            for width, height in resolutions_to_try:
                self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
                self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
                actual_w = int(self.cap.get(cv2.CAP_PROP_FRAME_WIDTH))
                actual_h = int(self.cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

                if actual_w == width and actual_h == height:
                    print(f"✅ {self.cam_id} resolution: {width}x{height}")
                    resolution_set = True
                    break

            if not resolution_set:
                actual_w = int(self.cap.get(cv2.CAP_PROP_FRAME_WIDTH))
                actual_h = int(self.cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
                print(f"⚠️ {self.cam_id} using fallback resolution: {actual_w}x{actual_h}")

            # Set framerate
            self.cap.set(cv2.CAP_PROP_FPS, self.sensor_specs['fps'])

            # Optimize for low latency
            self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)  # Minimize buffering for real-time

            # CSI camera specific optimizations
            try:
                # Disable auto exposure/white balance for consistent performance
                self.cap.set(cv2.CAP_PROP_AUTO_EXPOSURE, 0.25)
                self.cap.set(cv2.CAP_PROP_AUTO_WB, 0)
                self.cap.set(cv2.CAP_PROP_EXPOSURE, -6)
                print(f"✅ {self.cam_id} CSI optimizations applied")
            except Exception as e:
                print(f"⚠️ {self.cam_id} CSI optimization warning: {e}")

        except Exception as e:
            print(f"⚠️ {self.cam_id} configuration warning: {e}")

    def close(self) -> None:
        if hasattr(self, "_rga_backend") and self._rga_backend is not None and self._rga_handle is not None:
            try:
                self._rga_backend.close(self._rga_handle)
            except Exception:
                pass
            self._rga_handle = None
        if hasattr(self, "cap") and self.cap is not None:
            self.cap.release()

    def __del__(self):
        try:
            self.close()
        except Exception:
            pass

    def _bgr_to_nv12(self, bgr_frame: np.ndarray) -> bytes:
        """Convert BGR frame to NV12 format for openpilot vision pipeline."""
        try:
            contiguous = np.ascontiguousarray(bgr_frame)
            if HAS_AV:
                frame = av.VideoFrame.from_ndarray(contiguous, format='bgr24')
                nv12_frame = frame.reformat(format='nv12')
                return nv12_frame.to_ndarray().data.tobytes()

            if self._rga_backend is not None and self._rga_handle is not None:
                nv12 = self._rga_backend.process(
                    self._rga_handle,
                    self._rga_task,
                    frame=contiguous,
                    target_size=(self.W, self.H),
                    operation="nv12",
                )
                return nv12.tobytes()
            return self._bgr_to_nv12_manual(contiguous)
        except Exception as e:
            print(f"❌ Frame conversion error: {e}")
            raise

    @staticmethod
    def _bgr_to_nv12_manual(bgr_frame: np.ndarray) -> bytes:
        """Manual BGR to NV12 conversion when PyAV is not available"""
        try:
            # Convert BGR to YUV420 (I420) first
            yuv_frame = cv2.cvtColor(bgr_frame, cv2.COLOR_BGR2YUV_I420)

            height, width = bgr_frame.shape[:2]

            # Extract Y, U, V planes from I420
            y_plane = yuv_frame[:height, :]
            u_plane = yuv_frame[height:height + height//4, :width//2]
            v_plane = yuv_frame[height + height//4:height + height//2, :width//2]

            # Reshape U and V planes for NV12 interleaving
            u_reshaped = u_plane.reshape(-1)
            v_reshaped = v_plane.reshape(-1)

            # Interleave U and V for NV12 format
            uv_interleaved = np.empty((u_reshaped.size + v_reshaped.size,), dtype=np.uint8)
            uv_interleaved[0::2] = u_reshaped
            uv_interleaved[1::2] = v_reshaped

            # Combine Y plane with interleaved UV plane for NV12
            nv12_data = np.concatenate([y_plane.flatten(), uv_interleaved])

            return nv12_data.tobytes()

        except Exception as e:
            print(f"❌ Manual YUV conversion error: {e}")
            # Fallback: just repeat Y plane for grayscale
            gray = cv2.cvtColor(bgr_frame, cv2.COLOR_BGR2GRAY)
            height, width = gray.shape
            # Create NV12 with duplicated Y and zero UV
            y_plane = gray.flatten()
            uv_plane = np.zeros(height * width // 2, dtype=np.uint8)
            return np.concatenate([y_plane, uv_plane]).tobytes()

    def _process_raw_frame(self, frame: np.ndarray) -> np.ndarray:
        """Process raw Bayer frame from OX03C10 sensor"""
        if self.current_format in ["RG12", "BG12", "GRBG", "RGGB"]:
            # Raw Bayer format - apply basic debayering
            try:
                # OpenCV debayering for Bayer pattern
                if frame.dtype == np.uint8:
                    # Convert to proper Bayer format
                    if self.current_format == "GRBG":
                        bgr_frame = cv2.cvtColor(frame, cv2.COLOR_BayerGR2BGR)
                    elif self.current_format == "RGGB":
                        bgr_frame = cv2.cvtColor(frame, cv2.COLOR_BayerRG2BGR)
                    else:
                        # Default Bayer pattern
                        bgr_frame = cv2.cvtColor(frame, cv2.COLOR_BayerBG2BGR)
                else:
                    # For 12-bit or other formats, convert to 8-bit first
                    frame_8bit = (frame / frame.max() * 255).astype(np.uint8)
                    bgr_frame = cv2.cvtColor(frame_8bit, cv2.COLOR_BayerBG2BGR)

                return bgr_frame
            except Exception as e:
                print(f"⚠️ {self.cam_id} Bayer processing failed: {e}, using raw frame")
                return frame
        else:
            # Already in BGR or YUV format
            return frame

    def read_frames(self) -> Generator[bytes, None, None]:
        """Generator that yields NV12 frames from OX03C10 sensor"""
        print(f"🎬 Starting frame capture for {self.cam_id}")

        frame_count = 0
        error_count = 0
        max_errors = 10  # Allow some errors before giving up

        try:
            while True:
                ret, frame = self.cap.read()
                if not ret:
                    error_count += 1
                    if error_count > max_errors:
                        print(f"❌ {self.cam_id}: Too many capture errors, stopping")
                        break
                    continue

                error_count = 0
                frame_count += 1

                try:
                    if self.current_format == 'NV12' and len(frame.shape) == 2:
                        expected_len = int(self.H * self.W * 3 / 2)
                        nv12_bytes = frame.tobytes()
                        if len(nv12_bytes) != expected_len:
                            raise ValueError(f"unexpected NV12 buffer length {len(nv12_bytes)} (expected {expected_len})")
                        yield nv12_bytes
                        continue

                    processed_frame = self._process_raw_frame(frame)
                    if len(processed_frame.shape) == 3 and processed_frame.shape[2] == 3:
                        nv12_data = self._bgr_to_nv12(processed_frame)
                        yield nv12_data
                    else:
                        print(f"⚠️ {self.cam_id}: Unexpected frame format: {processed_frame.shape}")
                        continue

                except Exception as e:
                    print(f"❌ {self.cam_id}: Frame processing error: {e}")
                    continue

                if frame_count % 200 == 0:
                    print(f"📊 {self.cam_id}: {frame_count} frames captured")

        except KeyboardInterrupt:
            print(f"🛑 {self.cam_id}: Capture interrupted by user")
        except Exception as e:
            print(f"❌ {self.cam_id}: Capture error: {e}")
        finally:
            print(f"🔚 {self.cam_id}: Frame capture stopped (captured {frame_count} frames)")
            self.cap.release()

    def __del__(self):
        """Cleanup resources"""
        if hasattr(self, 'cap') and self.cap.isOpened():
            self.cap.release()
