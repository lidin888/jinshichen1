#!/usr/bin/env python3
"""
====================================================================
Eop_SOC_CONTROLLER - Smart Offset Crosscheck (UNIVERSAL FEATURE)
====================================================================

PURPOSE:
Validates and crosschecks car's MPC lateral offset with our computed offset
for enhanced lateral safety across ALL product variants.

UNIVERSAL DESIGN (Works on ALL products):
- EOP2 SE: Reads MPC CAN + computes from road edges + radar
- EOP2: Reads MPC CAN + computes from stereod YOLOv8
- EOP2 Pro: Reads MPC CAN + computes from pathd + full surround

KEY INSIGHT (Deepal S05 / Modern Cars):
Newer cars broadcast their MPC camera's lateral offset via CAN:
  - MPC_LatPathDY: Lateral path offset [-5, 5] meters (Message 0x31A)
  - MPC_TargetBasedLateralControl: Control type (0=none, 1=around, 2=lane, 3=target)

SOC CROSSCHECK LOGIC:
1. Read car's MPC lateral offset from CAN (CarState.mpcLateralOffset)
2. Compute our offset using available sensors:
   - Road edges from modelV2 (always available)
   - Radar lead detection (always available)
   - pathd detections (optional - EOP2/Pro only)
3. Crosscheck: Validate car's MPC against our calculation
4. Output: Conservative blended offset or alert on disagreement

SAFETY PHILOSOPHY:
- Trust but verify: Car's MPC is primary, we validate
- Conservative blending: Use smaller offset when disagreement
- Alert on large discrepancy (>0.5m difference)
- Graceful degradation: If car's MPC unavailable, use our offset only

INTEGRATION POINT:
- controlsd.py → eop_soc_controller → lateral planner
- NOT embedded in pathd (pathd is stereo-only, SOC is universal)

CAN SIGNALS REQUIRED (Deepal S05 DBC):
- MPC_LatPathDY (Message 0x31A, Signal: bits 221|10)
- MPC_TargetBasedLateralControl (Message 0x31A, Signal: bits 150|2)

CEREAL MESSAGES:
- Input: carState (MPC CAN signals), modelV2, radarState, pathd (optional)
- Output: socStatus (validated lateral offset)
"""

import time
import math
from typing import Dict, List, Optional
from openpilot.common.params import Params
from cereal import log, messaging

class EopSocController:
    """
    Smart Offset Crosscheck - Universal lateral validation

    Reads car's MPC lateral offset from CAN and crosschecks with our
    computed offset for enhanced safety across all product variants.
    """

    def __init__(self):
        self.params = Params()
        self.enabled = self.params.get_bool("eop_soc_enabled")

        # SOC state
        self.current_offset = 0.0
        self.target_offset = 0.0
        self.last_update_time = time.time()

        # SOC parameters
        self.max_offset = 0.30  # Maximum lateral offset (meters)
        self.min_offset = 0.02  # Minimum offset to activate (meters)
        self.offset_rate = 0.1  # Maximum offset change rate (m/s)

        # Crosscheck parameters
        self.agreement_threshold = 0.5  # Max difference for agreement (meters)
        self.mpc_timeout = 0.5  # Timeout for MPC signal staleness (seconds)

        # Tracking
        self.last_mpc_offset = 0.0
        self.last_mpc_time = 0.0
        self.mpc_available = False

        # Statistics
        self.agreements = 0
        self.disagreements = 0
        self.mpc_more_aggressive = 0
        self.our_more_aggressive = 0

    def _is_mpc_signal_valid(self, car_state) -> bool:
        """Check if car's MPC signal is valid and recent"""
        try:
            # Check if signal exists
            if not hasattr(car_state, 'mpcLateralOffset'):
                return False

            # Check if control is active
            if not hasattr(car_state, 'mpcLateralControlType'):
                return False

            # Control type: 0=none, 1=around, 2=lane, 3=target
            if car_state.mpcLateralControlType == 0:
                return False  # MPC not controlling

            # Check signal range (valid: -5 to 5 meters)
            offset = car_state.mpcLateralOffset
            if not (-5.0 <= offset <= 5.0):
                return False

            # Check staleness (if we have timestamp)
            current_time = time.time()
            if self.last_mpc_time > 0:
                age = current_time - self.last_mpc_time
                if age > self.mpc_timeout:
                    return False

            return True

        except (AttributeError, TypeError):
            return False

    def _compute_our_offset_se(self, model_v2, radar_state) -> float:
        """
        Compute lateral offset for SE model (no stereod)
        Uses: modelV2 road edges + radar lead detection
        """
        offset = 0.0

        try:
            # Method 1: Road edge-based offset (avoid edges)
            if model_v2 and hasattr(model_v2, 'roadEdges'):
                ROAD_SAFETY_MARGIN = 0.5  # Stay 0.5m from edge

                for edge in model_v2.roadEdges:
                    if not edge or not hasattr(edge, 'y') or len(edge.y) == 0:
                        continue

                    # Use edge at ~2s ahead
                    edge_y = edge.y[min(4, len(edge.y) - 1)]

                    if not math.isfinite(edge_y):
                        continue

                    # If edge is close, move away from it
                    if 0.5 < edge_y < 2.0:  # Left edge close
                        offset = min(offset, -(2.0 - edge_y) * 0.5)  # Move right
                    elif -2.0 < edge_y < -0.5:  # Right edge close
                        offset = max(offset, (2.0 + edge_y) * 0.5)  # Move left

            # Method 2: Radar lead-based offset (avoid adjacent vehicles)
            if radar_state and hasattr(radar_state, 'leadOne'):
                lead = radar_state.leadOne

                if lead.status and hasattr(lead, 'yRel'):
                    lateral = lead.yRel
                    distance = lead.dRel if hasattr(lead, 'dRel') else 100.0

                    # If lead in adjacent lane within 30m
                    if distance < 30.0 and abs(lateral) > 2.0:
                        # Simple avoidance: move away from adjacent vehicle
                        if lateral > 0:  # Left adjacent
                            offset = min(offset, -0.15)  # Move right
                        else:  # Right adjacent
                            offset = max(offset, 0.15)  # Move left

            return offset

        except Exception as e:
            return 0.0

    def _compute_our_offset_with_pathd(self, pathd_data) -> float:
        """
        Compute lateral offset using pathd data (EOP2/Pro)
        pathd provides YOLOv8 detections + stereo depth
        """
        try:
            # pathd already computes lateral offset
            # This is the offset from pathd's SOC logic
            if pathd_data and 'lateral_offset' in pathd_data:
                return pathd_data['lateral_offset']

            return 0.0

        except Exception:
            return 0.0

    def _crosscheck_offsets(self, mpc_offset: float, our_offset: float) -> Dict:
        """
        Crosscheck car's MPC offset with our computed offset

        Returns:
            Dict with:
                - final_offset: Validated/blended offset
                - agreement: Boolean (within threshold)
                - reason: String explaining decision
        """
        # Calculate difference
        diff = abs(mpc_offset - our_offset)

        # Case 1: Agreement (within threshold)
        if diff < self.agreement_threshold:
            self.agreements += 1
            return {
                'final_offset': (mpc_offset + our_offset) / 2,  # Average
                'agreement': True,
                'reason': f'Agreement (diff={diff:.2f}m)',
                'mpc_offset': mpc_offset,
                'our_offset': our_offset
            }

        # Case 2: Disagreement - use conservative approach
        self.disagreements += 1

        # Determine which is more aggressive
        if abs(mpc_offset) > abs(our_offset):
            self.mpc_more_aggressive += 1
            # Car's MPC more aggressive - use our conservative offset
            return {
                'final_offset': our_offset,
                'agreement': False,
                'reason': f'MPC aggressive (MPC={mpc_offset:.2f}m, ours={our_offset:.2f}m)',
                'mpc_offset': mpc_offset,
                'our_offset': our_offset
            }
        else:
            self.our_more_aggressive += 1
            # Our system more aggressive - use car's conservative offset
            return {
                'final_offset': mpc_offset,
                'agreement': False,
                'reason': f'Our system aggressive (MPC={mpc_offset:.2f}m, ours={our_offset:.2f}m)',
                'mpc_offset': mpc_offset,
                'our_offset': our_offset
            }

    def _smooth_offset(self, target_offset: float) -> float:
        """Apply rate limiting for smooth transitions"""
        current_time = time.time()
        dt = current_time - self.last_update_time
        self.last_update_time = current_time

        # Calculate maximum change this update
        max_change = self.offset_rate * dt

        # Apply rate limiting
        offset_error = target_offset - self.current_offset

        if abs(offset_error) <= max_change:
            return target_offset
        else:
            return self.current_offset + (max_change if offset_error > 0 else -max_change)

    def update(self, sm: messaging.SubMaster, pathd_data: Optional[Dict] = None) -> Dict:
        """
        Main update loop - crosscheck car's MPC with our offset

        Args:
            sm: SubMaster with carState, modelV2, radarState
            pathd_data: Optional pathd output (EOP2/Pro only)

        Returns:
            Dict with SOC status and validated offset
        """
        # Check if enabled
        if not self.enabled:
            return {
                'enabled': False,
                'active': False,
                'lateral_offset': 0.0,
                'reason': 'SOC disabled'
            }

        # Get car state
        car_state = sm['carState'] if sm.updated['carState'] else None
        model_v2 = sm['modelV2'] if sm.updated['modelV2'] else None
        radar_state = sm['radarState'] if sm.updated['radarState'] else None

        # Check if car's MPC signal is valid
        self.mpc_available = self._is_mpc_signal_valid(car_state)

        if self.mpc_available:
            mpc_offset = car_state.mpcLateralOffset
            self.last_mpc_offset = mpc_offset
            self.last_mpc_time = time.time()
        else:
            mpc_offset = 0.0

        # Compute our offset based on available sensors
        if pathd_data:
            # EOP2/Pro: Use pathd detections (YOLOv8 + stereo)
            our_offset = self._compute_our_offset_with_pathd(pathd_data)
        else:
            # SE: Use road edges + radar
            our_offset = self._compute_our_offset_se(model_v2, radar_state)

        # Crosscheck and validate
        if self.mpc_available:
            # Car's MPC available - crosscheck
            crosscheck = self._crosscheck_offsets(mpc_offset, our_offset)
            target_offset = crosscheck['final_offset']
            reason = crosscheck['reason']
            agreement = crosscheck['agreement']
        else:
            # No MPC signal - use our offset only
            target_offset = our_offset
            reason = 'MPC unavailable - using our offset'
            agreement = False

        # Smooth transition
        self.current_offset = self._smooth_offset(target_offset)

        # Apply minimum threshold
        if abs(self.current_offset) < self.min_offset:
            self.current_offset = 0.0

        # Clamp to maximum
        self.current_offset = max(-self.max_offset, min(self.max_offset, self.current_offset))

        # Return status
        return {
            'enabled': True,
            'active': abs(self.current_offset) > self.min_offset,
            'lateral_offset': self.current_offset,
            'target_offset': target_offset,
            'mpc_available': self.mpc_available,
            'mpc_offset': mpc_offset if self.mpc_available else None,
            'our_offset': our_offset,
            'agreement': agreement if self.mpc_available else None,
            'reason': reason,
            # Statistics
            'stats': {
                'agreements': self.agreements,
                'disagreements': self.disagreements,
                'mpc_aggressive': self.mpc_more_aggressive,
                'our_aggressive': self.our_more_aggressive
            }
        }

    def get_debug_info(self) -> Dict:
        """Get debug information for monitoring"""
        return {
            'enabled': self.enabled,
            'current_offset': round(self.current_offset, 3),
            'target_offset': round(self.target_offset, 3),
            'max_offset': self.max_offset,
            'mpc_available': self.mpc_available,
            'last_mpc_offset': round(self.last_mpc_offset, 3),
            'agreements': self.agreements,
            'disagreements': self.disagreements,
            'agreement_rate': f"{100 * self.agreements / max(1, self.agreements + self.disagreements):.1f}%"
        }


# Integration notes:
# 1. CarInterface must read MPC CAN signals and populate CarState
# 2. controlsd imports and uses eop_soc_controller
# 3. pathd data is optional (None on SE, available on EOP2/Pro)
# 4. SOC runs on ALL products (universal controller)
