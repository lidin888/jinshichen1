#!/usr/bin/env python3
"""
====================================================================
ENHANCEDOPENPILOT DEC (DYNAMIC EXPERIMENTAL CONTROLLER) - MODE SWITCHING
====================================================================

OVERVIEW:
DEC provides intelligent mode switching between ACC and Blended/Experimental
modes based on driving conditions, using Kalman filtering for stable decisions
and emergency override capabilities for safety-critical scenarios.

CORE FUNCTIONALITY:
- Smooth Kalman filtering for stable mode decisions
- Lead vehicle detection (radar + stereo fusion)
- Trajectory endpoint analysis for slow-down prediction
- Slowness detection (driving below cruise speed)
- MPC Forward Collision Warning integration
- Emergency override for critical situations

MODE SELECTION:
- 'acc': Traditional adaptive cruise control (radar-based)
- 'blended': Vision + planner based control (experimental)

INTEGRATION:
- STARD Enhancement: Uses stereoObjects for enhanced lead detection
- Radar Fallback: Falls back to radar when stereo unavailable
- MPC Integration: Uses MPC crash count for FCW detection
- Parameter System: All parameters use eop_ prefix

SAFETY FEATURES:
- Emergency override bypasses hysteresis for critical stops
- Confidence tracking prevents mode oscillation
- Minimum mode duration prevents rapid switching
- Trajectory validation for robust decision making

Copyright (c) 2021-, rav4kumar, Haibin Wen, sunnypilot contributors
Adapted for EnhancedOpenpilot with STARD integration
Licensed under MIT License
"""

from cereal import messaging
from opendbc.car import structs
from numpy import interp
from openpilot.common.params import Params
from openpilot.common.realtime import DT_MDL
from typing import Literal

# Model trajectory size (from modeldata.h)
TRAJECTORY_SIZE = 33
SET_MODE_TIMEOUT = 15

# Define valid mode types
ModeType = Literal['acc', 'blended']


class DECConstants:
    """DEC tuning constants - optimized for STARD integration"""

    # Lead detection parameters
    LEAD_PROB = 0.45  # Threshold for filtered lead detection

    # Slow down detection parameters
    SLOW_DOWN_PROB = 0.3  # Threshold for slow-down scenarios

    # Trajectory distance curve (speed in kph -> expected distance in meters)
    SLOW_DOWN_BP = [0., 10., 20., 30., 40., 50., 55., 60.]
    SLOW_DOWN_DIST = [32., 46., 64., 86., 108., 130., 145., 165.]

    # Slowness detection parameters
    SLOWNESS_PROB = 0.55  # Threshold for slowness detection
    SLOWNESS_CRUISE_OFFSET = 1.025  # Speed ratio to cruise (2.5% margin)

    # STARD stereo lead detection
    STEREO_CONFIDENCE_THRESHOLD = 0.7  # Minimum confidence for stereo lead
    STEREO_MAX_DISTANCE = 100.0  # Maximum stereo lead distance (meters)


class SmoothKalmanFilter:
    """Enhanced Kalman filter with smoothing for stable decision making."""

    def __init__(self, initial_value=0, measurement_noise=0.1, process_noise=0.01,
                 alpha=1.0, smoothing_factor=0.85):
        self.x = initial_value
        self.P = 1.0
        self.R = measurement_noise
        self.Q = process_noise
        self.alpha = alpha
        self.smoothing_factor = smoothing_factor
        self.initialized = False
        self.history = []
        self.max_history = 10
        self.confidence = 0.0

    def add_data(self, measurement):
        if len(self.history) >= self.max_history:
            self.history.pop(0)
        self.history.append(measurement)

        if not self.initialized:
            self.x = measurement
            self.initialized = True
            self.confidence = 0.1
            return

        # Kalman prediction
        self.P = self.alpha * self.P + self.Q

        # Kalman update with smoothing
        K = self.P / (self.P + self.R)
        effective_K = K * (1.0 - self.smoothing_factor) + self.smoothing_factor * 0.1

        innovation = measurement - self.x
        self.x = self.x + effective_K * innovation
        self.P = (1 - effective_K) * self.P

        # Confidence tracking
        if abs(innovation) < 0.1:
            self.confidence = min(1.0, self.confidence + 0.05)
        else:
            self.confidence = max(0.1, self.confidence - 0.02)

    def get_value(self):
        return self.x if self.initialized else None

    def get_confidence(self):
        return self.confidence

    def reset_data(self):
        self.initialized = False
        self.history = []
        self.confidence = 0.0


class ModeTransitionManager:
    """Manages smooth transitions between driving modes with hysteresis."""

    def __init__(self):
        self.current_mode: ModeType = 'acc'
        self.mode_confidence = {'acc': 1.0, 'blended': 0.0}
        self.transition_timeout = 0
        self.min_mode_duration = 10
        self.mode_duration = 0
        self.emergency_override = False

    def request_mode(self, mode: ModeType, confidence: float = 1.0, emergency: bool = False):
        """Request mode change with optional emergency override"""

        # Emergency override for critical situations (stops, collisions)
        if emergency:
            self.emergency_override = True
            self.current_mode = mode
            self.transition_timeout = SET_MODE_TIMEOUT
            self.mode_duration = 0
            return

        # Gradual confidence adjustment
        self.mode_confidence[mode] = min(1.0, self.mode_confidence[mode] + 0.1 * confidence)
        for m in self.mode_confidence:
            if m != mode:
                self.mode_confidence[m] = max(0.0, self.mode_confidence[m] - 0.05)

        # Require minimum duration in current mode (unless emergency)
        if self.mode_duration < self.min_mode_duration and not self.emergency_override:
            return

        # Hysteresis: higher threshold for mode changes
        confidence_threshold = 0.6 if mode != self.current_mode else 0.3

        if self.mode_confidence[mode] > confidence_threshold:
            if mode != self.current_mode and self.transition_timeout == 0:
                self.transition_timeout = SET_MODE_TIMEOUT
                self.current_mode = mode
                self.mode_duration = 0

    def update(self):
        """Update mode manager state (call every frame)"""
        if self.transition_timeout > 0:
            self.transition_timeout -= 1
        self.mode_duration += 1

        # Reset emergency override after some time
        if self.emergency_override and self.mode_duration > 20:
            self.emergency_override = False

        # Gradual confidence decay
        for mode in self.mode_confidence:
            self.mode_confidence[mode] *= 0.98

    def get_mode(self) -> ModeType:
        return self.current_mode


class EopDecController:
    """
    Dynamic Experimental Controller - Intelligent mode switching with STARD integration

    Provides sophisticated mode selection between ACC and Blended/Experimental modes
    using Kalman filtering, trajectory analysis, and STARD stereo lead detection.
    Includes emergency override for safety-critical scenarios.
    """

    def __init__(self, CP: structs.CarParams, mpc):
        """Initialize DEC with car params and MPC"""
        self.params = Params()
        self._CP = CP
        self._mpc = mpc

        # DEC state
        self.enabled = self.params.get_bool("eop_dec_enabled")
        self.active = False
        self._frame = 0
        self._urgency = 0.0

        # Mode manager
        self._mode_manager = ModeTransitionManager()

        # Kalman filters for stable decision making
        self._lead_filter = SmoothKalmanFilter(
            measurement_noise=0.15,
            process_noise=0.05,
            alpha=1.02,
            smoothing_factor=0.8
        )

        self._slow_down_filter = SmoothKalmanFilter(
            measurement_noise=0.1,
            process_noise=0.1,
            alpha=1.05,
            smoothing_factor=0.7
        )

        self._slowness_filter = SmoothKalmanFilter(
            measurement_noise=0.1,
            process_noise=0.06,
            alpha=1.015,
            smoothing_factor=0.92
        )

        self._mpc_fcw_filter = SmoothKalmanFilter(
            measurement_noise=0.2,
            process_noise=0.1,
            alpha=1.1,
            smoothing_factor=0.5
        )

        # Detection states
        self._has_lead_filtered = False
        self._has_slow_down = False
        self._has_slowness = False
        self._has_mpc_fcw = False
        self._v_ego_kph = 0.0
        self._v_cruise_kph = 0.0
        self._has_standstill = False
        self._mpc_fcw_crash_cnt = 0
        self._standstill_count = 0

        # STARD stereo lead tracking
        self._stereo_lead_available = False
        self._stereo_lead_distance = 0.0

        # Debug info
        self._endpoint_x = float('inf')
        self._expected_distance = 0.0
        self._trajectory_valid = False

    def _read_params(self):
        """Update parameters from params (once per second)"""
        if self._frame % int(1. / DT_MDL) == 0:
            self.enabled = self.params.get_bool("eop_dec_enabled")

    def mode(self) -> ModeType:
        """Get current mode"""
        return self._mode_manager.get_mode()

    def is_enabled(self) -> bool:
        """Check if DEC is enabled"""
        return self.enabled

    def is_active(self) -> bool:
        """Check if DEC is active"""
        return self.active

    def get_urgency(self) -> float:
        """Get current urgency level (0.0-1.0)"""
        return self._urgency

    def set_mpc_fcw_crash_cnt(self):
        """Set MPC FCW crash count"""
        self._mpc_fcw_crash_cnt = self._mpc.crash_cnt

    def _update_stereo_lead(self, sm: messaging.SubMaster):
        """Update stereo lead detection from STARD"""
        stereo_objects = sm['stereoObjects']

        if not stereo_objects.valid or len(stereo_objects.objects) == 0:
            self._stereo_lead_available = False
            self._stereo_lead_distance = 0.0
            return

        # Find closest stereo-detected vehicle
        closest_lead = None
        min_distance = float('inf')

        for obj in stereo_objects.objects:
            # Filter by confidence and distance
            if (obj.confidence >= DECConstants.STEREO_CONFIDENCE_THRESHOLD and
                obj.dRel < DECConstants.STEREO_MAX_DISTANCE and
                obj.dRel < min_distance):
                closest_lead = obj
                min_distance = obj.dRel

        if closest_lead:
            self._stereo_lead_available = True
            self._stereo_lead_distance = closest_lead.dRel
        else:
            self._stereo_lead_available = False
            self._stereo_lead_distance = 0.0

    def _update_calculations(self, sm: messaging.SubMaster):
        """Update all detection filters and calculations"""
        car_state = sm['carState']
        radar_lead = sm['radarState'].leadOne
        md = sm['modelV2']

        self._v_ego_kph = car_state.vEgo * 3.6
        self._v_cruise_kph = car_state.vCruise
        self._has_standstill = car_state.standstill

        # Standstill detection with counter
        if self._has_standstill:
            self._standstill_count = min(20, self._standstill_count + 1)
        else:
            self._standstill_count = max(0, self._standstill_count - 1)

        # Update STARD stereo lead
        self._update_stereo_lead(sm)

        # Lead detection: prioritize stereo, fallback to radar
        if self._stereo_lead_available:
            # Use stereo lead (higher confidence)
            lead_status = 1.0
        else:
            # Fallback to radar lead
            lead_status = float(radar_lead.status)

        self._lead_filter.add_data(lead_status)
        lead_value = self._lead_filter.get_value() or 0.0
        self._has_lead_filtered = lead_value > DECConstants.LEAD_PROB

        # MPC FCW detection
        fcw_filtered_value = self._mpc_fcw_filter.get_value() or 0.0
        self._mpc_fcw_filter.add_data(float(self._mpc_fcw_crash_cnt > 0))
        self._has_mpc_fcw = fcw_filtered_value > 0.5

        # Slow down detection (trajectory analysis)
        self._calculate_slow_down(md)

        # Slowness detection (driving below cruise speed)
        if not (self._standstill_count > 5) and not self._has_slow_down:
            current_slowness = float(self._v_ego_kph <= (self._v_cruise_kph * DECConstants.SLOWNESS_CRUISE_OFFSET))
            self._slowness_filter.add_data(current_slowness)
            slowness_value = self._slowness_filter.get_value() or 0.0

            # Hysteresis for slowness
            threshold = DECConstants.SLOWNESS_PROB * (0.8 if self._has_slowness else 1.1)
            self._has_slowness = slowness_value > threshold

    def _calculate_slow_down(self, md):
        """Calculate urgency based on trajectory endpoint vs expected distance"""

        # Reset to safe defaults
        urgency = 0.0
        self._endpoint_x = float('inf')
        self._trajectory_valid = False

        # Require exact trajectory size
        position_valid = len(md.position.x) == TRAJECTORY_SIZE
        orientation_valid = len(md.orientation.x) == TRAJECTORY_SIZE

        if not (position_valid and orientation_valid):
            # Invalid trajectory - might indicate stop scenario
            if self._v_ego_kph > 20.0:
                urgency = 0.3

            self._slow_down_filter.add_data(urgency)
            urgency_filtered = self._slow_down_filter.get_value() or 0.0
            self._has_slow_down = urgency_filtered > DECConstants.SLOW_DOWN_PROB
            self._urgency = urgency_filtered
            return

        # Valid full trajectory
        self._trajectory_valid = True

        # Use exact endpoint (33rd point, index 32)
        endpoint_x = md.position.x[TRAJECTORY_SIZE - 1]
        self._endpoint_x = endpoint_x

        # Get expected distance based on current speed
        expected_distance = interp(self._v_ego_kph,
                                   DECConstants.SLOW_DOWN_BP,
                                   DECConstants.SLOW_DOWN_DIST)
        self._expected_distance = expected_distance

        # Calculate urgency based on trajectory shortage
        if endpoint_x < expected_distance:
            shortage = expected_distance - endpoint_x
            shortage_ratio = shortage / expected_distance

            # Base urgency on shortage ratio
            urgency = min(1.0, shortage_ratio * 2.0)

            # Increase urgency for very short trajectories (imminent stops)
            critical_distance = expected_distance * 0.3
            if endpoint_x < critical_distance:
                urgency = min(1.0, urgency * 2.0)

            # Speed-based urgency adjustment
            if self._v_ego_kph > 25.0:
                speed_factor = 1.0 + (self._v_ego_kph - 25.0) / 80.0
                urgency = min(1.0, urgency * speed_factor)

        # Apply Kalman filtering with lower threshold for better stop detection
        self._slow_down_filter.add_data(urgency)
        urgency_filtered = self._slow_down_filter.get_value() or 0.0
        self._has_slow_down = urgency_filtered > (DECConstants.SLOW_DOWN_PROB * 0.8)
        self._urgency = urgency_filtered

    def _radarless_mode(self):
        """Radarless mode decision logic with emergency handling"""

        # EMERGENCY: MPC FCW - immediate blended mode
        if self._has_mpc_fcw:
            self._mode_manager.request_mode('blended', confidence=1.0, emergency=True)
            return

        # Standstill: use blended
        if self._standstill_count > 3:
            self._mode_manager.request_mode('blended', confidence=0.9)
            return

        # Slow down scenarios: emergency for high urgency, normal for lower urgency
        if self._has_slow_down:
            if self._urgency > 0.7:
                # Emergency: immediate blended mode for high urgency stops
                self._mode_manager.request_mode('blended', confidence=1.0, emergency=True)
            else:
                # Normal: blended with urgency-based confidence
                confidence = min(1.0, self._urgency * 1.5)
                self._mode_manager.request_mode('blended', confidence=confidence)
            return

        # Driving slow: use ACC (but not if actively slowing down)
        if self._has_slowness and not self._has_slow_down:
            self._mode_manager.request_mode('acc', confidence=0.8)
            return

        # Default: ACC
        self._mode_manager.request_mode('acc', confidence=0.7)

    def _radar_mode(self):
        """Radar mode with emergency handling"""

        # EMERGENCY: MPC FCW - immediate blended mode
        if self._has_mpc_fcw:
            self._mode_manager.request_mode('blended', confidence=1.0, emergency=True)
            return

        # If lead detected and not in standstill: always use ACC
        if self._has_lead_filtered and not (self._standstill_count > 3):
            self._mode_manager.request_mode('acc', confidence=1.0)
            return

        # Slow down scenarios: emergency for high urgency, normal for lower urgency
        if self._has_slow_down:
            if self._urgency > 0.7:
                # Emergency: immediate blended mode for high urgency stops
                self._mode_manager.request_mode('blended', confidence=1.0, emergency=True)
            else:
                # Normal: blended with urgency-based confidence
                confidence = min(1.0, self._urgency * 1.3)
                self._mode_manager.request_mode('blended', confidence=confidence)
            return

        # Standstill: use blended
        if self._standstill_count > 3:
            self._mode_manager.request_mode('blended', confidence=0.9)
            return

        # Driving slow: use ACC (but not if actively slowing down)
        if self._has_slowness and not self._has_slow_down:
            self._mode_manager.request_mode('acc', confidence=0.8)
            return

        # Default: ACC
        self._mode_manager.request_mode('acc', confidence=0.7)

    def update(self, sm: messaging.SubMaster):
        """Main update loop - call every frame"""
        if not self.enabled:
            self.active = False
            return

        # Update parameters
        self._read_params()

        # Update MPC FCW count
        self.set_mpc_fcw_crash_cnt()

        # Update all calculations
        self._update_calculations(sm)

        # Choose mode based on radar availability
        if self._CP.radarUnavailable:
            self._radarless_mode()
        else:
            self._radar_mode()

        # Update mode manager
        self._mode_manager.update()

        # Update active state
        self.active = sm['selfdriveState'].experimentalMode and self.enabled

        self._frame += 1

    def set_enabled(self, enabled: bool):
        """Enable or disable DEC"""
        self.enabled = enabled
        self.params.put_bool("eop_dec_enabled", enabled)
