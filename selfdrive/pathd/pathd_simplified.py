#!/usr/bin/env python3
"""
EnhancedOpenPilot Path Planning Daemon (Simplified Architecture)

REDESIGNED ROLE:
- Long-term navigation-based path planning ONLY
- Consumes navd for route guidance and trackd for object awareness
- Generates lane change requests for modeld (doesn't execute them)
- Emergency collision prevention during active maneuvers
- NO direct lane change decision making - that's for modeld + LCA controller

KEY CHANGES:
- Removed direct lane change safety logic (moved to trackd + LCA controller)
- Focus on navigation route following and strategic planning
- Emergency mode only during active lane changes/navigation maneuvers
- Simple trajectory suggestions rather than complex control logic
"""

import time
import math
from dataclasses import dataclass
from typing import Optional, List, Dict

import numpy as np
import cereal.messaging as messaging
from cereal import log
from openpilot.common.params import Params

# Navigation planning parameters
NAV_LOOKAHEAD_TIME = 30.0  # seconds ahead for navigation planning
LANE_CHANGE_PREP_DISTANCE = 100.0  # meters before lane change
EMERGENCY_BRAKE_THRESHOLD = 2.0  # seconds TTC for emergency braking
EMERGENCY_STEER_THRESHOLD = 1.5  # meters lateral clearance for emergency

@dataclass
class NavPlan:
    """Navigation-based path plan"""
    lane_change_needed: bool
    target_lane: str  # 'left', 'right', or 'current'
    distance_to_maneuver: float
    urgency: float  # 0.0-1.0, how urgent the maneuver is
    route_confidence: float  # 0.0-1.0, confidence in navigation data

@dataclass 
class EmergencyStatus:
    """Emergency collision prevention status"""
    emergency_active: bool
    emergency_reason: str
    emergency_objects: List[Dict]
    recommended_action: str  # 'brake', 'steer_left', 'steer_right', 'none'

class PathD:
    """
    Navigation-focused path planner
    
    RESPONSIBILITIES:
    1. Long-term route planning based on navd input
    2. Strategic lane change planning (WHEN to change, not HOW)
    3. Emergency collision prevention during maneuvers
    4. Coordination with modeld for trajectory execution
    
    DOES NOT HANDLE:
    - Direct lane change execution (modeld does this)
    - Blind spot monitoring (trackd + LCA controller do this)
    - Smart offset calculations (SOC controller does this)
    """
    
    def __init__(self):
        self.pm = messaging.PubMaster(['enhancedTrajectory', 'pathPlan'])
        self.sm = messaging.SubMaster([
            'navInstruction',
            'navigationData', 
            'trackedObjects',
            'modelV2',
            'carState',
            'lcaStatus'  # From LCA controller
        ])
        
        self.params = Params()
        
        # Navigation state
        self.nav_plan = NavPlan(
            lane_change_needed=False,
            target_lane='current',
            distance_to_maneuver=1000.0,
            urgency=0.0,
            route_confidence=0.0
        )
        
        # Emergency state
        self.emergency_status = EmergencyStatus(
            emergency_active=False,
            emergency_reason="",
            emergency_objects=[],
            recommended_action="none"
        )
        
        # Coordination state
        self.lane_change_active = False
        self.navigation_mode = False
        
    def update_navigation_plan(self, nav_data, car_state) -> NavPlan:
        """
        Analyze navigation data to determine long-term path plan
        Focus on strategic decisions, not tactical execution
        """
        plan = NavPlan(
            lane_change_needed=False,
            target_lane='current',
            distance_to_maneuver=1000.0,
            urgency=0.0,
            route_confidence=0.0
        )
        
        if nav_data is None or not hasattr(nav_data, 'navigationInstruction'):
            return plan
            
        instruction = nav_data.navigationInstruction
        if instruction is None:
            return plan
            
        # Extract maneuver information
        maneuver_type = getattr(instruction, 'maneuverType', '')
        maneuver_modifier = getattr(instruction, 'maneuverModifier', '')
        distance = getattr(instruction, 'distance', 1000.0)
        
        # Determine if lane change is needed
        turning_maneuvers = ['turn', 'uturn', 'fork', 'merge']
        direction_indicators = ['left', 'right', 'sharp left', 'sharp right']
        
        is_turning_maneuver = any(mtype in maneuver_type.lower() for mtype in turning_maneuvers)
        has_direction = any(dir in maneuver_modifier.lower() for dir in direction_indicators)
        
        if is_turning_maneuver and has_direction:
            # Determine target lane based on maneuver
            if 'left' in maneuver_modifier.lower():
                plan.target_lane = 'left'
                plan.lane_change_needed = True
            elif 'right' in maneuver_modifier.lower():
                plan.target_lane = 'right'
                plan.lane_change_needed = True
                
            plan.distance_to_maneuver = max(distance, 0.0)
            
            # Calculate urgency (0.0-1.0)
            if distance < 200.0:  # Very close
                plan.urgency = 1.0
            elif distance < 500.0:  # Moderate distance
                plan.urgency = 0.7
            elif distance < 1000.0:  # Far away
                plan.urgency = 0.3
            else:
                plan.urgency = 0.1
                
            plan.route_confidence = getattr(instruction, 'confidence', 0.8)
            
        # Handle highway exits and merges
        if 'exit' in maneuver_type.lower() or 'merge' in maneuver_type.lower():
            plan.lane_change_needed = True
            plan.target_lane = 'right' if 'exit' in maneuver_type.lower() else 'left'
            plan.distance_to_maneuver = max(distance, 0.0)
            plan.urgency = 0.8 if distance < 300.0 else 0.4
            plan.route_confidence = 0.9
            
        return plan
        
    def evaluate_emergency_situation(self, tracked_objects, car_state) -> EmergencyStatus:
        """
        Simple emergency evaluation - only during active maneuvers
        Returns emergency status for collision prevention
        """
        status = EmergencyStatus(
            emergency_active=False,
            emergency_reason="",
            emergency_objects=[],
            recommended_action="none"
        )
        
        # Only evaluate emergencies during active maneuvers
        if not (self.lane_change_active or self.navigation_mode):
            return status
            
        emergency_objects = []
        
        for obj in tracked_objects:
            if obj.prob < 0.7:  # High confidence only for emergencies
                continue
                
            if not (hasattr(obj, 'dRel') and hasattr(obj, 'yRel') and 
                   math.isfinite(obj.dRel) and math.isfinite(obj.yRel)):
                continue
                
            # Emergency: object directly in path within critical distance
            if obj.dRel > 0 and obj.dRel < 20.0 and abs(obj.yRel) < 2.0:  # In our path
                # Calculate time to collision
                relative_speed = abs(getattr(obj, 'vRel', 0.0))
                time_to_collision = obj.dRel / max(relative_speed + 0.1, 0.1)
                
                if time_to_collision < EMERGENCY_BRAKE_THRESHOLD:
                    emergency_objects.append({
                        'dRel': obj.dRel,
                        'yRel': obj.yRel,
                        'vRel': getattr(obj, 'vRel', 0.0),
                        'time_to_collision': time_to_collision,
                        'confidence': obj.prob
                    })
        
        if emergency_objects:
            # Find most critical object
            most_critical = min(emergency_objects, key=lambda x: x['time_to_collision'])
            
            status.emergency_active = True
            status.emergency_reason = f"Collision imminent: {most_critical['time_to_collision']:.1f}s"
            status.emergency_objects = emergency_objects
            
            # Simple action recommendation
            if most_critical['yRel'] < -0.5:  # Object slightly left
                status.recommended_action = "steer_right"
            elif most_critical['yRel'] > 0.5:  # Object slightly right
                status.recommended_action = "steer_left"  
            else:
                status.recommended_action = "brake"
                
        return status
        
    def generate_path_suggestion(self, nav_plan, emergency_status, car_state) -> Dict:
        """
        Generate simple path suggestions for modeld
        Returns trajectory hints rather than detailed control commands
        """
        suggestion = {
            'lane_change_requested': nav_plan.lane_change_needed,
            'target_lane': nav_plan.target_lane,
            'urgency': nav_plan.urgency,
            'emergency_override': emergency_status.emergency_active,
            'emergency_action': emergency_status.recommended_action,
            'confidence': nav_plan.route_confidence * (0.5 if emergency_status.emergency_active else 1.0)
        }
        
        return suggestion
        
    def update(self) -> None:
        """Main update loop - simplified navigation planner"""
        self.sm.update(0)
        
        # Get inputs
        nav_data = self.sm.get('navigationData')
        nav_instruction = self.sm.get('navInstruction')
        tracked_objects = self.sm.get('trackedObjects')
        model_v2 = self.sm.get('modelV2')
        car_state = self.sm.get('carState')
        lca_status = self.sm.get('lcaStatus')
        
        # Update navigation plan
        self.nav_plan = self.update_navigation_plan(nav_data, car_state)
        
        # Update emergency status (only during maneuvers)
        if tracked_objects and hasattr(tracked_objects, 'objects'):
            self.emergency_status = self.evaluate_emergency_situation(tracked_objects.objects, car_state)
        
        # Update coordination state
        if lca_status:
            self.lane_change_active = getattr(lca_status, 'lane_change_active', False)
        else:
            self.lane_change_active = False
            
        self.navigation_mode = self.nav_plan.lane_change_needed or self.lane_change_active
        
        # Generate path suggestions for modeld
        path_suggestion = self.generate_path_suggestion(self.nav_plan, self.emergency_status, car_state)
        
        # Publish path plan for modeld consumption
        self.publish_path_plan(path_suggestion, car_state)
        
        # Publish emergency trajectory if needed
        if self.emergency_status.emergency_active:
            self.publish_emergency_trajectory(self.emergency_status, car_state)
        else:
            # Normal operation - let modeld handle trajectory
            self.publish_normal_trajectory(path_suggestion, car_state)
            
    def publish_path_plan(self, path_suggestion, car_state):
        """Publish path plan message for modeld and other consumers"""
        msg = messaging.new_message('pathPlan')
        pp = msg.pathPlan
        
        pp.laneChangeRequested = path_suggestion['lane_change_requested']
        pp.targetLane = path_suggestion['target_lane']
        pp.laneChangeUrgency = path_suggestion['urgency']
        pp.laneChangeConfidence = path_suggestion['confidence']
        pp.emergencyOverride = path_suggestion['emergency_override']
        pp.emergencyAction = path_suggestion['emergency_action']
        
        pp.speed = car_state.vEgo if car_state else 0.0
        pp.frameId = self.sm.frame
        
        self.pm.send('pathPlan', msg)
        
    def publish_emergency_trajectory(self, emergency_status, car_state):
        """Publish emergency trajectory when collision is imminent"""
        msg = messaging.new_message('enhancedTrajectory')
        et = msg.enhancedTrajectory
        
        # Simple emergency trajectory
        if emergency_status.recommended_action == "brake":
            # Emergency braking
            et.t = [0.0, 1.0, 2.0]
            et.x = [0.0, 5.0, 8.0]  # Short distance
            et.y = [0.0, 0.0, 0.0]  # Stay in lane
            et.v = [car_state.vEgo, car_state.vEgo * 0.5, car_state.vEgo * 0.2]  # Hard brake
            et.lateralAdjustment = [0.0, 0.0, 0.0]
            et.speedAdjustment = [-5.0, -8.0, -10.0]  # Strong braking
            
        elif emergency_status.recommended_action in ["steer_left", "steer_right"]:
            # Emergency steering
            steer_direction = -0.5 if emergency_status.recommended_action == "steer_left" else 0.5
            et.t = [0.0, 1.0, 2.0]
            et.x = [0.0, 10.0, 15.0]
            et.y = [0.0, steer_direction, steer_direction * 0.5]  # Quick steer then stabilize
            et.v = [car_state.vEgo, car_state.vEgo * 0.8, car_state.vEgo * 0.9]
            et.lateralAdjustment = [steer_direction, steer_direction, steer_direction * 0.5]
            et.speedAdjustment = [-2.0, -1.0, 0.0]
            
        et.numObjectsConsidered = len(emergency_status.emergency_objects)
        et.emergencyMode = True
        
        self.pm.send('enhancedTrajectory', msg)
        
    def publish_normal_trajectory(self, path_suggestion, car_state):
        """Publish normal trajectory suggestions (modeld will override if needed)"""
        msg = messaging.new_message('enhancedTrajectory')
        et = msg.enhancedTrajectory
        
        # Simple suggestions - modeld will generate actual trajectory
        if path_suggestion['lane_change_requested']:
            # Suggest lane change parameters
            et.t = [0.0, 5.0, 10.0]  # Suggest timing
            et.x = [0.0, 50.0, 100.0]  # Distance range
            et.y = [0.0, 0.0, 0.0]  # Let modeld decide lateral
            et.v = [car_state.vEgo, car_state.vEgo, car_state.vEgo]  # Maintain speed
            et.lateralAdjustment = [0.0, 0.0, 0.0]  # Modeld will calculate
            et.speedAdjustment = [0.0, 0.0, 0.0]
            et.laneChangeHint = path_suggestion['target_lane']
            et.laneChangeUrgency = path_suggestion['urgency']
        else:
            # Normal lane keeping
            et.t = [0.0, 5.0, 10.0]
            et.x = [0.0, 50.0, 100.0]
            et.y = [0.0, 0.0, 0.0]
            et.v = [car_state.vEgo, car_state.vEgo, car_state.vEgo]
            et.lateralAdjustment = [0.0, 0.0, 0.0]
            et.speedAdjustment = [0.0, 0.0, 0.0]
            
        et.numObjectsConsidered = 0
        et.emergencyMode = False
        
        self.pm.send('enhancedTrajectory', msg)
        
    def run(self) -> None:
        """Main run loop"""
        while True:
            self.update()
            

def main() -> None:
    """Entry point"""
    config_realtime_process(5, 'selfdrive.pathd.pathd')
    
    pathd = PathD()
    pathd.run()


if __name__ == "__main__":
    main()