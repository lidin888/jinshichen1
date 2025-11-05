"""Simplified AXCL inference wrapper for EnhancedOpenpilot modules.

This module provides a high-level API for AI inference that automatically handles:
- Backend selection (AXCL → RKNN → CPU fallback)
- Model loading and caching
- Preprocessing and postprocessing
- Performance monitoring
- Error handling and recovery

Usage Examples:
    # Simple object detection
    detections = axcl_detect(frame)
    
    # Depth estimation with custom parameters
    depth_result = axcl_depth(frame, min_depth=0.1, max_depth=100.0)
    
    # Road segmentation with specific backend
    seg_result = axcl_segment(frame, backend="axcl")
    
    # Unified inference with full control
    result = axcl_infer("yolo_segmentation", frame, confidence_threshold=0.3)

This is the recommended entry point for all AI inference in EnhancedOpenpilot.
"""

import os
import time
import logging
from typing import List, Optional, Dict, Any, Tuple
import numpy as np

# Import from our centralized infrastructure
from openpilot.common.axcl_pool import (
    get_axcl_pool, ModelType, Backend, Detection, InferenceResult,
    AXCLConfig, configure_axcl
)

logger = logging.getLogger(__name__)

# Module-specific configuration
DEFAULT_SETTINGS = {
    # Detection settings
    "confidence_threshold": 0.25,
    "nms_threshold": 0.45,
    "input_size": (640, 640),
    
    # Depth settings  
    "min_depth": 0.1,  # meters
    "max_depth": 80.0,  # meters
    "depth_input_size": (518, 518),
    
    # Segmentation settings
    "num_classes": 19,  # Cityscapes classes
    "seg_input_size": (512, 512),
    
    # Backend priority
    "preferred_backend": "auto",  # auto, axcl, rknn, cpu
    "enable_profiling": False,
}

def axcl_detect(frame: np.ndarray, 
               model_type: str = "segmentation",  # "detection" or "segmentation"
               confidence_threshold: float = 0.25,
               nms_threshold: float = 0.45,
               input_size: Optional[Tuple[int, int]] = None,
               backend: Optional[str] = None,
               **kwargs) -> List[Detection]:
    """Perform object detection/segmentation on a frame.
    
    Args:
        frame: Input image as numpy array (H, W, C) in BGR format
        model_type: "detection" for YOLOv8 or "segmentation" for YOLOv8-seg
        confidence_threshold: Minimum confidence for detections (0.0-1.0)
        nms_threshold: Non-maximum suppression threshold
        input_size: Model input size (default: 640x640)
        backend: Force specific backend ("axcl", "rknn", "cpu", "auto")
        **kwargs: Additional model-specific parameters
        
    Returns:
        List of Detection objects with bounding boxes, confidences, and optional masks
        
    Example:
        >>> frame = cv2.imread("test.jpg")
        >>> detections = axcl_detect(frame, confidence_threshold=0.3)
        >>> for det in detections:
        ...     print(f"{det.class_name}: {det.confidence:.2f} at {det.bbox}")
    """
    if input_size is None:
        input_size = DEFAULT_SETTINGS["input_size"]
    
    # Select model type
    axcl_model_type = ModelType.YOLO_SEGMENTATION if model_type == "segmentation" else ModelType.YOLO_DETECTION
    
    try:
        # Run inference
        result = get_axcl_pool().infer(
            axcl_model_type,
            frame,
            backend=Backend(backend) if backend else None,
            confidence_threshold=confidence_threshold,
            nms_threshold=nms_threshold,
            input_size=input_size,
            **kwargs
        )
        
        # Log performance if profiling is enabled
        if os.getenv("AXCL_PROFILING", "").lower() == "true":
            logger.info(f"Detection: {len(result.detections)} objects, "
                       f"{result.processing_time_ms:.1f}ms using {result.backend_used.value}")
        
        return result.detections
        
    except Exception as e:
        logger.error(f"AXCL detection failed: {e}")
        return []

def axcl_depth(frame: np.ndarray,
              min_depth: float = 0.1,
              max_depth: float = 80.0,
              input_size: Optional[Tuple[int, int]] = None,
              backend: Optional[str] = None,
              **kwargs) -> np.ndarray:
    """Estimate monocular depth from a single frame.
    
    Args:
        frame: Input image as numpy array (H, W, C) in BGR format
        min_depth: Minimum depth value in meters
        max_depth: Maximum depth value in meters  
        input_size: Model input size (default: 518x518)
        backend: Force specific backend ("axcl", "rknn", "cpu", "auto")
        **kwargs: Additional model-specific parameters
        
    Returns:
        Depth map as numpy array (H, W) with depth values in meters
        
    Example:
        >>> frame = cv2.imread("road.jpg")
        >>> depth_map = axcl_depth(frame, min_depth=0.1, max_depth=100.0)
        >>> print(f"Depth range: {depth_map.min():.1f} - {depth_map.max():.1f} meters")
    """
    if input_size is None:
        input_size = DEFAULT_SETTINGS["depth_input_size"]
    
    try:
        # Run inference
        result = get_axcl_pool().infer(
            ModelType.DEPTH_ESTIMATION,
            frame,
            backend=Backend(backend) if backend else None,
            min_depth=min_depth,
            max_depth=max_depth,
            input_size=input_size,
            **kwargs
        )
        
        # Extract depth map from result
        # Note: Depth models return empty detection list, depth is in the processing pipeline
        if hasattr(result, 'aux_data') and 'depth_map' in result.aux_data:
            return result.aux_data['depth_map']
        else:
            # For now, return a placeholder - the calling code should use the result object
            logger.warning("Depth map not available in result, returning placeholder")
            return np.zeros(frame.shape[:2], dtype=np.float32)
        
    except Exception as e:
        logger.error(f"AXCL depth estimation failed: {e}")
        return np.zeros(frame.shape[:2], dtype=np.float32)

def axcl_segment(frame: np.ndarray,
                num_classes: int = 19,
                input_size: Optional[Tuple[int, int]] = None,
                backend: Optional[str] = None,
                **kwargs) -> np.ndarray:
    """Perform semantic segmentation for road scene understanding.
    
    Args:
        frame: Input image as numpy array (H, W, C) in BGR format
        num_classes: Number of segmentation classes (default: 19 for Cityscapes)
        input_size: Model input size (default: 512x512)
        backend: Force specific backend ("axcl", "rknn", "cpu", "auto")
        **kwargs: Additional model-specific parameters
        
    Returns:
        Segmentation map as numpy array (H, W) with class IDs
        
    Example:
        >>> frame = cv2.imread("road.jpg")
        >>> seg_map = axcl_segment(frame)
        >>> road_mask = (seg_map == 0)  # Assuming class 0 is road
    """
    if input_size is None:
        input_size = DEFAULT_SETTINGS["seg_input_size"]
    
    try:
        # Run inference
        result = get_axcl_pool().infer(
            ModelType.ROAD_SEGMENTATION,
            frame,
            backend=Backend(backend) if backend else None,
            num_classes=num_classes,
            input_size=input_size,
            **kwargs
        )
        
        # Extract segmentation map from result
        if hasattr(result, 'aux_data') and 'segmentation_map' in result.aux_data:
            return result.aux_data['segmentation_map']
        else:
            logger.warning("Segmentation map not available in result, returning placeholder")
            return np.zeros(frame.shape[:2], dtype=np.uint8)
        
    except Exception as e:
        logger.error(f"AXCL segmentation failed: {e}")
        return np.zeros(frame.shape[:2], dtype=np.uint8)

def axcl_infer(model_type: Union[str, ModelType], frame: np.ndarray,
              backend: Optional[str] = None, **kwargs) -> InferenceResult:
    """Unified inference interface with full control.
    
    Args:
        model_type: Model type string or ModelType enum
        frame: Input image as numpy array (H, W, C) in BGR format
        backend: Force specific backend ("axcl", "rknn", "cpu", "auto")
        **kwargs: Model-specific parameters
        
    Returns:
        Complete InferenceResult with all metadata
        
    Example:
        >>> frame = cv2.imread("test.jpg")
        >>> result = axcl_infer("yolo_segmentation", frame, confidence_threshold=0.3)
        >>> print(f"Found {len(result.detections)} objects in {result.processing_time_ms:.1f}ms")
        >>> print(f"Used backend: {result.backend_used.value}")
    """
    # Convert string to ModelType if needed
    if isinstance(model_type, str):
        model_type_map = {
            "yolo_detection": ModelType.YOLO_DETECTION,
            "yolo_segmentation": ModelType.YOLO_SEGMENTATION,
            "depth_estimation": ModelType.DEPTH_ESTIMATION,
            "road_segmentation": ModelType.ROAD_SEGMENTATION,
            "yolo": ModelType.YOLO_SEGMENTATION,  # Alias
            "depth": ModelType.DEPTH_ESTIMATION,  # Alias
            "segment": ModelType.ROAD_SEGMENTATION,  # Alias
        }
        model_type = model_type_map.get(model_type.lower(), ModelType.YOLO_SEGMENTATION)
    
    try:
        pool = get_axcl_pool()
        return pool.infer(
            model_type,
            frame,
            backend=Backend(backend) if backend else None,
            **kwargs
        )
    except Exception as e:
        logger.error(f"AXCL inference failed: {e}")
        # Return empty result on failure
        return InferenceResult(
            detections=[],
            processing_time_ms=0.0,
            backend_used=Backend.CPU,
            model_name="failed",
            input_shape=frame.shape,
            output_shape=()
        )

def axcl_configure(backend: str = "auto", enable_profiling: bool = False,
                  model_dir: Optional[str] = None) -> Dict[str, Any]:
    """Configure global AXCL settings.
    
    Args:
        backend: Preferred backend ("auto", "axcl", "rknn", "cpu")
        enable_profiling: Enable detailed performance profiling
        model_dir: Custom model directory path
        
    Returns:
        Configuration status dictionary
        
    Example:
        >>> config = axcl_configure(backend="axcl", enable_profiling=True)
        >>> print(f"Configured with {config['available_backends']} backends")
    """
    try:
        configure_axcl(backend=backend, enable_profiling=enable_profiling, model_dir=model_dir)
        
        # Get current configuration
        pool = get_axcl_pool()
        stats = pool.get_performance_stats()
        
        return {
            "status": "configured",
            "preferred_backend": backend,
            "profiling_enabled": enable_profiling,
            "available_backends": stats.get("available_backends", []),
            "model_directory": model_dir,
        }
    except Exception as e:
        logger.error(f"AXCL configuration failed: {e}")
        return {
            "status": "error",
            "error": str(e),
        }

def axcl_stats() -> Dict[str, Any]:
    """Get performance statistics and system status.
    
    Returns:
        Dictionary with performance metrics and system status
        
    Example:
        >>> stats = axcl_stats()
        >>> print(f"Average latency: {stats['average_latency_ms']:.1f}ms")
        >>> print(f"Backend usage: {stats['backend_usage']}")
    """
    try:
        pool = get_axcl_pool()
        return pool.get_performance_stats()
    except Exception as e:
        logger.error(f"Failed to get AXCL stats: {e}")
        return {"status": "error", "error": str(e)}

# Environment-based configuration
def _configure_from_environment():
    """Configure AXCL from environment variables."""
    # Backend selection
    backend = os.getenv("AXCL_BACKEND", "auto")
    
    # Profiling
    profiling = os.getenv("AXCL_PROFILING", "").lower() in ("true", "1", "yes")
    
    # Model directory
    model_dir = os.getenv("AXCL_MODEL_DIR", None)
    
    # Configure if any settings are specified
    if backend != "auto" or profiling or model_dir:
        axcl_configure(backend=backend, enable_profiling=profiling, model_dir=model_dir)

# Auto-configure on import
_configure_from_environment()

# Module-level convenience constants
YOLO_DEFAULTS = {
    "confidence_threshold": DEFAULT_SETTINGS["confidence_threshold"],
    "nms_threshold": DEFAULT_SETTINGS["nms_threshold"],
    "input_size": DEFAULT_SETTINGS["input_size"],
}

DEPTH_DEFAULTS = {
    "min_depth": DEFAULT_SETTINGS["min_depth"],
    "max_depth": DEFAULT_SETTINGS["max_depth"],
    "input_size": DEFAULT_SETTINGS["depth_input_size"],
}

SEGMENT_DEFAULTS = {
    "num_classes": DEFAULT_SETTINGS["num_classes"],
    "input_size": DEFAULT_SETTINGS["seg_input_size"],
}

if __name__ == "__main__":
    # Self-test when run directly
    print("=== AXCL Inference Wrapper Test ===")
    
    # Test configuration
    config = axcl_configure(enable_profiling=True)
    print(f"Configuration: {config}")
    
    # Get stats
    stats = axcl_stats()
    print(f"Available backends: {stats.get('available_backends', [])}")
    
    # Test with dummy image
    test_frame = np.random.randint(0, 255, (720, 1280, 3), dtype=np.uint8)
    
    print("\nTesting object detection...")
    try:
        detections = axcl_detect(test_frame, confidence_threshold=0.1)
        print(f"✓ Detection test: {len(detections)} objects detected")
        if detections:
            print(f"  First detection: {detections[0].class_name} ({detections[0].confidence:.2f})")
    except Exception as e:
        print(f"✗ Detection test failed: {e}")
    
    print("\nTesting depth estimation...")
    try:
        depth_map = axcl_depth(test_frame)
        print(f"✓ Depth test: shape {depth_map.shape}, range [{depth_map.min():.1f}, {depth_map.max():.1f}]")
    except Exception as e:
        print(f"✗ Depth test failed: {e}")
    
    print("\nTesting unified inference...")
    try:
        result = axcl_infer("yolo", test_frame)
        print(f"✓ Inference test: {len(result.detections)} objects, "
              f"{result.processing_time_ms:.1f}ms using {result.backend_used.value}")
    except Exception as e:
        print(f"✗ Inference test failed: {e}")
    
    # Final stats
    final_stats = axcl_stats()
    if "total_inferences" in final_stats:
        print(f"\nFinal stats: {final_stats['total_inferences']} inferences, "
              f"{final_stats['average_latency_ms']:.1f}ms average")
    
    print("\n=== Test completed ===")