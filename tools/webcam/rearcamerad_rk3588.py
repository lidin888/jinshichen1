#!/usr/bin/env python3
"""
USB Rear Camera Daemon for RK3588
Captures AHD side cameras via USB and publishes via VisionIPC
Based on lubancat V4L2 patterns and nagaspilot camera infrastructure
"""

import os
import cv2
import fcntl
import numpy as np
import threading
from typing import Optional
from dataclasses import dataclass

from cereal import log
import cereal.messaging as messaging
from msgq.visionipc import VisionIpcServer, VisionStreamType
from openpilot.common.realtime import Ratekeeper
from openpilot.system.swaglog import cloudlog


@dataclass
class CameraConfig:
    """Configuration for rear camera"""
    device: str
    stream_type: VisionStreamType
    service_name: str
    width: int = 1280
    height: int = 720
    fps: int = 15
    overlay_width: int = 640
    overlay_height: int = 360


class USBCamera:
    """
    USB V4L2 camera capture
    Pattern from lubancat v4l2cam.cpp and camera_rk3588.py
    """
    def __init__(self, config: CameraConfig):
        self.config = config
        self.cap: Optional[cv2.VideoCapture] = None
        self.frame_id = 0

    def open(self) -> bool:
        """Open V4L2 device with OpenCV"""
        try:
            # Check if device exists
            if not os.path.exists(self.config.device):
                cloudlog.error(f"Device not found: {self.config.device}")
                return False

            # Open with V4L2 backend (from lubancat pattern)
            self.cap = cv2.VideoCapture(self.config.device, cv2.CAP_V4L2)

            if not self.cap.isOpened():
                cloudlog.error(f"Failed to open {self.config.device}")
                return False

            # Set format: YUYV 1280x720 @ 15fps (from lubancat camerawidget.cpp:47)
            self.cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc('Y', 'U', 'Y', 'V'))
            self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.config.width)
            self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.config.height)
            self.cap.set(cv2.CAP_PROP_FPS, self.config.fps)

            # Verify settings
            actual_w = int(self.cap.get(cv2.CAP_PROP_FRAME_WIDTH))
            actual_h = int(self.cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
            actual_fps = self.cap.get(cv2.CAP_PROP_FPS)

            cloudlog.info(f"✅ Opened {self.config.device}: {actual_w}x{actual_h} @ {actual_fps}fps")
            return True

        except Exception as e:
            cloudlog.error(f"Failed to open camera: {e}")
            return False

    def read_frame(self) -> Optional[np.ndarray]:
        """Read frame and convert to BGR"""
        if not self.cap:
            return None

        ret, frame = self.cap.read()
        if not ret or frame is None:
            cloudlog.warning(f"Failed to read frame from {self.config.device}")
            return None

        return frame

    def close(self):
        """Close camera"""
        if self.cap:
            self.cap.release()
            cloudlog.info(f"Closed {self.config.device}")


def bgr_to_nv12(bgr_frame: np.ndarray, target_w: int, target_h: int) -> bytes:
    """
    Convert BGR to NV12 format
    Reuses pattern from camera_rk3588.py:136-188
    """
    try:
        # Resize first using cv2 (hardware RGA resize can be added later)
        if bgr_frame.shape[1] != target_w or bgr_frame.shape[0] != target_h:
            bgr_frame = cv2.resize(bgr_frame, (target_w, target_h))

        # Convert BGR to YUV420 (I420)
        yuv_frame = cv2.cvtColor(bgr_frame, cv2.COLOR_BGR2YUV_I420)

        height, width = target_h, target_w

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
        cloudlog.error(f"BGR to NV12 conversion error: {e}")
        # Fallback: grayscale
        gray = cv2.cvtColor(bgr_frame, cv2.COLOR_BGR2GRAY)
        gray = cv2.resize(gray, (target_w, target_h))
        y_plane = gray.flatten()
        uv_plane = np.zeros(target_w * target_h // 2, dtype=np.uint8)
        return np.concatenate([y_plane, uv_plane]).tobytes()


def camera_thread(config: CameraConfig):
    """
    Camera capture and publishing thread
    Pattern from camerad_rk3588.py:186-240
    """
    cloudlog.info(f"🎬 Starting {config.service_name} camera thread")

    # Initialize camera
    camera = USBCamera(config)
    if not camera.open():
        cloudlog.error(f"❌ Cannot open camera {config.device}")
        return

    # Initialize VisionIPC server (pattern from camerad_rk3588.py)
    vipc_server = VisionIpcServer("rearcamerad")
    vipc_server.create_buffers(
        config.stream_type,
        4,  # 4 buffers
        False,  # RGB=False (we're using NV12)
        config.overlay_width,
        config.overlay_height
    )
    vipc_server.start_listener()

    # Initialize messaging
    pm = messaging.PubMaster([config.service_name])

    # Main capture loop
    rk = Ratekeeper(config.fps)
    frame_id = 0

    cloudlog.info(f"✅ {config.service_name} daemon running")

    try:
        while True:
            # Read frame from USB camera
            frame_bgr = camera.read_frame()
            if frame_bgr is None:
                rk.keep_time()
                continue

            # Resize and convert BGR → NV12 (640x360 overlay size)
            frame_nv12 = bgr_to_nv12(frame_bgr, config.overlay_width, config.overlay_height)

            # Publish to VisionIPC
            vipc_server.send(
                config.stream_type,
                frame_nv12,
                frame_id,
                0,  # timestamp_sof (can be improved)
                0   # timestamp_eof
            )

            # Emit camera state message
            msg = messaging.new_message(config.service_name)
            msg.valid = True
            cs = getattr(msg, config.service_name.replace("State", ""))
            cs.frameId = frame_id
            cs.timestampSof = 0
            cs.timestampEof = 0
            pm.send(config.service_name, msg)

            frame_id += 1
            rk.keep_time()

    except KeyboardInterrupt:
        cloudlog.info(f"🛑 Stopping {config.service_name}")
    finally:
        camera.close()


def main():
    """Main entry point - starts both rear camera threads"""

    # Check if we're on RK3588
    try:
        with open('/proc/device-tree/compatible', 'r') as f:
            compatible = f.read()
            if 'rk3588' not in compatible.lower():
                cloudlog.error("Not running on RK3588, exiting")
                return
    except:
        cloudlog.warning("Cannot detect hardware, continuing anyway")

    # Camera configurations
    configs = [
        CameraConfig(
            device="/dev/video2",
            stream_type=VisionStreamType.VISION_STREAM_REAR_LEFT,
            service_name="rearLeftCameraState"
        ),
        CameraConfig(
            device="/dev/video3",
            stream_type=VisionStreamType.VISION_STREAM_REAR_RIGHT,
            service_name="rearRightCameraState"
        )
    ]

    cloudlog.info("🎬 Starting rear camera daemon")

    # Start threads
    threads = []
    for config in configs:
        t = threading.Thread(target=camera_thread, args=(config,), daemon=True)
        t.start()
        threads.append(t)

    # Wait for threads
    for t in threads:
        t.join()


if __name__ == "__main__":
    main()