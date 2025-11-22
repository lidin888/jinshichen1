#!/usr/bin/env python3
"""
EnhancedPilot Lane Change Assist (LCA) Controller - ULTRA SIMPLIFIED

NEW ARCHITECTURE - This controller is now just a COORDINATOR:
1. Collects multi-camera lane data from stereod/leftd/rightd
2. Feeds ENHANCED INPUT to modeld for better lane change decisions
3. Coordinates with pathd for emergency situations
4. Provides UI status only - NO trajectory generation

The flow is now:
modeld ← enhanced_input ← LCA controller ← multi-camera perception
   ↓
pathd ← emergency_only_during_lane_changes
   ↓
controlsd ← executes modeld trajectory
"""

import math
import time
from dataclasses import dataclass
from enum import Enum, auto
from typing import Dict, List, Optional, Tuple

import cereal.messaging as messaging
from cereal import car, log
from openpilot.common.conversions import Conversions as CV
from openpilot.common.params import Params

LaneChangeDirection = log.LaneChangeDirection

# Baseline lane width requirement (meters)
MIN_LANE_WIDTH = 2.5


class LcaMode(Enum):
  NUDGE = auto()
  AUTO_DELAY = auto()
  AUTO_INSTANT = auto()


class LcaState(Enum):
  OFF = auto()
  PREPARE = auto()
  STARTING = auto()
  FINISHING = auto()


@dataclass
class LcaConfig:
  mode: LcaMode
  auto_delay: float  # seconds
  min_speed_mph: float
  bsm_delay: float
  one_per_signal: bool

  @property
  def min_speed_ms(self) -> float:
    return self.min_speed_mph * CV.MPH_TO_MS


@dataclass
class LcaStatus:
  enabled: bool = False
  state: str = LcaState.OFF.name
  direction: LaneChangeDirection = LaneChangeDirection.none
  lane_available: bool = False
  blindspot_clear: bool = True
  voice_confirmed: bool = False
  torque_confirmed: bool = False
  ready_to_start: bool = False
  lane_change_active: bool = False
  reason: str = "init"
  time_in_state: float = 0.0
  mode: str = LcaMode.NUDGE.name


class EpLcaController:
    """
    ULTRA-SIMPLIFIED LCA Controller - Just a coordinator
    
    Does ONLY these things:
    1. Collect lane data from cameras
    2. Feed enhanced input to modeld  
    3. Coordinate emergency mode with pathd
    4. Show UI status
    
    Does NOT:
    - Generate trajectories (modeld does this)
    - Execute lane changes (modeld does this)
    - Do complex safety logic (trackd + pathd do this)
    """
    def __init__(self, CP: car.CarParams, params: Params | None = None):
        self.CP = CP
        self.params = params or Params()

        self.has_axm1 = self.params.get_bool("HasAXM1Accelerator")
        self.has_side_cameras = self.params.get_bool("HasBlindSpotCameras")
        self.enabled = self.params.get_bool("EPAutoLaneChange") and self.has_axm1 and self.has_side_cameras

        self.config = self._load_config()

        # State machine tracking
        self.state: LcaState = LcaState.OFF
        self.state_start_time: float = time.monotonic()
        self.direction: LaneChangeDirection = LaneChangeDirection.none
        self.signal_confirmed: bool = False
        self.blindspot_clear_since: Optional[float] = None

        # Cached perception data
        self.left_lane_width: float = 0.0
        self.right_lane_width: float = 0.0
        self.left_lane_clear: bool = True
        self.right_lane_clear: bool = True

        self.enhanced_input = {
            'left_lane_available': False,
            'right_lane_available': False,
            'left_blindspot_clear': True,
            'right_blindspot_clear': True,
            'left_adjacent_vehicles': [],
            'right_adjacent_vehicles': [],
            'emergency_mode': False,
        }
    def _load_config(self) -> LcaConfig:
        def _get_str(key: str, default: str) -> str:
            value = self.params.get(key)
            if value is None:
                return default
            return value.decode('utf-8', errors='ignore') or default

        def _get_float(key: str, default: float) -> float:
            value = self.params.get(key)
            if value is None:
                return default
            try:
                return float(value.decode('utf-8', errors='ignore'))
            except (ValueError, AttributeError):
                return default

        def _get_bool(key: str, default: bool) -> bool:
            value = self.params.get(key)
            if value is None:
                return default
            decoded = value.decode('utf-8', errors='ignore').lower()
            return decoded not in ("0", "false", "off")

        mode_str = _get_str("EPLcaMode", "NUDGE").upper()
        mode = LcaMode[mode_str] if mode_str in LcaMode.__members__ else LcaMode.NUDGE

        return LcaConfig(
            mode=mode,
            auto_delay=max(0.0, _get_float("EPLcaAutoDelay", 0.5)),
            min_speed_mph=max(10.0, _get_float("EPLcaMinSpeedMph", 20.0)),
            bsm_delay=max(0.0, _get_float("EPLcaBsmDelay", 0.4)),
            one_per_signal=_get_bool("EPLcaOnePerSignal", True),
        )

    def analyze_cameras(self, sm: messaging.SubMaster) -> Dict:
        """Simple camera analysis - just the essentials"""
        # Get stereo lane info from modelV2
        model_v2 = sm.get('modelV2')
        left_width = 0.0
        right_width = 0.0
        left_clear = True
        right_clear = True
        
        if model_v2 and hasattr(model_v2, 'laneLines') and len(model_v2.laneLines) >= 4:
            try:
                # Simple lane width calculation
                if hasattr(model_v2.laneLines[0], 'y') and hasattr(model_v2.laneLines[1], 'y'):
                    left_y = model_v2.laneLines[0].y
                    left_center_y = model_v2.laneLines[1].y
                    if len(left_y) > 0 and len(left_center_y) > 0:
                        left_width = abs(left_y[0] - left_center_y[0])
                        
                if hasattr(model_v2.laneLines[3], 'y') and hasattr(model_v2.laneLines[2], 'y'):
                    right_y = model_v2.laneLines[3].y
                    right_center_y = model_v2.laneLines[2].y
                    if len(right_y) > 0 and len(right_center_y) > 0:
                        right_width = abs(right_y[0] - right_center_y[0])
                        
            except (AttributeError, IndexError):
                pass
        
        # Get blind spot info from side cameras via trackd
        tracked_objects = sm.get('trackedObjects')
        left_vehicles = []
        right_vehicles = []
        
        if tracked_objects and hasattr(tracked_objects, 'objects'):
            for obj in tracked_objects.objects:
                if obj.prob < 0.5:
                    continue
                    
                if not (hasattr(obj, 'dRel') and hasattr(obj, 'yRel') and math.isfinite(obj.dRel) and math.isfinite(obj.yRel)):
                    continue
                
                # Check if from side cameras
                if hasattr(obj, 'cameraSources') and obj.cameraSources:
                    # Left side detection
                    if any(cam in obj.cameraSources for cam in ['leftFront', 'leftRear']):
                        if -6.0 <= obj.yRel <= -2.5 and -15.0 <= obj.dRel <= 15.0:
                            left_vehicles.append({
                                'dRel': obj.dRel,
                                'yRel': obj.yRel,
                                'vRel': getattr(obj, 'vRel', 0.0),
                                'confidence': obj.prob
                            })
                            
                    # Right side detection  
                    if any(cam in obj.cameraSources for cam in ['rightFront', 'rightRear']):
                        if 2.5 <= obj.yRel <= 6.0 and -15.0 <= obj.dRel <= 15.0:
                            right_vehicles.append({
                                'dRel': obj.dRel,
                                'yRel': obj.yRel,
                                'vRel': getattr(obj, 'vRel', 0.0),
                                'confidence': obj.prob
                            })
        
        # Simple blind spot logic: vehicles in critical zone
        left_clear = len([v for v in left_vehicles if -10.0 <= v['dRel'] <= 5.0]) == 0
        right_clear = len([v for v in right_vehicles if -10.0 <= v['dRel'] <= 5.0]) == 0
        
        return {
            'left_lane_width': left_width,
            'right_lane_width': right_width,
            'left_blindspot_clear': left_clear,
            'right_blindspot_clear': right_clear,
            'left_adjacent_vehicles': left_vehicles,
            'right_adjacent_vehicles': right_vehicles
        }
        
    def create_model_enhancement(self, sm: messaging.SubMaster, carstate: car.CarState, voice_confirm_direction: LaneChangeDirection | None) -> Dict:
        """Create enhanced input for modeld - just the key data"""
        camera_data = self.analyze_cameras(sm)
        
        # Simple lane availability
        left_available = camera_data['left_lane_width'] >= MIN_LANE_WIDTH
        right_available = camera_data['right_lane_width'] >= MIN_LANE_WIDTH
        
        # Simple emergency detection
        emergency_mode = False
        tracked_objects = sm.get('trackedObjects')
        if tracked_objects and hasattr(tracked_objects, 'objects'):
            for obj in tracked_objects.objects:
                if (hasattr(obj, 'dRel') and hasattr(obj, 'vRel') and 
                    obj.dRel > 0 and obj.dRel < 15.0 and abs(obj.yRel) < 2.0):
                    relative_speed = abs(obj.vRel)
                    ttc = obj.dRel / max(relative_speed + 0.1, 0.1)
                    if ttc < 2.0 and obj.prob > 0.7:
                        emergency_mode = True
                        break
        
        enhancement = {
            'left_lane_available': left_available,
            'right_lane_available': right_available,
            'left_blindspot_clear': camera_data['left_blindspot_clear'],
            'right_blindspot_clear': camera_data['right_blindspot_clear'],
            'left_lane_width': camera_data['left_lane_width'],
            'right_lane_width': camera_data['right_lane_width'],
            'left_adjacent_vehicles': camera_data['left_adjacent_vehicles'],
            'right_adjacent_vehicles': camera_data['right_adjacent_vehicles'],
            'emergency_mode': emergency_mode,
            'voice_confirm_direction': voice_confirm_direction.name if voice_confirm_direction else "",
            'timestamp': time.time(),
        }

        self.enhanced_input = enhancement
        return enhancement
        
    def update(self, sm: messaging.SubMaster, carstate: car.CarState,
               lateral_active: bool, lane_change_prob: float,
               voice_confirm_direction: LaneChangeDirection | None = None) -> Tuple[bool, LcaStatus, Dict]:
        """Update the LCA state machine and return status/enhancement."""

        enhancement = self.create_model_enhancement(sm, carstate, voice_confirm_direction)

        self.left_lane_clear = enhancement['left_blindspot_clear']
        self.right_lane_clear = enhancement['right_blindspot_clear']
        self.left_lane_width = enhancement['left_lane_width']
        self.right_lane_width = enhancement['right_lane_width']

        now = time.monotonic()
        direction_request = self._requested_direction(carstate)
        one_blinker = direction_request != LaneChangeDirection.none
        if not one_blinker:
            self.signal_confirmed = False
            self.blindspot_clear_since = None

        blindspot_clear = self._direction_blindspot_cleared(direction_request)
        if blindspot_clear and direction_request != LaneChangeDirection.none:
            if self.blindspot_clear_since is None:
                self.blindspot_clear_since = now
        else:
            self.blindspot_clear_since = None

        lane_available = self._direction_lane_available(direction_request)
        min_speed_ok = carstate.vEgo >= self.config.min_speed_ms
        bsm_ready = (self.config.bsm_delay <= 0.0) or (
            self.blindspot_clear_since is not None and
            (now - self.blindspot_clear_since) >= self.config.bsm_delay
        )

        voice_ok = direction_request != LaneChangeDirection.none and voice_confirm_direction == direction_request
        torque_ok = bool(getattr(carstate, "steeringPressed", False))

        ready_reason = "ready"
        can_prepare = True
        if not self.enabled:
            ready_reason = "disabled"
            can_prepare = False
        elif not lateral_active:
            ready_reason = "lat_inactive"
            can_prepare = False
        elif not one_blinker:
            ready_reason = "waiting_blinker"
            can_prepare = False
        elif not min_speed_ok:
            ready_reason = "waiting_speed"
            can_prepare = False
        elif not lane_available:
            ready_reason = "lane_unavailable"
            can_prepare = False
        elif not blindspot_clear:
            ready_reason = "blindspot"
            can_prepare = False
        elif not bsm_ready:
            ready_reason = "bsm_delay"
            can_prepare = False

        if self.config.one_per_signal and self.signal_confirmed and direction_request == self.direction:
            can_prepare = False
            ready_reason = "one_per_signal"

        confirmation_ready = False
        if self.state == LcaState.PREPARE:
            if voice_ok:
                confirmation_ready = True
                ready_reason = "voice_confirmed"
            elif self.config.mode == LcaMode.NUDGE and torque_ok:
                confirmation_ready = True
                ready_reason = "torque_confirmed"
            elif self.config.mode == LcaMode.AUTO_DELAY and (now - self.state_start_time) >= self.config.auto_delay:
                confirmation_ready = True
                ready_reason = "auto_delay_elapsed"
            elif self.config.mode == LcaMode.AUTO_INSTANT:
                confirmation_ready = True
                ready_reason = "auto_instant"
            else:
                ready_reason = "waiting_confirm"

        if self.state == LcaState.OFF:
            if can_prepare and direction_request != LaneChangeDirection.none:
                self._transition(LcaState.PREPARE, direction_request)
        elif self.state == LcaState.PREPARE:
            if not can_prepare or direction_request != self.direction:
                self._transition(LcaState.OFF, LaneChangeDirection.none)
            elif confirmation_ready:
                self.signal_confirmed = True
                self._transition(LcaState.STARTING, self.direction)
        elif self.state == LcaState.STARTING:
            if lane_change_prob < 0.05 and not one_blinker:
                self._transition(LcaState.FINISHING, self.direction)
        elif self.state == LcaState.FINISHING:
            if not one_blinker:
                self._transition(LcaState.OFF, LaneChangeDirection.none)

        status = LcaStatus(
            enabled=self.enabled,
            state=self.state.name,
            direction=self.direction,
            lane_available=lane_available,
            blindspot_clear=blindspot_clear,
            voice_confirmed=voice_ok if self.state == LcaState.PREPARE else False,
            torque_confirmed=torque_ok,
            ready_to_start=confirmation_ready or self.state in (LcaState.STARTING, LcaState.FINISHING),
            lane_change_active=self.state != LcaState.OFF,
            reason=ready_reason,
            time_in_state=now - self.state_start_time,
            mode=self.config.mode.name,
        )

        return False, status, enhancement

    def _requested_direction(self, carstate: car.CarState) -> LaneChangeDirection:
        left = bool(carstate.leftBlinker)
        right = bool(carstate.rightBlinker)
        if left and not right:
            return LaneChangeDirection.left
        if right and not left:
            return LaneChangeDirection.right
        return LaneChangeDirection.none

    def _direction_blindspot_cleared(self, direction: LaneChangeDirection) -> bool:
        if direction == LaneChangeDirection.left:
            return self.left_lane_clear
        if direction == LaneChangeDirection.right:
            return self.right_lane_clear
        return True

    def _direction_lane_available(self, direction: LaneChangeDirection) -> bool:
        if direction == LaneChangeDirection.left:
            return self.left_lane_width >= MIN_LANE_WIDTH
        if direction == LaneChangeDirection.right:
            return self.right_lane_width >= MIN_LANE_WIDTH
        return False

    def _transition(self, state: LcaState, direction: LaneChangeDirection) -> None:
        self.state = state
        self.direction = direction
        self.state_start_time = time.monotonic()
