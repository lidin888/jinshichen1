#!/usr/bin/env python3
"""
EnhancedOpenpilot Lane Change Assist (LCA) Controller - ULTRA SIMPLIFIED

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

import time
import math
from dataclasses import dataclass
from typing import Optional, Tuple, Dict, List

import cereal.messaging as messaging
from cereal import car, log
from openpilot.common.params import Params
from openpilot.common.conversions import Conversions as CV
from openpilot.common.realtime import DT_MDL

LaneChangeState = log.LaneChangeState
LaneChangeDirection = log.LaneChangeDirection

# Simple parameters
LANE_CHANGE_SPEED_MIN = 20 * CV.MPH_TO_MS
MIN_LANE_WIDTH = 2.5  # meters

@dataclass
class LcaStatus:
    """Ultra-simple LCA status"""
    enabled: bool
    left_lane_clear: bool
    right_lane_clear: bool
    left_lane_width: float
    right_lane_width: float
    state: str  # 'ready', 'waiting_left', 'waiting_right', 'executing'

class EopLcaController:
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
        
        # Hardware detection
        self.has_axm1 = self.params.get_bool("HasAXM1Accelerator")
        self.has_side_cameras = self.params.get_bool("HasBlindSpotCameras")
        self.enabled = self.params.get_bool("eop_auto_lane_change") and self.has_axm1 and self.has_side_cameras
        
        # Simple state
        self.left_lane_clear = True
        self.right_lane_clear = True
        self.left_lane_width = 0.0
        self.right_lane_width = 0.0
        
        # Enhanced model input cache
        self.enhanced_input = {
            'left_lane_available': False,
            'right_lane_available': False,
            'left_blindspot_clear': True,
            'right_blindspot_clear': True,
            'left_adjacent_vehicles': [],
            'right_adjacent_vehicles': [],
            'emergency_mode': False
        }
        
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
        
    def create_model_enhancement(self, sm: messaging.SubMaster, carstate: car.CarState) -> Dict:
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
            'timestamp': time.time()
        }
        
        self.enhanced_input = enhancement
        return enhancement
        
    def update(self, sm: messaging.SubMaster, carstate: car.CarState, 
               lateral_active: bool, lane_change_prob: float) -> Tuple[bool, LcaStatus, Dict]:
        """Ultra-simple update - just collect data and return status"""
        
        # Update camera analysis
        enhancement = self.create_model_enhancement(sm, carstate)
        
        # Update simple state
        self.left_lane_clear = enhancement['left_blindspot_clear']
        self.right_lane_clear = enhancement['right_blindspot_clear']
        self.left_lane_width = enhancement['left_lane_width']
        self.right_lane_width = enhancement['right_lane_width']
        
        # Simple UI state
        one_blinker = carstate.leftBlinker != carstate.rightBlinker
        below_speed = carstate.vEgo < LANE_CHANGE_SPEED_MIN
        
        if not self.enabled or below_speed or not one_blinker:
            state = "Ready"
        elif carstate.leftBlinker:
            state = "Safe" if enhancement['left_blindspot_clear'] else "Vehicle left"
        elif carstate.rightBlinker:
            state = "Safe" if enhancement['right_blindspot_clear'] else "Vehicle right"
        else:
            state = "Ready"
            
        status = LcaStatus(
            enabled=self.enabled,
            left_lane_clear=self.left_lane_clear,
            right_lane_clear=self.right_lane_clear,
            left_lane_width=self.left_lane_width,
            right_lane_width=self.right_lane_width,
            state=state
        )
        
        # IMPORTANT: We don't apply torque - modeld handles everything
        # We just provide enhanced data and status
        return False, status, enhancement
        
    def get_debug_info(self) -> Dict:
        """Simple debug info"""
        return {
            'enabled': self.enabled,
            'left_lane_clear': self.left_lane_clear,
            'right_lane_clear': self.right_lane_clear,
            'left_lane_width': round(self.left_lane_width, 2),
            'right_lane_width': round(self.right_lane_width, 2),
            'enhanced_input_count': len(self.enhanced_input.get('left_adjacent_vehicles', [])) + len(self.enhanced_input.get('right_adjacent_vehicles', [])),
            'emergency_mode': self.enhanced_input.get('emergency_mode', False)
        }