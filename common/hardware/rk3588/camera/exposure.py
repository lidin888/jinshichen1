"""Exposure control for RK3588 camera HAL.

Provides automatic exposure control for optimal image quality across
different lighting conditions and camera types.
"""

import time
import math
from typing import Optional, Tuple, Dict, Any
from dataclasses import dataclass
from enum import Enum

import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', '..'))

import numpy as np


class ExposureMode(Enum):
    """Exposure control modes."""
    AUTO = "auto"
    MANUAL = "manual"
    SHUTTER_PRIORITY = "shutter_priority"
    APERTURE_PRIORITY = "aperture_priority"


class MeteringMode(Enum):
    """Light metering modes."""
    AVERAGE = "average"
    CENTER_WEIGHTED = "center_weighted"
    SPOT = "spot"
    MATRIX = "matrix"


@dataclass
class ExposureParams:
    """Exposure parameters."""
    exposure_time: float = 10.0  # milliseconds
    analog_gain: float = 1.0
    digital_gain: float = 1.0
    iso: int = 100
    brightness: float = 0.0  # -1.0 to 1.0
    contrast: float = 1.0
    saturation: float = 1.0


@dataclass
class ExposureLimits:
    """Exposure parameter limits."""
    min_exposure_time: float = 0.1   # milliseconds
    max_exposure_time: float = 100.0 # milliseconds
    min_analog_gain: float = 1.0
    max_analog_gain: float = 16.0
    min_digital_gain: float = 1.0
    max_digital_gain: float = 8.0
    min_iso: int = 50
    max_iso: int = 6400


class ExposureController:
    """Automatic exposure controller for camera systems."""
    
    def __init__(self, device_path: str):
        self.device_path = device_path
        self.mode = ExposureMode.AUTO
        self.metering = MeteringMode.CENTER_WEIGHTED
        self.params = ExposureParams()
        self.limits = ExposureLimits()
        self.target_brightness = 0.18  # 18% gray card standard
        self.convergence_speed = 0.3   # 0.0 to 1.0 (faster = less stable)
        self.hysteresis = 0.05         # Prevent oscillation
        self.frame_count = 0
        self.last_adjustment_time = 0
        self.min_adjustment_interval = 0.033  # 30 Hz max adjustment rate
        
        # Statistics tracking
        self.brightness_history = []
        self.exposure_history = []
        self.gain_history = []
        self.history_size = 30  # Keep 30 frames of history
        
    def analyze_frame_brightness(self, frame: np.ndarray) -> Dict[str, float]:
        """Analyze frame brightness and contrast."""
        # Convert to grayscale if needed
        if len(frame.shape) == 3:
            if frame.shape[2] == 3:  # RGB
                gray = np.dot(frame[...,:3], [0.299, 0.587, 0.114])
            elif frame.shape[2] == 2:  # NV12 UV plane
                gray = frame[:,:,0]  # Use Y channel
            else:
                gray = frame.mean(axis=2)
        else:
            gray = frame
            
        # Calculate brightness statistics
        mean_brightness = np.mean(gray) / 255.0
        std_brightness = np.std(gray) / 255.0
        
        # Calculate histogram for more detailed analysis
        histogram, _ = np.histogram(gray, bins=256, range=(0, 255))
        histogram_norm = histogram / histogram.sum()
        
        # Find dominant brightness levels
        peak_brightness = np.argmax(histogram_norm) / 255.0
        
        # Calculate percentiles
        percentiles = np.percentile(gray, [10, 25, 50, 75, 90]) / 255.0
        
        # Detect over/under exposure
        over_exposed = np.sum(gray > 250) / gray.size
        under_exposed = np.sum(gray < 5) / gray.size
        
        # Calculate center-weighted brightness (for center-weighted metering)
        center_brightness = self._calculate_center_weighted_brightness(gray)
        
        return {
            'mean_brightness': mean_brightness,
            'std_brightness': std_brightness,
            'peak_brightness': peak_brightness,
            'center_brightness': center_brightness,
            'over_exposed': over_exposed,
            'under_exposed': under_exposed,
            'percentile_10': percentiles[0],
            'percentile_25': percentiles[1],
            'percentile_50': percentiles[2],
            'percentile_75': percentiles[3],
            'percentile_90': percentiles[4],
        }
        
    def _calculate_center_weighted_brightness(self, gray: np.ndarray) -> float:
        """Calculate center-weighted average brightness."""
        h, w = gray.shape
        
        # Create center weight mask
        center_y, center_x = h // 2, w // 2
        y, x = np.ogrid[:h, :w]
        
        # Gaussian weight centered in middle
        sigma_y, sigma_x = h // 4, w // 4
        weight = np.exp(-0.5 * (((y - center_y) / sigma_y) ** 2 + ((x - center_x) / sigma_x) ** 2))
        
        # Normalize weights
        weight = weight / weight.sum()
        
        # Calculate weighted average
        weighted_brightness = np.sum(gray * weight) / 255.0
        return weighted_brightness
        
    def calculate_exposure_adjustment(self, brightness_stats: Dict[str, float]) -> Tuple[float, float]:
        """Calculate exposure and gain adjustments needed."""
        current_brightness = brightness_stats['center_brightness']  # Use center-weighted
        
        # Calculate brightness error
        brightness_error = self.target_brightness - current_brightness
        
        # Apply hysteresis to prevent oscillation
        if abs(brightness_error) < self.hysteresis:
            return 0.0, 0.0  # No adjustment needed
            
        # Calculate adjustment magnitude
        adjustment_factor = brightness_error * self.convergence_speed
        
        # Split adjustment between exposure time and gain
        # Prefer exposure time adjustment for better SNR
        if abs(adjustment_factor) < 0.5:
            # Small adjustment: mostly exposure time
            exposure_adjustment = adjustment_factor * 0.8
            gain_adjustment = adjustment_factor * 0.2
        else:
            # Large adjustment: balanced approach
            exposure_adjustment = adjustment_factor * 0.6
            gain_adjustment = adjustment_factor * 0.4
            
        return exposure_adjustment, gain_adjustment
        
    def apply_exposure_adjustment(self, exposure_adjustment: float, gain_adjustment: float) -> bool:
        """Apply exposure and gain adjustments."""
        current_time = time.time()
        
        # Rate limiting
        if current_time - self.last_adjustment_time < self.min_adjustment_interval:
            return False
            
        # Calculate new exposure parameters
        new_exposure_time = self.params.exposure_time * (1.0 + exposure_adjustment)
        new_analog_gain = self.params.analog_gain * (1.0 + gain_adjustment)
        
        # Apply limits
        new_exposure_time = max(self.limits.min_exposure_time, 
                               min(self.limits.max_exposure_time, new_exposure_time))
        new_analog_gain = max(self.limits.min_analog_gain,
                             min(self.limits.max_analog_gain, new_analog_gain))
        
        # Update parameters
        self.params.exposure_time = new_exposure_time
        self.params.analog_gain = new_analog_gain
        
        # Calculate derived parameters
        self.params.iso = int(100 * new_analog_gain)  # Simplified ISO calculation
        self.params.iso = max(self.limits.min_iso, min(self.limits.max_iso, self.params.iso))
        
        self.last_adjustment_time = current_time
        self.frame_count += 1
        
        # Update history
        self.brightness_history.append(current_time)
        self.exposure_history.append(new_exposure_time)
        self.gain_history.append(new_analog_gain)
        
        # Keep history size limited
        if len(self.brightness_history) > self.history_size:
            self.brightness_history.pop(0)
            self.exposure_history.pop(0)
            self.gain_history.pop(0)
            
        return True
        
    def process_frame(self, frame: np.ndarray) -> Tuple[bool, Dict[str, Any]]:
        """Process frame and adjust exposure if needed."""
        # Analyze frame brightness
        brightness_stats = self.analyze_frame_brightness(frame)
        
        # Calculate needed adjustments
        exposure_adj, gain_adj = self.calculate_exposure_adjustment(brightness_stats)
        
        # Apply adjustments
        adjusted = False
        if exposure_adj != 0.0 or gain_adj != 0.0:
            adjusted = self.apply_exposure_adjustment(exposure_adj, gain_adj)
            
        # Prepare result
        result = {
            'adjusted': adjusted,
            'brightness_stats': brightness_stats,
            'exposure_params': {
                'exposure_time': self.params.exposure_time,
                'analog_gain': self.params.analog_gain,
                'iso': self.params.iso,
            },
            'frame_count': self.frame_count,
        }
        
        return adjusted, result
        
    def set_manual_exposure(self, exposure_time: float, analog_gain: float):
        """Set manual exposure parameters."""
        self.mode = ExposureMode.MANUAL
        self.params.exposure_time = max(self.limits.min_exposure_time,
                                       min(self.limits.max_exposure_time, exposure_time))
        self.params.analog_gain = max(self.limits.min_analog_gain,
                                     min(self.limits.max_analog_gain, analog_gain))
        self.params.iso = int(100 * self.params.analog_gain)
        self.params.iso = max(self.limits.min_iso, min(self.limits.max_iso, self.params.iso))
        
    def get_current_params(self) -> ExposureParams:
        """Get current exposure parameters."""
        return self.params
        
    def get_exposure_info(self) -> Dict[str, Any]:
        """Get comprehensive exposure information."""
        return {
            'device_path': self.device_path,
            'mode': self.mode.value,
            'metering': self.metering.value,
            'target_brightness': self.target_brightness,
            'current_params': {
                'exposure_time': self.params.exposure_time,
                'analog_gain': self.params.analog_gain,
                'digital_gain': self.params.digital_gain,
                'iso': self.params.iso,
            },
            'limits': {
                'min_exposure_time': self.limits.min_exposure_time,
                'max_exposure_time': self.limits.max_exposure_time,
                'min_analog_gain': self.limits.min_analog_gain,
                'max_analog_gain': self.limits.max_analog_gain,
                'min_iso': self.limits.min_iso,
                'max_iso': self.limits.max_iso,
            },
            'statistics': {
                'frame_count': self.frame_count,
                'last_adjustment_time': self.last_adjustment_time,
                'history_size': len(self.brightness_history),
            },
        }


class AutoExposure:
    """High-level auto exposure controller with scene detection."""
    
    def __init__(self, device_path: str):
        self.controller = ExposureController(device_path)
        self.scene_detector = SceneDetector()
        self.adaptation_speed = 0.5
        
    def process_frame(self, frame: np.ndarray) -> Tuple[bool, Dict[str, Any]]:
        """Process frame with scene-aware exposure control."""
        # Detect scene type
        scene_info = self.scene_detector.analyze_scene(frame)
        
        # Adjust exposure parameters based on scene
        if scene_info['scene_type'] == 'low_light':
            self.controller.target_brightness = 0.25  # Brighter for low light
            self.controller.convergence_speed = 0.2   # Slower for stability
        elif scene_info['scene_type'] == 'high_contrast':
            self.controller.target_brightness = 0.15  # Darker to preserve highlights
            self.controller.convergence_speed = 0.4   # Faster for quick adaptation
        elif scene_info['scene_type'] == 'backlit':
            self.controller.metering = MeteringMode.SPOT  # Spot metering for backlit
            self.controller.target_brightness = 0.20
        else:
            self.controller.target_brightness = 0.18  # Standard 18% gray
            self.controller.convergence_speed = 0.3
            self.controller.metering = MeteringMode.CENTER_WEIGHTED
            
        # Process frame with adjusted parameters
        adjusted, result = self.controller.process_frame(frame)
        
        # Add scene information to result
        result['scene_info'] = scene_info
        
        return adjusted, result
        
    def get_exposure_info(self) -> Dict[str, Any]:
        """Get exposure information including scene detection."""
        info = self.controller.get_exposure_info()
        info['scene_detection'] = {
            'adaptation_speed': self.adaptation_speed,
            'scene_history': self.scene_detector.scene_history,
        }
        return info


class SceneDetector:
    """Simple scene detection for exposure optimization."""
    
    def __init__(self):
        self.scene_history = []
        self.history_size = 10
        
    def analyze_scene(self, frame: np.ndarray) -> Dict[str, Any]:
        """Analyze frame to detect scene type."""
        # Convert to grayscale
        if len(frame.shape) == 3:
            gray = np.mean(frame, axis=2)
        else:
            gray = frame
            
        # Calculate basic statistics
        mean_brightness = np.mean(gray)
        std_brightness = np.std(gray)
        
        # Detect scene type based on statistics
        scene_type = "normal"
        confidence = 0.8
        
        if mean_brightness < 30:  # Very dark
            scene_type = "low_light"
            confidence = 0.9
        elif mean_brightness > 200:  # Very bright
            scene_type = "high_light"
            confidence = 0.9
        elif std_brightness > 80:  # High contrast
            # Check for backlit scene
            center_brightness = self._get_center_brightness(gray)
            if center_brightness < mean_brightness * 0.7:
                scene_type = "backlit"
                confidence = 0.8
            else:
                scene_type = "high_contrast"
                confidence = 0.8
                
        # Update history
        self.scene_history.append({
            'scene_type': scene_type,
            'confidence': confidence,
            'mean_brightness': mean_brightness,
            'std_brightness': std_brightness,
            'timestamp': time.time(),
        })
        
        # Keep history size limited
        if len(self.scene_history) > self.history_size:
            self.scene_history.pop(0)
            
        return {
            'scene_type': scene_type,
            'confidence': confidence,
            'mean_brightness': mean_brightness,
            'std_brightness': std_brightness,
            'center_brightness': self._get_center_brightness(gray),
        }
        
    def _get_center_brightness(self, gray: np.ndarray) -> float:
        """Get brightness of center region."""
        h, w = gray.shape
        center_h, center_w = h // 4, w // 4  # Center quarter
        center_y, center_x = h // 2, w // 2
        
        center_region = gray[
            center_y - center_h//2:center_y + center_h//2,
            center_x - center_w//2:center_x + center_w//2
        ]
        
        return np.mean(center_region)