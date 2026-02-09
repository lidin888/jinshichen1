#!/usr/bin/env python3
"""
EnhancedOpenPilot Monitoring Base Classes

Base classes for driver monitoring following FrogPilot/DragonPilot proven patterns.
Simplified for integration into driverd daemon.
"""

from enum import Enum
from dataclasses import dataclass
from typing import Optional, Dict, Any, Tuple
import time

from openpilot.common.params import Params
from openpilot.common.swaglog import cloudlog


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
    """Unified driver monitoring result - DragonPilot pattern"""
    timestamp: float
    driver_state: DriverState
    attention_score: float  # 0.0 to 1.0
    monitoring_type: MonitoringType
    confidence: float  # 0.0 to 1.0
    
    # Head pose data (when camera available)
    head_pose: Optional[Tuple[float, float, float]] = None  # yaw, pitch, roll
    face_detected: bool = False
    glasses_detected: bool = False
    
    # Steering data (when camera unavailable)
    steering_activity: Optional[float] = None
    last_steering_time: Optional[float] = None
    hands_on_wheel: Optional[bool] = None
    
    # Performance metrics
    processing_time_ms: Optional[float] = None
    npu_temperature: Optional[float] = None


# Utility functions for monitoring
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