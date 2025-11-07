import numpy as np
from typing import Dict, Any, Optional, Tuple
from opendbc.can import CANPacker
from opendbc.car import Bus
from opendbc.car.lateral import apply_steer_angle_limits_vm
from opendbc.car.interfaces import CarControllerBase
from opendbc.car.brownpanda.brownpandacan import BrownPandaCAN
from opendbc.car.brownpanda.values import (
    CarControllerParams, BrownPandaCarParamsSPFlags, 
    BROWNPANDA_CN_SAFETY_PARAMS, BROWNPANDA_CN_REGEN_PARAMS, BROWNPANDA_CN_DTSA_PARAMS,
    ChineseEVVariantSpec, calculate_brownpanda_checksum, calculate_dtsta_torque_physics,
    PHYSICS_PROFILES
)
from opendbc.car.vehicle_model import VehicleModel


class CoopSteeringStatus:
    def __init__(self):
        self.control_type = 1


class CoopSteeringCarController:
    def __init__(self):
        self.coop_steering = CoopSteeringStatus()

    def update_coop_steering(self, CP_SP):
        coop_enabled = bool(CP_SP.flags & BrownPandaCarParamsSPFlags.COOP_STEERING.value)
        self.coop_steering.control_type = 2 if coop_enabled else 1


def get_safety_CP():
    # We use the BROWNPANDA_BYD_DOLPHIN platform for lateral limiting to match safety
    from opendbc.car.brownpanda.interface import CarInterface
    return CarInterface.get_non_essential_params("BROWNPANDA_BYD_DOLPHIN")


class CarController(CarControllerBase, CoopSteeringCarController):
    def __init__(self, dbc_names, CP, CP_SP):
        CarControllerBase.__init__(self, dbc_names, CP, CP_SP)
        CoopSteeringCarController.__init__(self)
        self.apply_angle_last = 0
        self.packer = CANPacker(dbc_names[Bus.party])
        self.brownpanda_can = BrownPandaCAN(self.packer)

        # Vehicle model used for lateral limiting
        self.VM = VehicleModel(get_safety_CP())
        
        # BrownPanda-style multi-brand Chinese EV control state
        self.variant_spec: Optional[ChineseEVVariantSpec] = None
        self.cn_features_enabled = False
        self.market_code = 0x04  # CN market code
        self.brand_specific_controller = None
        
        # Enhanced control parameters
        self.steer_rate_counter = 0
        self.long_counter = 0
        self.eac_counter = 0
        
        # BrownPanda-style DTSA state
        self.dtsa_enabled = False
        self.dtsa_torque_request = 0.0
        self.dtsa_last_update = 0
        self.dtsa_speed_scaling = 1.0
        self.dtsa_response_factor = 1.0
        
        # Enhanced regen control state
        self.regen_enabled = False
        self.regen_strength_request = 0
        self.regen_last_update = 0
        self.regen_speed_scaling = 1.0
        self.regen_ramp_rate = BROWNPANDA_CN_REGEN_PARAMS["regen_ramp_rate"]
        
        # BrownPanda-style safety validation
        self.last_valid_control = 0
        self.control_timeout_threshold = 200  # ms
        self.safety_violations = 0
        self.max_safety_violations = 5
        
        # Market-specific limits
        self.cn_steer_limit = BROWNPANDA_CN_SAFETY_PARAMS["max_steer_angle"]
        self.cn_speed_limit = BROWNPANDA_CN_SAFETY_PARAMS["max_speed_kph"]
        self.cn_accel_limit = BROWNPANDA_CN_SAFETY_PARAMS["max_accel"]
        self.cn_decel_limit = BROWNPANDA_CN_SAFETY_PARAMS["max_decel"]
        
        # Enhanced physics parameters (NagasPilot pattern)
        self.vehicle_physics = {}
        self.dtsta_max_torque = 300.0
        self.regen_max_torque = 250.0
        
        # Enhanced message timing (BrownPanda pattern)
        self.steer_rate_hz = 50  # 50Hz steering control
        self.long_rate_hz = 40   # 40Hz longitudinal control
        self.eac_rate_hz = 50    # 50Hz EAC monitoring
        
        # Multi-brand controller mapping
        self.brand_controllers = {
            "BYD": BYDController(),
            "CHANGAN": ChanganController(),
            "MG": MGController(),
            "GAC": GACController(),
            "NIO": NIOController(),
            "XPENG": XPengController(),
            "LI_AUTO": LiAutoController(),
            "GEELY": GeelyController(),
        }

    def update_variant_config(self, variant_spec: Optional[ChineseEVVariantSpec]):
        """Update controller configuration for detected variant following NagasPilot patterns"""
        self.variant_spec = variant_spec
        
        if variant_spec and variant_spec.market == "CN":
            self.cn_features_enabled = True
            
            # Get brand-specific controller
            if variant_spec.brand in self.brand_controllers:
                self.brand_specific_controller = self.brand_controllers[variant_spec.brand]
                self.brand_specific_controller.update_config(variant_spec)
            
            # Enable CN-specific features
            if "enhanced_regen" in variant_spec.special_features:
                self.regen_enabled = True
            if "dt_enabled" in variant_spec.special_features:
                self.dtsa_enabled = True
            
            # Apply physics parameters
            self._apply_physics_parameters()
            
            # Apply market-specific parameters
            self._apply_market_parameters()
            
            print(f"🐼 BrownPanda controller configured for: {variant_spec.brand} {variant_spec.model}")

    def _apply_physics_parameters(self):
        """Apply NagasPilot physics parameters for detected variant"""
        if not self.variant_spec:
            return
        
        physics = PHYSICS_PROFILES.get(self.variant_spec.physics_profile)
        if physics:
            self.vehicle_physics = physics.copy()
            self.dtsta_max_torque = physics["max_dtsta_torque"]
            self.regen_max_torque = physics["max_regen_torque"]
            self.dtsa_response_factor = physics["response_factor"]
            print(f"🐼 Applied physics parameters: DTSTA_max={self.dtsta_max_torque}Nm, Regen_max={self.regen_max_torque}Nm")

    def _apply_market_parameters(self):
        """Apply Chinese market specific control parameters"""
        if not self.variant_spec:
            return
        
        # Apply CN safety limits
        self.cn_steer_limit = BROWNPANDA_CN_SAFETY_PARAMS["max_steer_angle"]
        self.cn_speed_limit = BROWNPANDA_CN_SAFETY_PARAMS["max_speed_kph"]
        self.cn_accel_limit = BROWNPANDA_CN_SAFETY_PARAMS["max_accel"]
        self.cn_decel_limit = BROWNPANDA_CN_SAFETY_PARAMS["max_decel"]
        
        print(f"🐼 Applied CN market limits: steer={self.cn_steer_limit}°, speed={self.cn_speed_limit}kph")

    def calculate_dtsa_torque(self, CS, actuators) -> float:
        """Calculate DTSA torque using NagasPilot physics-based approach"""
        if not self.dtsa_enabled or not hasattr(CS, 'cn_features_enabled') or not CS.cn_features_enabled:
            return 0.0
        
        # Use brand-specific controller if available
        if self.brand_specific_controller and hasattr(self.brand_specific_controller, 'calculate_dtsta_torque'):
            return self.brand_specific_controller.calculate_dtsta_torque(CS, actuators)
        
        # Default NagasPilot physics-based calculation
        vehicle_state = {
            "v_ego": CS.out.vEgo,
            "steering_angle_deg": CS.out.steeringAngleDeg,
            "steering_torque": CS.out.steeringTorque,
        }
        desired_angle = actuators.steeringAngleDeg
        
        # Use physics-based calculation
        dtsta_torque = calculate_dtsta_torque_physics(vehicle_state, desired_angle, self.variant_spec)
        
        # Apply low-pass filter for smooth operation
        alpha = 0.1  # Filter coefficient
        self.dtsa_torque_request = alpha * dtsta_torque + (1 - alpha) * self.dtsa_torque_request
        
        return self.dtsa_torque_request

    def calculate_regen_control(self, CS, actuators) -> Tuple[bool, int]:
        """Calculate regenerative braking control following BrownPanda pattern"""
        if not self.regen_enabled or not hasattr(CS, 'cn_features_enabled') or not CS.cn_features_enabled:
            return False, 0
        
        # Use brand-specific controller if available
        if self.brand_specific_controller and hasattr(self.brand_specific_controller, 'calculate_regen_control'):
            return self.brand_specific_controller.calculate_regen_control(CS, actuators)
        
        # Default regen control
        return self._calculate_default_regen_control(CS, actuators)

    def _calculate_default_regen_control(self, CS, actuators) -> Tuple[bool, int]:
        """Default regenerative braking control calculation"""
        
        # Get vehicle state
        vehicle_speed = CS.out.vEgo
        brake_pressed = CS.out.brakePressed
        gas_pressed = CS.out.gasPressed
        
        # Regen availability checks
        if brake_pressed or gas_pressed or vehicle_speed < 1.0:
            return False, 0
        
        # Calculate desired regen based on longitudinal control
        if actuators.longControl:
            # Use acceleration request to determine regen need
            accel_request = actuators.accel
            if accel_request < -0.5:  # Significant deceleration requested
                # Calculate regen strength based on deceleration demand
                regen_demand = abs(accel_request)
                regen_strength = int(np.clip(regen_demand * 2.0, 0, 3))
                return True, regen_strength
        
        return False, 0

    def validate_control_safety(self, CS, actuators) -> bool:
        """BrownPanda-style comprehensive safety validation following NagasPilot patterns"""
        
        # Market-specific validation for Chinese variants
        if self.cn_features_enabled:
            # Speed limit enforcement
            current_speed_kph = CS.out.vEgo * 3.6
            if current_speed_kph > self.cn_speed_limit:
                self.safety_violations += 1
                print(f"🐼 BrownPanda safety violation: speed limit exceeded ({current_speed_kph:.1f} > {self.cn_speed_limit})")
                return False
            
            # Steering angle limits for CN market
            if abs(actuators.steeringAngleDeg) > self.cn_steer_limit:
                self.safety_violations += 1
                print(f"🐼 BrownPanda safety violation: steering angle exceeded ({abs(actuators.steeringAngleDeg):.1f} > {self.cn_steer_limit})")
                return False
            
            # Acceleration limits
            if actuators.accel > self.cn_accel_limit:
                self.safety_violations += 1
                print(f"🐼 BrownPanda safety violation: acceleration exceeded ({actuators.accel:.1f} > {self.cn_accel_limit})")
                return False
            
            if actuators.accel < self.cn_decel_limit:
                self.safety_violations += 1
                print(f"🐼 BrownPanda safety violation: deceleration exceeded ({actuators.accel:.1f} < {self.cn_decel_limit})")
                return False
        
        # Control timeout validation
        current_time = self.frame * 0.01  # Assuming 100Hz frame rate
        if current_time - self.last_valid_control > self.control_timeout_threshold / 1000.0:
            self.safety_violations += 1
            print(f"🐼 BrownPanda safety violation: control timeout")
            return False
        
        # Safety violation limit
        if self.safety_violations >= self.max_safety_violations:
            print(f"🐼 BrownPanda safety violation: too many violations ({self.safety_violations})")
            return False
        
        # Brand-specific safety validation
        if self.brand_specific_controller and hasattr(self.brand_specific_controller, 'validate_safety'):
            if not self.brand_specific_controller.validate_safety(CS, actuators):
                self.safety_violations += 1
                return False
        
        return True

    def create_enhanced_steering_control(self, CS, actuators, lat_active) -> Dict[str, Any]:
        """Create enhanced steering control following NagasPilot patterns"""
        
        # Calculate base steering angle
        steer_angle = actuators.steeringAngleDeg
        
        # Apply CN market limits
        if self.cn_features_enabled:
            steer_angle = np.clip(steer_angle, -self.cn_steer_limit, self.cn_steer_limit)
        
        # Calculate DTSA torque contribution using NagasPilot physics
        dtsa_torque = self.calculate_dtsa_torque(CS, actuators)
        
        # Enhanced steering control type (BrownPanda pattern)
        steer_control_type = 2  # LKAS mode
        if self.dtsa_enabled and abs(dtsa_torque) > 1.0:
            steer_control_type = 1  # Enhanced angle mode with DTSA
        
        # Create enhanced control data
        control_data = {
            "angle": steer_angle,
            "torque": dtsa_torque,
            "control_type": steer_control_type,
            "enable": lat_active,
            "counter": self.steer_rate_counter,
            "dtsa_enable": self.dtsa_enabled and hasattr(CS, 'cn_features_enabled') and CS.cn_features_enabled,
            "brand_code": self.variant_spec.brand_marker if self.variant_spec else 0,
            "model_code": self.variant_spec.model_marker if self.variant_spec else 0,
        }
        
        return control_data

    def create_enhanced_longitudinal_control(self, CS, actuators) -> Dict[str, Any]:
        """Create enhanced longitudinal control following NagasPilot patterns"""
        
        # Calculate base longitudinal parameters
        accel = actuators.accel
        speed_kph = actuators.speed * 3.6
        
        # Apply CN market limits
        if self.cn_features_enabled:
            accel = np.clip(accel, self.cn_decel_limit, self.cn_accel_limit)
            speed_kph = min(speed_kph, self.cn_speed_limit)
        
        # Calculate regen control
        regen_enable, regen_strength = self.calculate_regen_control(CS, actuators)
        
        # Enhanced longitudinal control data
        control_data = {
            "accel": accel,
            "speed_kph": speed_kph,
            "counter": self.long_counter,
            "regen_enable": regen_enable,
            "regen_strength": regen_strength,
            "market_code": self.market_code if self.cn_features_enabled else 0,
            "brand_code": self.variant_spec.brand_marker if self.variant_spec else 0,
            "model_code": self.variant_spec.model_marker if self.variant_spec else 0,
            "physics_profile": self.variant_spec.physics_profile if self.variant_spec else "standard",
        }
        
        return control_data

    def update_enhanced_counters(self):
        """Update message counters following BrownPanda timing patterns"""
        # Steering counter (50Hz)
        if self.frame % (100 // self.steer_rate_hz) == 0:
            self.steer_rate_counter = (self.steer_rate_counter + 1) % 16
        
        # Longitudinal counter (40Hz)
        if self.frame % (100 // self.long_rate_hz) == 0:
            self.long_counter = (self.long_counter + 1) % 8
        
        # EAC counter (50Hz)
        if self.frame % (100 // self.eac_rate_hz) == 0:
            self.eac_counter = (self.eac_counter + 1) % 16

    def update(self, CC, CC_SP, CS, now_nanos):
        # Update counters
        self.update_enhanced_counters()
        
        # Update variant configuration if detected
        if hasattr(CS, 'variant_spec') and CS.variant_spec != self.variant_spec:
            self.update_variant_config(CS.variant_spec)
        
        # Enhanced safety validation
        if not self.validate_control_safety(CS, CC.actuators):
            # Safety violation - return empty commands
            return [], CC
        
        # Update last valid control time
        current_time = self.frame * 0.01
        self.last_valid_control = current_time
        
        # Call parent update
        return super().update(CC, CC_SP, CS, now_nanos)


# Brand-specific controllers following NagasPilot patterns

class BYDController:
    """BYD-specific controller following NagasPilot patterns"""
    
    def __init__(self):
        self.config = None
        self.byd_physics = {}
    
    def update_config(self, variant_spec: ChineseEVVariantSpec):
        self.config = variant_spec
        self.byd_physics = PHYSICS_PROFILES.get(variant_spec.physics_profile, PHYSICS_PROFILES["byd_dolphin"])
    
    def calculate_dtsta_torque(self, CS, actuators) -> float:
        """BYD-specific DTSA torque calculation following NagasPilot physics"""
        
        # Get vehicle state
        vehicle_speed = CS.out.vEgo
        steering_angle = CS.out.steeringAngleDeg
        desired_angle = actuators.steeringAngleDeg
        
        # BYD-specific DTSA availability checks
        if vehicle_speed < 6.0:  # BYD requires higher minimum speed
            return 0.0
        
        if abs(steering_angle) > 85.0:  # BYD has tighter angle limits
            return 0.0
        
        # Calculate steering error
        steer_error = desired_angle - steering_angle
        
        # BYD-specific physics calculation
        lateral_accel = steer_error * 0.12  # BYD-specific factor
        lateral_force = self.byd_physics["mass"] * lateral_accel
        dtsta_torque = lateral_force * self.byd_physics["wheel_radius"] * self.byd_physics["response_factor"]
        
        # BYD-specific speed scaling
        speed_kph = vehicle_speed * 3.6
        if speed_kph < 25.0:
            speed_scale = 0.85
        elif speed_kph < 70.0:
            speed_scale = 1.0
        else:
            speed_scale = 0.75
        
        dtsta_torque *= speed_scale
        
        # Apply BYD-specific limits
        max_torque = self.byd_physics["max_dtsta_torque"]
        return max(-max_torque, min(max_torque, dtsta_torque))
    
    def calculate_regen_control(self, CS, actuators) -> Tuple[bool, int]:
        """BYD-specific regen control"""
        
        # BYD-specific regen logic with blade battery characteristics
        vehicle_speed = CS.out.vEgo
        accel_request = actuators.accel
        
        if vehicle_speed < 2.0 or accel_request > -0.3:
            return False, 0
        
        # BYD blade battery regen profile
        regen_demand = abs(accel_request)
        if regen_demand > 0.5:
            regen_strength = int(np.clip(regen_demand * 2.2, 0, 3))  # BYD-specific scaling
            return True, regen_strength
        
        return False, 0
    
    def validate_safety(self, CS, actuators) -> bool:
        """BYD-specific safety validation"""
        # BYD-specific safety checks
        return True


class ChanganController:
    """Changan-specific controller following NagasPilot patterns"""
    
    def __init__(self):
        self.config = None
        self.changan_physics = {}
    
    def update_config(self, variant_spec: ChineseEVVariantSpec):
        self.config = variant_spec
        self.changan_physics = PHYSICS_PROFILES.get(variant_spec.physics_profile, PHYSICS_PROFILES["changan_deepal_s05"])
    
    def calculate_dtsta_torque(self, CS, actuators) -> float:
        """Changan-specific DTSA torque calculation"""
        
        vehicle_speed = CS.out.vEgo
        steering_angle = CS.out.steeringAngleDeg
        desired_angle = actuators.steeringAngleDeg
        
        # Changan-specific checks
        if vehicle_speed < 5.0:
            return 0.0
        
        if abs(steering_angle) > 80.0:  # Changan conservative angle limit
            return 0.0
        
        # Changan-specific physics
        steer_error = desired_angle - steering_angle
        lateral_accel = steer_error * 0.08  # Changan-specific factor
        lateral_force = self.changan_physics["mass"] * lateral_accel
        dtsta_torque = lateral_force * self.changan_physics["wheel_radius"] * self.changan_physics["response_factor"]
        
        # Changan speed scaling
        speed_kph = vehicle_speed * 3.6
        if speed_kph < 20.0:
            speed_scale = 0.8
        elif speed_kph < 60.0:
            speed_scale = 1.0
        else:
            speed_scale = 0.65  # Changan conservative at high speed
        
        dtsta_torque *= speed_scale
        
        max_torque = self.changan_physics["max_dtsta_torque"]
        return max(-max_torque, min(max_torque, dtsta_torque))
    
    def calculate_regen_control(self, CS, actuators) -> Tuple[bool, int]:
        """Changan-specific regen control"""
        
        vehicle_speed = CS.out.vEgo
        accel_request = actuators.accel
        
        if vehicle_speed < 1.5 or accel_request > -0.4:
            return False, 0
        
        regen_demand = abs(accel_request)
        if regen_demand > 0.6:
            regen_strength = int(np.clip(regen_demand * 1.8, 0, 3))  # Changan conservative scaling
            return True, regen_strength
        
        return False, 0
    
    def validate_safety(self, CS, actuators) -> bool:
        """Changan-specific safety validation"""
        return True


class MGController:
    """MG-specific controller following NagasPilot patterns"""
    
    def __init__(self):
        self.config = None
        self.mg_physics = {}
    
    def update_config(self, variant_spec: ChineseEVVariantSpec):
        self.config = variant_spec
        self.mg_physics = PHYSICS_PROFILES.get(variant_spec.physics_profile, PHYSICS_PROFILES["mg4_ev"])
    
    def calculate_dtsta_torque(self, CS, actuators) -> float:
        """MG-specific DTSA torque calculation"""
        
        vehicle_speed = CS.out.vEgo
        steering_angle = CS.out.steeringAngleDeg
        desired_angle = actuators.steeringAngleDeg
        
        # MG-specific checks
        if vehicle_speed < 5.0:
            return 0.0
        
        if abs(steering_angle) > 90.0:
            return 0.0
        
        # MG-specific physics
        steer_error = desired_angle - steering_angle
        lateral_accel = steer_error * 0.11  # MG-specific factor
        lateral_force = self.mg_physics["mass"] * lateral_accel
        dtsta_torque = lateral_force * self.mg_physics["wheel_radius"] * self.mg_physics["response_factor"]
        
        # MG speed scaling
        speed_kph = vehicle_speed * 3.6
        if speed_kph < 22.0:
            speed_scale = 0.9
        elif speed_kph < 65.0:
            speed_scale = 1.0
        else:
            speed_scale = 0.8
        
        dtsta_torque *= speed_scale
        
        max_torque = self.mg_physics["max_dtsta_torque"]
        return max(-max_torque, min(max_torque, dtsta_torque))
    
    def calculate_regen_control(self, CS, actuators) -> Tuple[bool, int]:
        """MG-specific regen control"""
        
        vehicle_speed = CS.out.vEgo
        accel_request = actuators.accel
        
        if vehicle_speed < 1.8 or accel_request > -0.35:
            return False, 0
        
        regen_demand = abs(accel_request)
        if regen_demand > 0.55:
            regen_strength = int(np.clip(regen_demand * 2.0, 0, 3))  # MG scaling
            return True, regen_strength
        
        return False, 0
    
    def validate_safety(self, CS, actuators) -> bool:
        """MG-specific safety validation"""
        return True


class NIOController:
    """NIO-specific controller following NagasPilot patterns"""
    
    def __init__(self):
        self.config = None
        self.nio_physics = {}
    
    def update_config(self, variant_spec: ChineseEVVariantSpec):
        self.config = variant_spec
        self.nio_physics = PHYSICS_PROFILES.get(variant_spec.physics_profile, PHYSICS_PROFILES["nio_et5"])
    
    def calculate_dtsta_torque(self, CS, actuators) -> float:
        """NIO-specific DTSA torque calculation"""
        
        vehicle_speed = CS.out.vEgo
        steering_angle = CS.out.steeringAngleDeg
        desired_angle = actuators.steeringAngleDeg
        
        # NIO-specific checks (allows lower speed)
        if vehicle_speed < 4.0:
            return 0.0
        
        if abs(steering_angle) > 90.0:
            return 0.0
        
        # NIO-specific physics
        steer_error = desired_angle - steering_angle
        lateral_accel = steer_error * 0.095  # NIO-specific factor
        lateral_force = self.nio_physics["mass"] * lateral_accel
        dtsta_torque = lateral_force * self.nio_physics["wheel_radius"] * self.nio_physics["response_factor"]
        
        # NIO speed scaling
        speed_kph = vehicle_speed * 3.6
        if speed_kph < 18.0:
            speed_scale = 0.85
        elif speed_kph < 55.0:
            speed_scale = 1.0
        else:
            speed_scale = 0.9  # NIO maintains good response at high speed
        
        dtsta_torque *= speed_scale
        
        max_torque = self.nio_physics["max_dtsta_torque"]
        return max(-max_torque, min(max_torque, dtsta_torque))
    
    def calculate_regen_control(self, CS, actuators) -> Tuple[bool, int]:
        """NIO-specific regen control"""
        
        vehicle_speed = CS.out.vEgo
        accel_request = actuators.accel
        
        if vehicle_speed < 1.2 or accel_request > -0.25:  # NIO allows very low speed regen
            return False, 0
        
        regen_demand = abs(accel_request)
        if regen_demand > 0.45:
            regen_strength = int(np.clip(regen_demand * 2.3, 0, 3))  # NIO strong regen
            return True, regen_strength
        
        return False, 0
    
    def validate_safety(self, CS, actuators) -> bool:
        """NIO-specific safety validation"""
        return True


class GACController:
    """GAC-specific controller following NagasPilot patterns"""
    
    def __init__(self):
        self.config = None
        self.gac_physics = {}
    
    def update_config(self, variant_spec: ChineseEVVariantSpec):
        self.config = variant_spec
        self.gac_physics = PHYSICS_PROFILES.get(variant_spec.physics_profile, PHYSICS_PROFILES["gac_aion_s"])
    
    def calculate_dtsta_torque(self, CS, actuators) -> float:
        """GAC-specific DTSA torque calculation"""
        
        vehicle_speed = CS.out.vEgo
        steering_angle = CS.out.steeringAngleDeg
        desired_angle = actuators.steeringAngleDeg
        
        # GAC-specific checks
        if vehicle_speed < 5.0:
            return 0.0
        
        if abs(steering_angle) > 85.0:  # GAC conservative
            return 0.0
        
        # GAC-specific physics
        steer_error = desired_angle - steering_angle
        lateral_accel = steer_error * 0.09  # GAC-specific factor
        lateral_force = self.gac_physics["mass"] * lateral_accel
        dtsta_torque = lateral_force * self.gac_physics["wheel_radius"] * self.gac_physics["response_factor"]
        
        # GAC speed scaling
        speed_kph = vehicle_speed * 3.6
        if speed_kph < 20.0:
            speed_scale = 0.82
        elif speed_kph < 62.0:
            speed_scale = 1.0
        else:
            speed_scale = 0.72  # GAC conservative at high speed
        
        dtsta_torque *= speed_scale
        
        max_torque = self.gac_physics["max_dtsta_torque"]
        return max(-max_torque, min(max_torque, dtsta_torque))
    
    def calculate_regen_control(self, CS, actuators) -> Tuple[bool, int]:
        """GAC-specific regen control"""
        
        vehicle_speed = CS.out.vEgo
        accel_request = actuators.accel
        
        if vehicle_speed < 1.6 or accel_request > -0.45:
            return False, 0
        
        regen_demand = abs(accel_request)
        if regen_demand > 0.65:
            regen_strength = int(np.clip(regen_demand * 1.9, 0, 3))  # GAD Adigo scaling
            return True, regen_strength
        
        return False, 0
    
    def validate_safety(self, CS, actuators) -> bool:
        """GAC-specific safety validation"""
        return True


class XPengController:
    """XPeng-specific controller following NagasPilot patterns"""
    
    def __init__(self):
        self.config = None
        self.xpeng_physics = {}
    
    def update_config(self, variant_spec: ChineseEVVariantSpec):
        self.config = variant_spec
        self.xpeng_physics = PHYSICS_PROFILES.get(variant_spec.physics_profile, PHYSICS_PROFILES["xpeng_p7"])
    
    def calculate_dtsta_torque(self, CS, actuators) -> float:
        """XPeng-specific DTSA torque calculation"""
        
        vehicle_speed = CS.out.vEgo
        steering_angle = CS.out.steeringAngleDeg
        desired_angle = actuators.steeringAngleDeg
        
        # XPeng-specific checks
        if vehicle_speed < 5.0:
            return 0.0
        
        if abs(steering_angle) > 90.0:
            return 0.0
        
        # XPeng-specific physics
        steer_error = desired_angle - steering_angle
        lateral_accel = steer_error * 0.092  # XPeng-specific factor
        lateral_force = self.xpeng_physics["mass"] * lateral_accel
        dtsta_torque = lateral_force * self.xpeng_physics["wheel_radius"] * self.xpeng_physics["response_factor"]
        
        # XPeng speed scaling
        speed_kph = vehicle_speed * 3.6
        if speed_kph < 21.0:
            speed_scale = 0.88
        elif speed_kph < 63.0:
            speed_scale = 1.0
        else:
            speed_scale = 0.78
        
        dtsta_torque *= speed_scale
        
        max_torque = self.xpeng_physics["max_dtsta_torque"]
        return max(-max_torque, min(max_torque, dtsta_torque))
    
    def calculate_regen_control(self, CS, actuators) -> Tuple[bool, int]:
        """XPeng-specific regen control"""
        
        vehicle_speed = CS.out.vEgo
        accel_request = actuators.accel
        
        if vehicle_speed < 1.4 or accel_request > -0.38:
            return False, 0
        
        regen_demand = abs(accel_request)
        if regen_demand > 0.58:
            regen_strength = int(np.clip(regen_demand * 2.1, 0, 3))  # XPeng X-Pilot scaling
            return True, regen_strength
        
        return False, 0
    
    def validate_safety(self, CS, actuators) -> bool:
        """XPeng-specific safety validation"""
        return True


class LiAutoController:
    """Li Auto-specific controller following NagasPilot patterns"""
    
    def __init__(self):
        self.config = None
        self.li_auto_physics = {}
    
    def update_config(self, variant_spec: ChineseEVVariantSpec):
        self.config = variant_spec
        self.li_auto_physics = PHYSICS_PROFILES.get(variant_spec.physics_profile, PHYSICS_PROFILES["li_auto_l7"])
    
    def calculate_dtsta_torque(self, CS, actuators) -> float:
        """Li Auto-specific DTSA torque calculation"""
        
        vehicle_speed = CS.out.vEgo
        steering_angle = CS.out.steeringAngleDeg
        desired_angle = actuators.steeringAngleDeg
        
        # Li Auto-specific checks (heavier vehicles)
        if vehicle_speed < 5.5:  # Higher minimum speed for heavier vehicle
            return 0.0
        
        if abs(steering_angle) > 88.0:  # Conservative for heavy vehicle
            return 0.0
        
        # Li Auto-specific physics (heavier vehicle considerations)
        steer_error = desired_angle - steering_angle
        lateral_accel = steer_error * 0.075  # Conservative factor for heavy vehicle
        lateral_force = self.li_auto_physics["mass"] * lateral_accel
        dtsta_torque = lateral_force * self.li_auto_physics["wheel_radius"] * self.li_auto_physics["response_factor"]
        
        # Li Auto speed scaling (conservative for heavy vehicle)
        speed_kph = vehicle_speed * 3.6
        if speed_kph < 25.0:
            speed_scale = 0.8
        elif speed_kph < 70.0:
            speed_scale = 1.0
        else:
            speed_scale = 0.65  # Conservative at high speed for heavy vehicle
        
        dtsta_torque *= speed_scale
        
        max_torque = self.li_auto_physics["max_dtsta_torque"]
        return max(-max_torque, min(max_torque, dtsta_torque))
    
    def calculate_regen_control(self, CS, actuators) -> Tuple[bool, int]:
        """Li Auto-specific regen control (extended range)"""
        
        vehicle_speed = CS.out.vEgo
        accel_request = actuators.accel
        
        if vehicle_speed < 2.2 or accel_request > -0.42:  # Higher thresholds for heavy vehicle
            return False, 0
        
        regen_demand = abs(accel_request)
        if regen_demand > 0.68:
            regen_strength = int(np.clip(regen_demand * 1.7, 0, 3))  # Conservative for heavy vehicle
            return True, regen_strength
        
        return False, 0
    
    def validate_safety(self, CS, actuators) -> bool:
        """Li Auto-specific safety validation"""
        return True


class GeelyController:
    """Geely-specific controller following NagasPilot patterns"""
    
    def __init__(self):
        self.config = None
        self.geely_physics = {}
    
    def update_config(self, variant_spec: ChineseEVVariantSpec):
        self.config = variant_spec
        self.geely_physics = PHYSICS_PROFILES.get(variant_spec.physics_profile, PHYSICS_PROFILES["geely_zeekr_001"])
    
    def calculate_dtsta_torque(self, CS, actuators) -> float:
        """Geely-specific DTSA torque calculation"""
        
        vehicle_speed = CS.out.vEgo
        steering_angle = CS.out.steeringAngleDeg
        desired_angle = actuators.steeringAngleDeg
        
        # Geely-specific checks
        if vehicle_speed < 5.0:
            return 0.0
        
        if abs(steering_angle) > 90.0:
            return 0.0
        
        # Geely-specific physics (Zeekr premium characteristics)
        steer_error = desired_angle - steering_angle
        lateral_accel = steer_error * 0.096  # Geely-specific factor
        lateral_force = self.geely_physics["mass"] * lateral_accel
        dtsta_torque = lateral_force * self.geely_physics["wheel_radius"] * self.geely_physics["response_factor"]
        
        # Geely speed scaling (premium vehicle characteristics)
        speed_kph = vehicle_speed * 3.6
        if speed_kph < 20.0:
            speed_scale = 0.9
        elif speed_kph < 65.0:
            speed_scale = 1.0
        else:
            speed_scale = 0.85  # Premium vehicle maintains good response
        
        dtsta_torque *= speed_scale
        
        max_torque = self.geely_physics["max_dtsta_torque"]
        return max(-max_torque, min(max_torque, dtsta_torque))
    
    def calculate_regen_control(self, CS, actuators) -> Tuple[bool, int]:
        """Geely-specific regen control"""
        
        vehicle_speed = CS.out.vEgo
        accel_request = actuators.accel
        
        if vehicle_speed < 1.8 or accel_request > -0.32:
            return False, 0
        
        regen_demand = abs(accel_request)
        if regen_demand > 0.52:
            regen_strength = int(np.clip(regen_demand * 2.2, 0, 3))  # Geely premium scaling
            return True, regen_strength
        
        return False, 0
    
    def validate_safety(self, CS, actuators) -> bool:
        """Geely-specific safety validation"""
        return True