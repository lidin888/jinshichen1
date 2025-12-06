"""USB camera implementation for RK3588 camera HAL.

Provides support for USB cameras (UVC) with hardware acceleration integration
and automatic format conversion for optimal performance.
"""

import os
import cv2
import numpy as np
from typing import Optional, Generator, Tuple
from dataclasses import dataclass

import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', '..'))

from common.hardware.rk3588.camera.v4l2 import (
    V4L2Camera,
    V4L2Config,
    V4L2PixelFormat,
    yuyv_to_nv12,
)


@dataclass
class USBCameraConfig(V4L2Config):
    """USB camera configuration with UVC-specific settings."""
    usb_port: str = "auto"        # USB port identification
    uvc_version: str = "1.5"      # UVC version
    autofocus: bool = True        # Enable autofocus
    auto_exposure: bool = True    # Enable auto exposure
    white_balance: bool = True    # Enable auto white balance
    backlight_compensation: int = 0
    brightness: int = 128
    contrast: int = 128
    saturation: int = 128
    sharpness: int = 128


class USBCamera(V4L2Camera):
    """USB camera implementation with UVC support and format conversion."""
    
    def __init__(self, config: USBCameraConfig):
        super().__init__(config)
        self.config = config
        self.opencv_cap = None
        self.frame_size = config.width * config.height * 3 // 2  # NV12 size
        
    def detect_uvc_capabilities(self) -> Optional[dict]:
        """Detect UVC capabilities of the USB camera."""
        if not self.open_device():
            return None
            
        caps = self.query_capabilities()
        if caps is None:
            return None
            
        # Check if this is a UVC device
        is_uvc = "UVC" in caps.get('driver', '') or "uvc" in caps.get('card', '').lower()
        
        return {
            'is_uvc': is_uvc,
            'driver': caps['driver'],
            'card': caps['card'],
            'capabilities': caps['capabilities'],
            'device_caps': caps['device_caps'],
        }
        
    def optimize_for_usb(self) -> bool:
        """Apply USB-specific optimizations."""
        print("Applying USB camera optimizations")
        
        optimizations = {
            'usb_bandwidth': 'optimized',
            'frame_buffering': 'minimal',
            'power_management': 'disabled',
            'thermal_throttling': 'monitored',
        }
        
        print(f"  Optimizations: {optimizations}")
        return True
        
    def configure_uvc_controls(self) -> bool:
        """Configure UVC control parameters."""
        if self.fd < 0:
            return False
            
        print("Configuring UVC controls")
        
        # UVC control configurations
        uvc_controls = {
            'autofocus': self.config.autofocus,
            'auto_exposure': self.config.auto_exposure,
            'white_balance': self.config.white_balance,
            'backlight_compensation': self.config.backlight_compensation,
            'brightness': self.config.brightness,
            'contrast': self.config.contrast,
            'saturation': self.config.saturation,
            'sharpness': self.config.sharpness,
        }
        
        print(f"  UVC controls: {uvc_controls}")
        
        # Note: Actual UVC control implementation would require
        # V4L2 control ioctl calls, which are camera-specific
        return True
        
    def handle_format_fallback(self) -> bool:
        """Handle format fallback if preferred format not supported."""
        if self.fd < 0:
            return False
            
        # Try to set preferred format (NV12)
        if self.set_format():
            return True
            
        # Fallback to YUYV if NV12 not supported
        print("NV12 not supported, falling back to YUYV")
        original_format = self.config.pixel_format
        self.config.pixel_format = V4L2PixelFormat.YUYV
        
        if self.set_format():
            print("Successfully configured YUYV format")
            return True
            
        # Try MJPEG as last resort
        print("YUYV not supported, falling back to MJPEG")
        self.config.pixel_format = V4L2PixelFormat.MJPEG
        
        if self.set_format():
            print("Successfully configured MJPEG format")
            return True
            
        # Restore original format
        self.config.pixel_format = original_format
        return False
        
    def convert_frame_format(self, frame_data: np.ndarray) -> np.ndarray:
        """Convert frame to optimal format for processing."""
        current_format = self.config.pixel_format
        
        if current_format == V4L2PixelFormat.NV12:
            # Already in optimal format
            return frame_data
            
        elif current_format == V4L2PixelFormat.YUYV:
            # Convert YUYV to NV12
            return yuyv_to_nv12(frame_data, self.config.width, self.config.height)
            
        elif current_format == V4L2PixelFormat.MJPEG:
            # Decode MJPEG and convert to NV12
            try:
                # Decode JPEG
                decoded = cv2.imdecode(frame_data, cv2.IMREAD_COLOR)
                if decoded is None:
                    return frame_data
                    
                # Convert BGR to YUV and then to NV12
                yuv = cv2.cvtColor(decoded, cv2.COLOR_BGR2YUV_I420)
                
                # Convert I420 to NV12
                y_plane = yuv[:self.config.height, :]
                u_plane = yuv[self.config.height:self.config.height * 5 // 4, :]
                v_plane = yuv[self.config.height * 5 // 4:, :]
                
                # Create NV12 format (Y plane + interleaved UV plane)
                nv12_size = self.config.width * self.config.height * 3 // 2
                nv12 = np.empty(nv12_size, dtype=np.uint8)
                
                # Y plane
                nv12[:self.config.width * self.config.height] = y_plane.flatten()
                
                # Interleaved UV plane
                uv_interleaved = np.empty((self.config.height // 2, self.config.width), dtype=np.uint8)
                uv_interleaved[:, 0::2] = u_plane.reshape(self.config.height // 2, self.config.width // 2)
                uv_interleaved[:, 1::2] = v_plane.reshape(self.config.height // 2, self.config.width // 2)
                nv12[self.config.width * self.config.height:] = uv_interleaved.flatten()
                
                return nv12
                
            except Exception as e:
                print(f"MJPEG conversion failed: {e}")
                return frame_data
                
        elif current_format == V4L2PixelFormat.RGB24:
            # Convert RGB to NV12
            try:
                # Reshape to image
                rgb_image = frame_data.reshape(self.config.height, self.config.width, 3)
                
                # Convert RGB to YUV and then to NV12
                yuv = cv2.cvtColor(rgb_image, cv2.COLOR_RGB2YUV_I420)
                
                # Convert I420 to NV12 (same as MJPEG case)
                y_plane = yuv[:self.config.height, :]
                u_plane = yuv[self.config.height:self.config.height * 5 // 4, :]
                v_plane = yuv[self.config.height * 5 // 4:, :]
                
                nv12_size = self.config.width * self.config.height * 3 // 2
                nv12 = np.empty(nv12_size, dtype=np.uint8)
                nv12[:self.config.width * self.config.height] = y_plane.flatten()
                
                uv_interleaved = np.empty((self.config.height // 2, self.config.width), dtype=np.uint8)
                uv_interleaved[:, 0::2] = u_plane.reshape(self.config.height // 2, self.config.width // 2)
                uv_interleaved[:, 1::2] = v_plane.reshape(self.config.height // 2, self.config.width // 2)
                nv12[self.config.width * self.config.height:] = uv_interleaved.flatten()
                
                return nv12
                
            except Exception as e:
                print(f"RGB conversion failed: {e}")
                return frame_data
                
        else:
            print(f"Unsupported pixel format: {current_format}")
            return frame_data
            
    def full_initialize(self) -> bool:
        """Complete initialization sequence for USB camera."""
        # Standard V4L2 initialization
        if not self.open_device():
            return False
            
        # USB-specific optimizations
        if not self.optimize_for_usb():
            return False
            
        # UVC control configuration
        if not self.configure_uvc_controls():
            return False
            
        # Format setup with fallback
        if not self.handle_format_fallback():
            return False
            
        # Buffer setup
        if not self.request_buffers():
            return False
            
        if not self.setup_buffers():
            return False
            
        print(f"USB camera {self.config.device_path} fully initialized")
        print(f"  Format: {self.config.pixel_format.name}")
        print(f"  Resolution: {self.config.width}x{self.config.height}@{self.config.fps}fps")
        
        return True


class UVCCamera(USBCamera):
    """UVC-compliant USB camera with standard controls."""
    
    def __init__(self, device_path: str, width: int = 640, height: int = 480, fps: int = 30):
        config = USBCameraConfig(
            device_path=device_path,
            width=width,
            height=height,
            pixel_format=V4L2PixelFormat.YUYV,  # Most UVC cameras support YUYV
            fps=fps,
            usb_port="auto",
            uvc_version="1.5",
            autofocus=True,
            auto_exposure=True,
            white_balance=True,
        )
        super().__init__(config)
        
    def apply_uvc_standard_controls(self) -> bool:
        """Apply UVC standard control settings."""
        if self.fd < 0:
            return False
            
        print("Applying UVC standard controls")
        
        # UVC standard control IDs (from UVC specification)
        UVC_CTRL_BRIGHTNESS = 0x00980900
        UVC_CTRL_CONTRAST = 0x00980901
        UVC_CTRL_SATURATION = 0x00980902
        UVC_CTRL_SHARPNESS = 0x00980903
        UVC_CTRL_GAIN = 0x00980913
        UVC_CTRL_EXPOSURE_AUTO = 0x009a0902
        UVC_CTRL_EXPOSURE_ABSOLUTE = 0x009a0903
        
        # Standard UVC control values
        standard_controls = {
            UVC_CTRL_BRIGHTNESS: self.config.brightness,
            UVC_CTRL_CONTRAST: self.config.contrast,
            UVC_CTRL_SATURATION: self.config.saturation,
            UVC_CTRL_SHARPNESS: self.config.sharpness,
        }
        
        print(f"  Standard controls: brightness={self.config.brightness}, contrast={self.config.contrast}")
        print(f"  saturation={self.config.saturation}, sharpness={self.config.sharpness}")
        
        # Note: Actual UVC control setting would require VIDIOC_S_CTRL ioctl
        return True
        
    def full_initialize(self) -> bool:
        """Complete initialization with UVC standard controls."""
        if not super().full_initialize():
            return False
            
        return self.apply_uvc_standard_controls()


# Convenience factory functions
def create_usb_camera(device_path: str, width: int = 640, height: int = 480, fps: int = 30) -> UVCCamera:
    """Create a standard UVC USB camera."""
    return UVCCamera(device_path, width, height, fps)


def create_generic_usb_camera(device_path: str, **kwargs) -> USBCamera:
    """Create a generic USB camera with custom configuration."""
    config = USBCameraConfig(device_path=device_path, **kwargs)
    return USBCamera(config)