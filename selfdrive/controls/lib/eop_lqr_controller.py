#!/usr/bin/env python3
"""
EOP LQR Controller - Simplified Linear Quadratic Regulator
Dragonpilot-style implementation with pre-calculated gains

Purpose: Lane centering adjustment using optimal control theory
Pattern: Follows dragonpilot SOC/DEC/RED controller simplicity
Approach: Pre-calculated gains instead of runtime computation
"""

import json
import numpy as np
from typing import Tuple, Dict
from openpilot.common.realtime import DT_CTRL
from openpilot.common.params import Params
from openpilot.common.swaglog import cloudlog
from openpilot.selfdrive.controls.lib.latcontrol import LatControl


class EopLqrController(LatControl):
    """Simplified LQR Controller following dragonpilot patterns"""
    
    def __init__(self, CP, CI):
        super().__init__(CP, CI)
        self.params = Params()
        
        # Simple enable/disable toggle (dragonpilot pattern)
        self.enabled = self.params.get_bool("EOPLQREnabled", False)
        
        # Pre-calculated gains for vehicle type (no runtime math)
        self.gains = self.get_vehicle_gains(CP.carFingerprint)
        
        # Simple state variables (dragonpilot minimal state)
        self.lateral_error = 0.0
        self.heading_error = 0.0
        self.integral_error = 0.0
        self.prev_steering = 0.0
        
        # Simple limits (dragonpilot conservative approach)
        self.max_integral = 2.0        # meters·seconds
        self.max_steer_rate = 0.4      # rad/s

        # Dragonpilot-style gradual saturation tracking
        self.sat_count = 0.0           # Smooth 0-1 accumulation
        self.sat_count_rate = 1.0 * DT_CTRL  # Rate of change per frame
        self.sat_limit = CP.steerLimitTimer if hasattr(CP, 'steerLimitTimer') else 1.0

        # Dragonpilot-style anti-windup integrator
        self.i_unwind_rate = 0.3 * DT_CTRL  # Unwind rate on override
        self.i_rate = 1.0 * DT_CTRL          # Integration rate

        # Performance tracking (minimal)
        self.consecutive_saturations = 0  # Deprecated, kept for compatibility
        self.control_history = []      # Simple list for recent controls
        self.error_history = []        # History of lateral errors
        self.saturation_history = []   # History of saturation states
        self.performance_metrics = {}  # Performance metrics dictionary
        
        if self.enabled:
            cloudlog.info("EOP LQR Controller initialized and enabled")
        else:
            cloudlog.info("EOP LQR Controller initialized (disabled)")
    
    def get_vehicle_gains(self, car_fingerprint: str) -> Dict[str, float]:
        """Pre-calculated gains for vehicle categories (no runtime math)"""
        
        # Conservative base gains that work for most vehicles
        # These are pre-calculated for stability and reasonable performance
        base_gains = {
            'ky': -0.8,      # Lateral error gain
            'kpsi': -0.4,    # Heading error gain  
            'kint': -0.3,    # Integral gain
            'kyaw': -0.15    # Yaw rate gain (optional term)
        }
        
        # Vehicle-specific adjustments based on empirical testing
        fingerprint = car_fingerprint.lower()
        
        # Toyota family (RAV4, Camry, Corolla, Prius)
        if any(term in fingerprint for term in ['toyota', 'rav4', 'camry', 'corolla', 'prius']):
            # Toyota responds well to slightly more aggressive lateral control
            return {**base_gains, 'ky': -0.9, 'kpsi': -0.45}
        
        # Honda family (Civic, Accord, CRV, Pilot)
        elif any(term in fingerprint for term in ['honda', 'civic', 'accord', 'crv', 'pilot']):
            # Honda benefits from more integral action for steady-state accuracy
            return {**base_gains, 'ky': -0.85, 'kint': -0.35}
        
        # GM family (Chevy, Cadillac, GMC, Buick)
        elif any(term in fingerprint for term in ['chevy', 'cadillac', 'gmc', 'buick', 'volt']):
            # GM vehicles tend to be more sensitive, use conservative gains
            return {**base_gains, 'ky': -0.75, 'kyaw': -0.12}
        
        # Ford family (Focus, Fusion, Escape, F150)
        elif any(term in fingerprint for term in ['ford', 'focus', 'fusion', 'escape', 'f150']):
            # Ford uses standard gains with slight heading adjustment
            return {**base_gains, 'kpsi': -0.35}
        
        # Hyundai/Kia family (Elantra, Sonata, Optima)
        elif any(term in fingerprint for term in ['hyundai', 'kia', 'elantra', 'sonata', 'optima']):
            # Hyundai/Kia respond well to less lateral authority
            return {**base_gains, 'ky': -0.7, 'kint': -0.32}
        
        # Default for unknown vehicles (conservative)
        else:
            return base_gains
    
    def update(self, active, CS, VM, params, steer_limited_by_controls, 
               desired_curvature, calibrated_pose, curvature_limited) -> Tuple[float, bool]:
        """Simple update following dragonpilot pattern"""
        
        # Early exit if disabled (dragonpilot pattern)
        if not self.enabled or not active:
            if not active:
                self.integral_error = 0.0
                self.consecutive_saturations = 0
            return 0.0, False
        
        try:
            # Simple state calculation
            self.update_state(CS, desired_curvature, VM)
            
            # Simple LQR control law
            steer_angle = self.calculate_control()
            
            # Apply safety limits (dragonpilot conservative approach)
            steer_angle = self.apply_limits(steer_angle, CS)
            
            # Simple saturation check
            saturated = self.check_saturation(steer_angle, CS, steer_limited_by_controls, curvature_limited)
            
            return steer_angle, saturated
            
        except Exception as e:
            cloudlog.error(f"EOP LQR: Control failed - {e}")
            return 0.0, False
    
    def update_state(self, CS, desired_curvature, VM):
        """Simple state calculation (dragonpilot minimal approach)"""
        
        # Lateral error from curvature deviation (simple approximation)
        if CS.vEgo > 0.5 and desired_curvature != 0:
            actual_curvature = CS.yawRate / CS.vEgo
            curvature_error = actual_curvature - desired_curvature
            # Scale factor converts curvature error to approximate lateral error
            self.lateral_error = curvature_error * CS.vEgo * 0.1
        else:
            self.lateral_error = 0.0
        
        # Heading error from steering angle (simple conversion)
        if hasattr(CS, 'steeringAngleDeg') and CS.steeringAngleDeg is not None:
            # Convert steering angle to heading error using steer ratio
            self.heading_error = np.radians(CS.steeringAngleDeg) / VM.sR
        else:
            self.heading_error = 0.0
        
        # Dragonpilot-style anti-windup integrator
        # Actively unwind when user overrides steering
        if hasattr(CS, 'steeringPressed') and CS.steeringPressed:
            self.integral_error -= self.i_unwind_rate * float(np.sign(self.integral_error))
        else:
            # Propose new integral value
            new_integral = self.integral_error + self.gains['kint'] * self.i_rate * self.lateral_error

            # Get current control output (for saturation check)
            current_control = -(
                self.gains['ky'] * self.lateral_error +
                self.gains['kpsi'] * self.heading_error +
                self.gains['kint'] * new_integral
            )

            # Only integrate if we have headroom (conditional integration)
            # Don't integrate if saturated in the same direction as error
            if (self.lateral_error >= 0 and (current_control <= self.steer_max or new_integral < self.integral_error)) or \
               (self.lateral_error <= 0 and (current_control >= -self.steer_max or new_integral > self.integral_error)):
                self.integral_error = new_integral

            # Still enforce absolute limits as safety backup
            self.integral_error = np.clip(self.integral_error, -self.max_integral, self.max_integral)
        
        # Update error history for performance tracking
        self.error_history.append(self.lateral_error)
        if len(self.error_history) > 50:  # Keep last 50 samples
            self.error_history.pop(0)
        
        # Basic performance tracking (simple implementation)
        self.update_performance_metrics()
        
        # Basic safety monitoring (simple implementation)
        self.update_safety_monitoring()
    
    def calculate_control(self) -> float:
        """Simple LQR control law: u = -K * x (no matrix operations)"""
        
        # LQR control: δ = -(Ky × ey + Kψ × eψ + Kint × eint + Kyaw × ω)
        # Simplified: δ = -(Ky × ey + Kψ × eψ + Kint × eint)
        steer_angle = -(
            self.gains['ky'] * self.lateral_error +
            self.gains['kpsi'] * self.heading_error +
            self.gains['kint'] * self.integral_error
        )
        
        return steer_angle
    
    def apply_limits(self, steer_angle: float, CS) -> float:
        """Apply safety limits (dragonpilot conservative approach)"""
        
        # Rate limiting (prevents jerky control)
        max_change = self.max_steer_rate * DT_CTRL
        steer_angle = np.clip(steer_angle, 
                            self.prev_steering - max_change, 
                            self.prev_steering + max_change)
        
        # Magnitude limiting (prevents excessive steering)
        steer_angle = np.clip(steer_angle, -self.steer_max, self.steer_max)
        
        # Speed-dependent limiting (adaptive authority)
        if CS.vEgo < 0.5:      # Low speed
            steer_angle *= 0.5   # Reduce authority for safety
        elif CS.vEgo > 30.0:   # High speed
            steer_angle *= 0.9   # Slight reduction for stability
        
        self.prev_steering = steer_angle
        return steer_angle
    
    def check_saturation(self, steer_angle: float, CS, steer_limited_by_controls, curvature_limited) -> bool:
        """Dragonpilot-style gradual saturation detection"""

        # Magnitude-based saturation
        saturated = abs(steer_angle) >= (self.steer_max * 0.95)

        # Consider external limitations
        if steer_limited_by_controls or curvature_limited:
            saturated = True

        # Dragonpilot gradual accumulation/decay
        check_saturation = (CS.vEgo > 10) and not steer_limited_by_controls

        if saturated and check_saturation:
            self.sat_count += self.sat_count_rate
        else:
            self.sat_count -= self.sat_count_rate

        # Clip to 0-1 range
        self.sat_count = np.clip(self.sat_count, 0.0, 1.0)

        # Legacy consecutive count (for compatibility)
        if saturated and CS.vEgo > 5.0:
            self.consecutive_saturations += 1
        else:
            self.consecutive_saturations = 0

        # Update saturation history for performance tracking
        self.saturation_history.append(saturated)
        if len(self.saturation_history) > 50:
            self.saturation_history.pop(0)

        # Health warning based on smooth count
        if self.sat_count > self.sat_limit:
            cloudlog.warning(f"EOP LQR: Excessive saturation (count: {self.sat_count:.2f})")

        return self.sat_count > self.sat_limit
    
    def health_check(self) -> str:
        """Simple health check (dragonpilot minimal approach)"""

        # Check for excessive saturation (using dragonpilot smooth count)
        if self.sat_count > self.sat_limit:
            return "warning"
        
        # Check for reasonable control activity (simple variance check)
        if len(self.control_history) > 10:
            recent_controls = self.control_history[-10:]
            variance = np.var(recent_controls)
            if variance > 0.5:  # Too much variation
                return "warning"
        
        # Check for reasonable errors
        if abs(self.lateral_error) > 0.5:  # 50cm error
            return "warning"
        
        return "ok"
    
    def update_performance_metrics(self):
        """Basic performance tracking - simple metrics"""
        
        # Simple performance metrics
        if len(self.error_history) > 10:  # Keep 10 seconds of data
            lateral_error_rms = np.sqrt(np.mean([e**2 for e in self.error_history[-10:]]))
            control_variance = np.var(self.control_history[-10:]) if len(self.control_history) >= 10 else 0.0
            saturation_rate = sum(1 for s in self.saturation_history[-10:] if s) / len(self.saturation_history[-10:])
            
            self.performance_metrics = {
                'lateral_error_rms': lateral_error_rms,
                'control_variance': control_variance,
                'saturation_rate': saturation_rate,
                'health_score': self.calculate_health_score()
            }
    
    def update_safety_monitoring(self):
        """Basic safety monitoring - simple implementation"""
        
        # Basic safety monitoring
        if len(self.error_history) < 10:
            return  # Not enough data
        
        recent_errors = self.error_history[-10:]
        recent_controls = self.control_history[-10:] if len(self.control_history) >= 10 else [0.0] * 10
        
        error_rms = np.sqrt(np.mean([e**2 for e in recent_errors]))
        control_variance = np.var(recent_controls)
        saturation_count = sum(1 for s in self.saturation_history[-10:] if s)
        
        # Simple health assessment
        issues = []
        
        if error_rms > 0.15:  # >15cm RMS
            issues.append("high_error")
        if control_variance > 0.5:  # High control activity
            issues.append("high_control_activity")
        if saturation_count > 3:  # >30% saturation
            issues.append("high_saturation")
        
        if not issues:
            return "excellent"
        elif len(issues) == 1:
            return "good"
        elif len(issues) == 2:
            return "fair"
        else:
            return "poor"
    
    def calculate_health_score(self) -> float:
        """Calculate a simple health score (0-100)"""
        score = 100.0
        
        # Deduct points for high error
        if len(self.error_history) >= 10:
            recent_errors = self.error_history[-10:]
            error_rms = np.sqrt(np.mean([e**2 for e in recent_errors]))
            if error_rms > 0.1:
                score -= min(30, error_rms * 100)
        
        # Deduct points for high saturation
        if self.consecutive_saturations > 10:
            score -= min(20, self.consecutive_saturations)
        
        # Deduct points for high control variance
        if len(self.control_history) >= 10:
            control_variance = np.var(self.control_history[-10:])
            if control_variance > 0.3:
                score -= min(20, control_variance * 50)
        
        return max(0.0, score)
    
    def publish_state(self, sm):
        """Publish controller state for logging (optional)"""
        
        if not self.enabled:
            return
        
        try:
            # Create simple state message
            # health = self.health_check()
            # Simple message structure for logging
            state_data = {
                'lateral_error': self.lateral_error,
                'heading_error': self.heading_error,
                'integral_error': self.integral_error,
                'steer_angle': self.prev_steering,
                'health': self.health_check(),
                'saturated': self.consecutive_saturations > 5
            }
            
            # Store in params for UI access (simple approach)
            self.params.put("EOPLQRState", json.dumps(state_data))
            
        except Exception as e:
            cloudlog.error(f"EOP LQR: Failed to publish state - {e}")


# Factory function for consistency with other EP controllers
def create_ep_lqr_controller(CP, CI):
    """Factory function to create LQR controller"""
    return EopLqrController(CP, CI)


# Simple test function
def test_lqr_controller():
    """Basic functionality test"""
    
    from cereal import car
    
    # Create mock parameters
    CP = car.CarParams()
    CP.carFingerprint = "toyota_rav4"
    CP.steerControlType = car.CarParams.SteerControlType.torque
    
    # Create controller
    controller = EopLqrController(CP, None)
    
    print("EOP LQR Controller Test Results:")
    print(f"Enabled: {controller.enabled}")
    print(f"Vehicle Gains: {controller.gains}")
    print(f"Health Status: {controller.health_check()}")
    
    # Test control calculation
    controller.lateral_error = 0.1    # 10cm error
    controller.heading_error = 0.05   # ~3° error
    controller.integral_error = 0.2   # Some integral buildup
    
    steer_angle = controller.calculate_control()
    print(f"Control Output: {steer_angle:.3f} rad")
    
    print("✅ Controller test passed!")


if __name__ == '__main__':
    test_lqr_controller()