#!/usr/bin/env python3
"""
====================================================================
ENHANCEDOPENPILOT RED (ROAD EDGE DETECTION) - LATERAL SAFETY ENHANCEMENT
====================================================================

OVERVIEW:
RED provides road edge detection for lateral lane change safety by analyzing
model output road edge probabilities and lane line probabilities to detect
when the vehicle is approaching a road edge (cliff, shoulder drop-off, etc).

CORE FUNCTIONALITY:
- Road edge probability analysis from vision model
- Lane line nearside probability detection
- Comparative analysis (left vs right edges)
- Smooth Kalman filtering for stable edge detection
- Safe lane change prevention near road edges

INTEGRATION:
- Model Integration: Uses road_edge_stds and lane_line_probs from modelV2
- Desire Helper: Provides left_edge_detected and right_edge_detected flags
- Parameter System: All parameters use eop_ prefix (EopREDEnabled)

SAFETY FEATURES:
- Conservative edge probability thresholds
- Comparative nearside analysis prevents false positives
- Kalman filtering reduces noise-induced false detections
- Cooldown period prevents rapid oscillation

Copyright (c) 2019, rav4kumar, Rick Lan, dragonpilot community contributors
Enhanced for EnhancedOpenpilot with Kalman filtering
Licensed under MIT License
"""

import numpy as np
from openpilot.common.params import Params

# Detection thresholds
NEARSIDE_PROB = 0.2  # Lane line nearside probability threshold
EDGE_PROB = 0.35  # Road edge probability threshold

# Kalman filter parameters
EDGE_MEASUREMENT_NOISE = 0.15  # Measurement noise for edge detection
EDGE_PROCESS_NOISE = 0.05  # Process noise for edge detection
EDGE_SMOOTHING_FACTOR = 0.85  # Smoothing factor (higher = more stable)


class EdgeKalmanFilter:
    """
    Lightweight Kalman filter for edge detection stability.
    Reduces false positives from noisy edge probability measurements.
    """

    def __init__(self, measurement_noise=0.15, process_noise=0.05, smoothing_factor=0.85):
        self.x = 0.0  # State estimate (0.0 = no edge, 1.0 = edge detected)
        self.P = 1.0  # Estimation uncertainty
        self.R = measurement_noise  # Measurement noise
        self.Q = process_noise  # Process noise
        self.smoothing_factor = smoothing_factor
        self.initialized = False

    def update(self, measurement):
        """Update filter with new measurement (0.0 or 1.0)"""
        if not self.initialized:
            self.x = measurement
            self.initialized = True
            return self.x

        # Prediction
        self.P = self.P + self.Q

        # Update
        K = self.P / (self.P + self.R)
        effective_K = K * (1.0 - self.smoothing_factor) + self.smoothing_factor * 0.1

        self.x = self.x + effective_K * (measurement - self.x)
        self.P = (1.0 - effective_K) * self.P

        return self.x

    def get_value(self):
        """Get current filtered value"""
        return self.x if self.initialized else 0.0

    def reset(self):
        """Reset filter state"""
        self.x = 0.0
        self.P = 1.0
        self.initialized = False


class EopRedController:
    """
    Road Edge Detector - Lateral safety enhancement for lane changes

    Detects road edges (cliffs, shoulder drop-offs, etc.) to prevent unsafe
    lane changes. Uses Kalman filtering for stable detection and reduces
    false positives through comparative nearside analysis.
    """

    def __init__(self, enabled=False):
        """Initialize RED with optional enable state"""
        self.params = Params()
        self.enabled = self.params.get_bool("eop_lat_road_edge_detection") if not enabled else enabled

        # Detection state
        self.left_edge_detected = False
        self.right_edge_detected = False

        # Kalman filters for stable edge detection
        self._left_edge_filter = EdgeKalmanFilter(
            measurement_noise=EDGE_MEASUREMENT_NOISE,
            process_noise=EDGE_PROCESS_NOISE,
            smoothing_factor=EDGE_SMOOTHING_FACTOR
        )

        self._right_edge_filter = EdgeKalmanFilter(
            measurement_noise=EDGE_MEASUREMENT_NOISE,
            process_noise=EDGE_PROCESS_NOISE,
            smoothing_factor=EDGE_SMOOTHING_FACTOR
        )

        # Cooldown to prevent rapid oscillation
        self._left_edge_cooldown = 0
        self._right_edge_cooldown = 0
        self._cooldown_frames = 20  # ~2 seconds at 10Hz

        # Detection threshold for Kalman filtered output
        self._kalman_threshold = 0.5  # Filtered value > 0.5 = edge detected

    def update(self, road_edge_stds, lane_line_probs):
        """
        Update edge detection state with model outputs

        Args:
            road_edge_stds: Road edge standard deviations [left, right] from modelV2
            lane_line_probs: Lane line probabilities [LL, L, R, RR] from modelV2
        """
        if not self.enabled:
            self.left_edge_detected = False
            self.right_edge_detected = False
            return

        # Convert road edge std to probability (lower std = higher confidence)
        left_road_edge_prob = np.clip(1.0 - road_edge_stds[0], 0.0, 1.0)
        right_road_edge_prob = np.clip(1.0 - road_edge_stds[1], 0.0, 1.0)

        # Get nearside lane line probabilities
        left_lane_nearside_prob = lane_line_probs[0]  # LL (left-left)
        right_lane_nearside_prob = lane_line_probs[3]  # RR (right-right)

        # Left edge detection logic (raw)
        left_edge_raw = bool(
            left_road_edge_prob > EDGE_PROB and
            left_lane_nearside_prob < NEARSIDE_PROB and
            right_lane_nearside_prob >= left_lane_nearside_prob  # Comparative check
        )

        # Right edge detection logic (raw)
        right_edge_raw = bool(
            right_road_edge_prob > EDGE_PROB and
            right_lane_nearside_prob < NEARSIDE_PROB and
            left_lane_nearside_prob >= right_lane_nearside_prob  # Comparative check
        )

        # Apply Kalman filtering to raw detections
        left_filtered = self._left_edge_filter.update(float(left_edge_raw))
        right_filtered = self._right_edge_filter.update(float(right_edge_raw))

        # Update cooldowns
        if self._left_edge_cooldown > 0:
            self._left_edge_cooldown -= 1
        if self._right_edge_cooldown > 0:
            self._right_edge_cooldown -= 1

        # Apply cooldown logic to prevent rapid oscillation
        if left_filtered > self._kalman_threshold:
            self.left_edge_detected = True
            self._left_edge_cooldown = self._cooldown_frames
        elif self._left_edge_cooldown == 0:
            self.left_edge_detected = False

        if right_filtered > self._kalman_threshold:
            self.right_edge_detected = True
            self._right_edge_cooldown = self._cooldown_frames
        elif self._right_edge_cooldown == 0:
            self.right_edge_detected = False

    def set_enabled(self, enabled: bool):
        """Enable or disable RED"""
        self.enabled = enabled
        self.params.put_bool("eop_lat_road_edge_detection", enabled)

        # Reset filters when disabled
        if not enabled:
            self._left_edge_filter.reset()
            self._right_edge_filter.reset()
            self.left_edge_detected = False
            self.right_edge_detected = False
            self._left_edge_cooldown = 0
            self._right_edge_cooldown = 0

    def is_enabled(self) -> bool:
        """Check if RED is enabled"""
        return self.enabled

    def get_left_edge_detected(self) -> bool:
        """Get left edge detection state"""
        return self.left_edge_detected

    def get_right_edge_detected(self) -> bool:
        """Get right edge detection state"""
        return self.right_edge_detected
