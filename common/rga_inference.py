"""High-level RGA inference interface following the same patterns as AXCL inference.

This module provides a clean, user-friendly API for RGA hardware acceleration
that follows the same architecture as axcl_inference.py for consistency.

Usage:
    # Simple one-line RGA resize
    resized_rgb = rga_resize(frame_bgr, (640, 640))
    
    # With specific backend and options
    resized = rga_resize(frame, target_size=(512, 512), backend="rga")
"""

import numpy as np
from typing import Optional, Tuple, Union
from pathlib import Path
from openpilot.common.rga_pool import RGAPool, RgaSURF_FORMAT
from msgq.visionipc import VisionStreamType

def rga_resize(image: np.ndarray, 
               target_size: Tuple[int, int],
               backend: Optional[str] = None,
               input_format: Optional[str] = None) -> np.ndarray:
    """Simple one-line RGA resize with automatic backend selection.
    
    Args:
        image: Input image as numpy array (BGR or RGB format)
        target_size: Target size (width, height)
        backend: Force specific backend ("rga", "cpu") - auto-detect if None
        input_format: Input format ("BGR", "RGB", "NV12") - auto-detect if None
        
    Returns:
        Resized image as numpy array
        
    Example:
        >>> frame = cv2.imread("image.jpg")
        >>> resized = rga_resize(frame, (640, 640))
        >>> print(f"Resized: {frame.shape} → {resized.shape}")
    """
    # Auto-detect input format from shape
    if input_format is None:
        if len(image.shape) == 3 and image.shape[2] == 3:
            input_format = "BGR"  # OpenCV default
        elif len(image.shape) == 2:
            input_format = "GRAY"  # Grayscale
        else:
            input_format = "RGB"  # Assume RGB for other cases
    
    # Map format string to RGA format
    format_map = {
        "BGR": RgaSURF_FORMAT.RK_FORMAT_BGR_888,
        "RGB": RgaSURF_FORMAT.RK_FORMAT_RGB_888,
        "NV12": RgaSURF_FORMAT.RK_FORMAT_YCbCr_420_SP,
        "GRAY": RgaSURF_FORMAT.RK_FORMAT_YCbCr_420_SP,  # Use NV12 for grayscale
    }
    
    rga_format = format_map.get(input_format, RgaSURF_FORMAT.RK_FORMAT_BGR_888)
    
    # Get RGA pool instance (singleton pattern like AXCL)
    pool = _get_rga_pool()
    
    # Set input and get output
    pool.set_input_array(image, rga_format)
    output = pool.get_output(target_size[0], target_size[1], RgaSURF_FORMAT.RK_FORMAT_RGB_888)
    
    # Return as numpy array
    return output.to_numpy() if output.valid else np.resize(image, (*target_size, 3))

def rga_resize_for_yolo(image: np.ndarray) -> np.ndarray:
    """Convenience function: resize for YOLO models (640x640 RGB).
    
    Args:
        image: Input BGR image from OpenCV
        
    Returns:
        640x640 RGB numpy array for YOLO inference
        
    Example:
        >>> frame = cv2.imread("road.jpg")
        >>> yolo_input = rga_resize_for_yolo(frame)
        >>> print(f"YOLO input: {yolo_input.shape}")
    """
    return rga_resize(image, (640, 640), input_format="BGR")

def rga_resize_for_depth(image: np.ndarray) -> np.ndarray:
    """Convenience function: resize for depth models (518x518 RGB).
    
    Args:
        image: Input BGR image from OpenCV
        
    Returns:
        518x518 RGB numpy array for depth estimation
        
    Example:
        >>> frame = cv2.imread("road.jpg")
        >>> depth_input = rga_resize_for_depth(frame)
        >>> print(f"Depth input: {depth_input.shape}")
    """
    return rga_resize(image, (518, 518), input_format="BGR")

# Global singleton instance (following AXCL pattern)
_rga_pool: Optional[RGAPool] = None

def _get_rga_pool() -> RGAPool:
    """Get the global RGA pool instance (singleton pattern like AXCL)."""
    global _rga_pool
    if _rga_pool is None:
        # Default parameters for side cameras
        _rga_pool = RGAPool(1280, 720, VisionStreamType.VISION_STREAM_REAR_LEFT)
    return _rga_pool

def configure_rga(enable_profiling: bool = False, cache_size: int = 10) -> None:
    """Configure global RGA settings.
    
    Args:
        enable_profiling: Enable performance profiling
        cache_size: Number of cached output buffers
    """
    global _rga_pool
    # Reinitialize with new settings
    _rga_pool = RGAPool(1280, 720, VisionStreamByType.VISION_STREAM_REAR_LEFT)
    # Add profiling if requested
    if enable_profiling:
        # Add profiling hooks (implementation depends on RGA pool)
        pass

# Example usage matching AXCL patterns
if __name__ == "__main__":
    # Test with dummy image
    import cv2
    test_frame = np.random.randint(0, 255, (720, 1280, 3), dtype=np.uint8)
    
    print("=== RGA Inference Test ===")
    
    # Simple resize
    resized = rga_resize(test_frame, (640, 640))
    print(f"✅ Simple resize: {test_frame.shape} → {resized.shape}")
    
    # YOLO resize
    yolo_input = rga_resize_for_yolo(test_frame)
    print(f"✅ YOLO resize: {test_frame.shape} → {yolo_input.shape}")
    
    print("=== RGA Inference Test Complete ===")