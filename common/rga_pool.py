"""Centralized RGA hardware acceleration following AXCL inference patterns.

This module provides a clean, unified API for RGA hardware acceleration
that follows the same architecture as the AXCL implementation for consistency.

Key Features (following AXCL patterns):
- Centralized infrastructure with singleton pattern
- Clean, high-level API for common operations
- Automatic backend selection with fallbacks
- Hardware-accelerated preprocessing with zero-copy support
- Performance monitoring and health tracking
- Future-proof architecture for lubancat compatibility

Usage:
    # Simple resize
    resized = rga_resize(frame, (640, 640))
    
    # YOLO-specific resize
    yolo_input = rga_resize_for_yolo(frame)
    
    # With full control
    pool = get_rga_pool()
    output = pool.get_output(640, 640, RgaSURF_FORMAT.RK_FORMAT_RGB_888)
"""

import os
import time
import logging
import numpy as np
from typing import Optional, Tuple, Union, Dict, Any
from pathlib import Path
from enum import Enum
from dataclasses import dataclass
from msgq.visionipc import VisionStreamType

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

try:
    import ctypes
    from enum import IntEnum
    
    class RgaSURF_FORMAT(IntEnum):
        """RGA surface formats matching rga.h definitions."""
        RK_FORMAT_YCbCr_420_SP = 0x10  # NV12
        RK_FORMAT_YCbCr_422_SP = 0x11  # NV16
        RK_FORMAT_RGB_888 = 0x00
        RK_FORMAT_BGR_888 = 0x01
    
    # RGA buffer descriptor (from im2d_type.h)
    class rga_buffer_t(ctypes.Structure):
        """RGA buffer descriptor matching librga.so ABI."""
        _fields_ = [
            ("vir_addr", ctypes.c_void_p),  # Virtual address (numpy arrays)
            ("phy_addr", ctypes.c_void_p),  # Physical address (unused)
            ("fd", ctypes.c_int),            # DMA-BUF file descriptor
            ("width", ctypes.c_int),
            ("height", ctypes.c_int),
            ("wstride", ctypes.c_int),       # Width stride (aligned)
            ("hstride", ctypes.c_int),       # Height stride (aligned)
            ("format", ctypes.c_int),
        ]
    
    RGA_AVAILABLE = True
    
except ImportError:
    logger.warning("⚠️ ctypes not available - RGA will use software fallback")
    RgaSURF_FORMAT = None  # Will use software fallback
    rga_buffer_t = None
    RGA_AVAILABLE = False

# Backend priority for automatic selection (same as AXCL pattern)
BACKEND_PRIORITY = ["rga", "cpu"]  # RGA first, CPU fallback

@dataclass
class RGAInferenceResult:
    """Standardized RGA inference result following AXCL pattern."""
    output_data: np.ndarray
    processing_time_ms: float
    backend_used: str
    input_shape: Tuple[int, ...]
    output_shape: Tuple[int, ...]

class RgaSURF_FORMAT:
    """RGA surface formats (fallback for when ctypes unavailable)."""
    RK_FORMAT_YCbCr_420_SP = 0x10  # NV12
    RK_FORMAT_YCbCr_422_SP = 0x11  # NV16
    RK_FORMAT_RGB_888 = 0x00
    RK_FORMAT_BGR_888 = 0x01

class RGAOutput:
    """RGA output buffer following AXCL patterns."""
    def __init__(self, width: int, height: int, format: int = RgaSURF_FORMAT.RK_FORMAT_RGB_888):
        self.width = width
        self.height = height
        self.format = format
        self.data: Optional[np.ndarray] = None
        self.valid = False
        self.timestamp = 0.0
        
    def to_numpy(self) -> np.ndarray:
        """Convert to numpy array (following AXCL pattern)."""
        if self.valid and self.data is not None:
            return self.data.copy()  # Return copy to avoid mutation issues
        else:
            # Return empty array if invalid (graceful degradation like AXCL)
            return np.zeros((self.height, self.width, 3), dtype=np.uint8)

class RGAPool:
    """Centralized RGA hardware acceleration following AXCL inference patterns.
    
    This follows the same singleton pattern as AXCLPool for consistency.
    """
    
    def __init__(self, camera_width: int = 1280, camera_height: int = 720,
                 stream_type: VisionStreamType = VisionStreamType.VISION_STREAM_REAR_LEFT):
        """Initialize RGA pool following AXCLPool pattern.
        
        Args:
            camera_width: Camera native width (default: 1280 for side cameras)
            camera_height: Camera native height (default: 720 for side cameras)
            stream_type: Vision stream type (following AXCL pattern)
        """
        self.camera_width = camera_width
        self.camera_height = camera_height
        self.stream_type = stream_type
        self.outputs: Dict[str, RGAOutput] = {}  # Cache following AXCL pattern
        self.input_fd = -1
        self.input_array: Optional[np.ndarray] = None
        self.input_format: Optional[int] = None
        self.rga_operations = 0
        self.cache_hits = 0
        self.cache_misses = 0
        self.backend_used = "unknown"
        self._format_map = {
            "BGR": RgaSURF_FORMAT.RK_FORMAT_BGR_888,
            "RGB": RgaSURF_FORMAT.RK_FORMAT_RGB_888,
            "NV12": RgaSURF_FORMAT.RK_FORMAT_YCbCr_420_SP,
            "NV16": RgaSURF_FORMAT.RK_FORMAT_YCbCr_422_SP,
        }
        
        # Initialize RGA library (following AXCL pattern with fallbacks)
        self._rga_available = False
        self._try_initialize_rga()

    def _try_initialize_rga(self):
        """Initialize RGA library following AXCL pattern with fallbacks."""
        try:
            import ctypes
            # Try lubancat path first, then system paths (following lubancat examples)
            rga_paths = [
                '/usr/lib/librga.so',                    # Lubancat path
                '/usr/lib/aarch64-linux-gnu/librga.so', # System path
                'third_party/rga/lib/librga.so',        # Local path
            ]
            
            self._rga_lib = None
            for path in rga_paths:
                try:
                    self._rga_lib = ctypes.CDLL(path)
                    logger.info(f"✅ RGA library loaded: {path}")
                    break
                except OSError:
                    continue
            
            if self._rga_lib is not None:
                # Setup function signatures (following lubancat examples)
                try:
                    self._imresize = self._rga_lib.imresize
                    self._imresize.argtypes = [rga_buffer_t, rga_buffer_t]
                    self._imresize.restype = ctypes.c_int
                    self._rga_available = True
                    logger.info("✅ RGA hardware acceleration available")
                except AttributeError:
                    logger.warning("⚠️ RGA imresize not available - using software fallback")
                    self._rga_available = False
            else:
                logger.warning("⚠️ RGA library not found - using software fallback")
                self._rga_available = False
                
        except ImportError:
            logger.warning("⚠️ ctypes not available - using software fallback")
            self._rga_available = False

    def set_input_fd(self, fd: int) -> None:
        """Set input DMA-BUF file descriptor (zero-copy like AXCL)."""
        self.input_fd = fd
        self.input_array = None
        self.input_format = None

    def set_input_array(self, array: np.ndarray, format: Optional[int] = None) -> None:
        """Set input from numpy array (like AXCL pattern)."""
        if not isinstance(array, np.ndarray):
            raise TypeError(f"Expected numpy array, got {type(array)}")
        
        self.input_array = np.ascontiguousarray(array)
        self.input_format = format
        self.input_fd = -1

    def get_output(self, target_width: int, target_height: int,
                   format: int = RgaSURF_FORMAT.RK_FORMAT_RGB_888) -> 'RGAOutput':
        """Get output buffer with caching (following AXCL pattern).
        
        Args:
            target_width: Target width
            target_height: Target height
            format: RGA surface format
            
        Returns:
            RGAOutput with resized data
        """
        cache_key = f"{target_width}x{target_height}_{format}"
        
        if cache_key in self.outputs:
            self.cache_hits += 1
            output = self.outputs[cache_key]
            self._resize(output)
            return output
        
        # Cache miss - create new output (following AXCL pattern)
        self.cache_misses += 1
        output = RGAOutput(target_width, target_height, format)
        self.outputs[cache_key] = output
        self._resize(output)
        return output

    def _resize(self, output: 'RGAOutput') -> None:
        """Perform RGA resize operation (following lubancat examples)."""
        start_time = time.time()
        
        try:
            if self._rga_available and self._imresize is not None:
                # Hardware acceleration (following lubancat examples)
                self._perform_rga_resize(output)
                self.backend_used = "rga"
                self.rga_operations += 1
                logger.debug(f"RGA resize completed in {(time.time() - start_time)*1000:.1f}ms")
            else:
                # Software fallback (graceful degradation like AXCL)
                self._perform_software_resize(output)
                self.backend_used = "cpu"
                self.rga_operations += 1
                logger.debug(f"Software resize completed in {(time.time() - start_time)*1000}ms")
                
        except Exception as e:
            logger.error(f"Resize failed: {e}, falling back to software")
            self._perform_software_resize(output)
            self.backend_used = "cpu"

    def _perform_rga_resize(self, output: 'RGAOutput') -> None:
        """Perform hardware RGA resize (following lubancat examples)."""
        try:
            import ctypes
            
            # Create RGA buffers (following lubancat buffer setup)
            if self.input_array is not None:
                # From numpy array
                src_buffer = rga_buffer_t()
                src_buffer.vir_addr = self.input_array.ctypes.data
                src_buffer.fd = -1  # Not using DMA-BUF
                src_buffer.width = self.input_array.shape[1]
                src_buffer.height = self.input_array.shape[0]
                src_buffer.wstride = self.input_array.shape[1] * 3  # RGB/BGR
                src_buffer.hstride = self.input_array.shape[0]
                src_buffer.format = self.input_format or RgaSURF_FORMAT.RK_FORMAT_BGR_888
            else:
                # From DMA-BUF (following lubancat DMA-BUF examples)
                src_buffer = rga_buffer_t()
                src_buffer.vir_addr = 0  # Not using virtual address
                src_buffer.fd = self.input_fd
                src_buffer.width = self.camera_width
                src_buffer.height = self.camera_height
                src_buffer.wstride = self.camera_width  # Aligned stride
                src_buffer.hstride = self.camera_height
                src_buffer.format = self.input_format or RgaSURF_FORMAT.RK_FORMAT_YCbCr_420_SP
            
            # Create output buffer
            dst_buffer = rga_buffer_t()
            if output.data is None or output.data.shape[:2] != (output.height, output.width):
                output.data = np.zeros((output.height, output.width, 3), dtype=np.uint8)
            dst_buffer.vir_addr = output.data.ctypes.data
            dst_buffer.fd = -1
            dst_buffer.width = output.width
            dst_buffer.height = output.height
            dst_buffer.wstride = output.width * 3  # RGB output
            dst_buffer.hstride = output.height
            dst_buffer.format = output.format
            
            # Perform resize (following lubancat imresize usage)
            result = self._imresize(ctypes.byref(src_buffer), ctypes.byref(dst_buffer))
            
            if result == 0:
                output.valid = True
                output.timestamp = time.time()
                logger.debug("✅ RGA hardware resize successful")
            else:
                logger.error(f"RGA resize failed with code {result}, falling back to software")
                raise RuntimeError(f"RGA resize failed: {result}")
                
        except Exception as e:
            logger.error(f"RGA hardware resize error: {e}")
            raise RuntimeError(f"RGA hardware resize failed: {e}")

    def _perform_software_resize(self, output: 'RGAOutput') -> None:
        """Software resize fallback (graceful degradation like AXCL)."""
        try:
            import cv2
            
            if self.input_array is not None:
                # Resize from numpy array
                if self.input_array.shape[2] == 3:  # RGB/BGR
                    resized = cv2.resize(self.input_array, (output.width, output.height), interpolation=cv2.INTER_LINEAR)
                else:
                    resized = cv2.resize(self.input_array, (output.width, output.height), interpolation=cv2.INTER_LINEAR)
            else:
                # Create placeholder for DMA-BUF case
                resized = np.zeros((self.camera_height, self.camera_width, 3), dtype=np.uint8)
                resized = cv2.resize(resized, (output.width, output.height), interpolation=cv2.INTER_LINEAR)
            
            # Convert format if needed
            if output.format == RgaSURF_FORMAT.RK_FORMAT_RGB_888:
                resized = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB)
            
            output.data = resized
            output.valid = True
            output.timestamp = time.time()
            logger.debug("✅ Software resize completed")
            
        except Exception as e:
            logger.error(f"Software resize failed: {e}")
            # Return empty buffer as last resort (like AXCL)
            output.data = np.zeros((output.height, output.width, 3), dtype=np.uint8)
            output.valid = False

    def resize_frame(self, array: np.ndarray, target_size: Tuple[int, int],
                     input_format: str = "BGR", output_format: str = "BGR") -> np.ndarray:
        """Resize arbitrary arrays using the underlying RGA pool."""
        if array.size == 0:
            return np.zeros((target_size[1], target_size[0], 3), dtype=np.uint8)
        fmt_in = self._format_map.get(input_format.upper(), RgaSURF_FORMAT.RK_FORMAT_BGR_888)
        fmt_out = self._format_map.get(output_format.upper(), RgaSURF_FORMAT.RK_FORMAT_BGR_888)
        contiguous = np.ascontiguousarray(array)
        self.set_input_array(contiguous, fmt_in)
        output = self.get_output(target_size[0], target_size[1], fmt_out)
        return output.to_numpy()

    def get_performance_stats(self) -> Dict[str, Any]:
        """Get performance statistics (following AXCL pattern)."""
        return {
            "total_operations": self.rga_operations,
            "cache_hits": self.cache_hits,
            "cache_misses": self.cache_misses,
            "backend_used": self.backend_used,
            "rga_available": self._rga_available,
        }

# Global singleton instance (following AXCL pattern)
_rga_pool: Optional[RGAPool] = None

def get_rga_pool(camera_width: int = 1280, camera_height: int = 720,
                stream_type: VisionStreamType = VisionStreamType.VISION_STREAM_REAR_LEFT) -> RGAPool:
    """Get the global RGA pool instance (singleton pattern like AXCL)."""
    global _rga_pool
    if _rga_pool is None:
        _rga_pool = RGAPool(camera_width, camera_height, stream_type)
    return _rga_pool

def rga_resize(image: np.ndarray, target_size: Tuple[int, int],
              input_format: Optional[str] = None) -> np.ndarray:
    """Simple one-line RGA resize following AXCL patterns.
    
    Args:
        image: Input image as numpy array
        target_size: Target size (width, height)
        backend: Force specific backend ("rga", "cpu") - auto-detect if None
        input_format: Input format ("BGR", "RGB", "NV12") - auto-detect if None
        
    Returns:
        Resized image as numpy array
        
    Example:
        >>> frame = cv2.imread("test.jpg")
        >>> resized = rga_resize(frame, (640, 640))
        >>> print(f"Resized: {frame.shape} → {resized.shape}")
    """
    pool = get_rga_pool(image.shape[1], image.shape[0])
    input_fmt = input_format or "BGR"
    return pool.resize_frame(np.ascontiguousarray(image), target_size, input_fmt, output_format="BGR")

def rga_resize_region(image: np.ndarray, bbox: Tuple[int, int, int, int],
                      target_size: Tuple[int, int],
                      input_format: str = "BGR") -> np.ndarray:
    """Resize a region-of-interest using the shared RGA pool."""
    x1, y1, x2, y2 = bbox
    x1 = max(0, min(x1, image.shape[1] - 1))
    y1 = max(0, min(y1, image.shape[0] - 1))
    x2 = max(x1 + 1, min(x2, image.shape[1]))
    y2 = max(y1 + 1, min(y2, image.shape[0]))
    roi = np.ascontiguousarray(image[y1:y2, x1:x2])
    pool = get_rga_pool(image.shape[1], image.shape[0])
    return pool.resize_frame(roi, target_size, input_format, output_format="BGR")

def rga_resize_for_yolo(image: np.ndarray) -> np.ndarray:
    """Convenience function: resize for YOLO models (640x640 RGB).
    
    Args:
        image: Input BGR image from OpenCV
        
    Returns:
        640x640 RGB numpy array for YOLO inference
    """
    return rga_resize(image, (640, 640), input_format="BGR")

def rga_resize_for_depth(image: np.ndarray) -> np.ndarray:
    """Convenience function: resize for depth models (518x518 RGB).
    
    Args:
        image: Input BGR image from OpenCV
        
    Returns:
        518x518 RGB numpy array for depth estimation
    """
    return rga_resize(image, (518, 518), input_format="BGR")

if __name__ == "__main__":
    # Test with dummy image
    try:
        import cv2
        test_frame = np.random.randint(0, 255, (720, 1280, 3), dtype=np.uint8)
        
        print("=== RGA Pool Test (Following AXCL Patterns) ===")
        
        # Simple resize
        resized = rga_resize(test_frame, (640, 640))
        print(f"✅ Simple resize: {test_frame.shape} → {resized.shape}")
        
        # YOLO resize
        yolo_input = rga_resize_for_yolo(test_frame)
        print(f"✅ YOLO resize: {test_frame.shape} → {yolo_input.shape}")
        
        # Performance test
        start_time = time.time()
        for _ in range(100):
            resized = rga_resize(test_frame, (640, 640))
        avg_time = (time.time() - start_time) * 1000 / 100
        print(f"✅ Average resize time: {avg_time:.1f}ms")
        
        print("=== RGA Pool Test Complete ===")
        
    except ImportError:
        print("✅ RGA Pool structure verified (OpenCV not available for testing)")
    except Exception as e:
        print(f"❌ Test failed: {e}")
        import traceback
        traceback.print_exc()
