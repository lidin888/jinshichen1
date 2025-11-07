import numpy as np
from typing import Dict, Any, Optional, Tuple
from opendbc.can import CANPacker
from opendbc.car import Bus
from opendbc.car.lateral import apply_steer_angle_limits_vm
from opendbc.car.interfaces import CarControllerBase
from opendbc.car.tesla.teslacan import TeslaCAN
from opendbc.car.tesla.values import (
    CarControllerParams, TeslaCarParamsSPFlags, 
    TESLA_CN_SAFETY_PARAMS, TESLA_CN_REGEN_PARAMS,
    TeslaCNVariantSpec, calculate_tesla_checksum
)
from opendbc.car.vehicle_model import VehicleModel


class CoopSteeringStatus:
  def __init__(self):
    self.control_type = 1


class CoopSteeringCarController:
  def __init__(self):
    self.coop_steering = CoopSteeringStatus()

  def update_coop_steering(self, CP_SP):
    coop_enabled = bool(CP_SP.flags & TeslaCarParamsSPFlags.COOP_STEERING.value)
    self.coop_steering.control_type = 2 if coop_enabled else 1


def get_safety_CP():
  # We use the TESLA_MODEL_Y platform for lateral limiting to match safety
  # A Model 3 at 40 m/s using the Model Y limits sees a <0.3% difference in max angle (from curvature factor)
  from opendbc.car.tesla.interface import CarInterface
  return CarInterface.get_non_essential_params("TESLA_MODEL_Y")


class CarController(CarControllerBase, CoopSteeringCarController):
  def __init__(self, dbc_names, CP, CP_SP):
    CarControllerBase.__init__(self, dbc_names, CP, CP_SP)
    CoopSteeringCarController.__init__(self)
    self.apply_angle_last = 0
    self.packer = CANPacker(dbc_names[Bus.party])
    self.tesla_can = TeslaCAN(self.packer)

    # Vehicle model used for lateral limiting
    self.VM = VehicleModel(get_safety_CP())
    
    # BrownPanda-style control state
    self.variant_spec: Optional[TeslaCNVariantSpec] = None
    self.cn_features_enabled = False
    self.market_code = 0x04  # CN market code
    
    # Enhanced control parameters
    self.steer_rate_counter = 0
    self.long_counter = 0
    self.eac_counter = 0
    
    # BrownPanda-style DTSA state
    self.dtsa_enabled = False
    self.dtsa_torque_request = 0.0
    self.dtsa_last_update = 0
    self.dtsa_speed_scaling = 1.0
    
    # Enhanced regen control state
    self.regen_enabled = False
    self.regen_strength_request = 0
    self.regen_last_update = 0
    self.regen_speed_scaling = 1.0
    
    # BrownPanda-style safety validation
    self.last_valid_control = 0
    self.control_timeout_threshold = 200  # ms
    self.safety_violations = 0
    self.max_safety_violations = 5
    
    # Market-specific limits
    self.cn_steer_limit = TESLA_CN_SAFETY_PARAMS["max_steer_angle"]
    self.cn_speed_limit = TESLA_CN_SAFETY_PARAMS["max_speed_kph"]
    self.cn_accel_limit = TESLA_CN_SAFETY_PARAMS["max_accel"]
    self.cn_decel_limit = TESLA_CN_SAFETY_PARAMS["max_decel"]
    
    # Enhanced message timing (BrownPanda pattern)
    self.steer_rate_hz = 50  # 50Hz steering control
    self.long_rate_hz = 40   # 40Hz longitudinal control
    self.eac_rate_hz = 50    # 50Hz EAC monitoring

  def update_variant_config(self, variant_spec: Optional[TeslaCNVariantSpec]):
    """Update controller configuration for detected variant"""
    self.variant_spec = variant_spec
    
    if variant_spec and variant_spec.market == "CN":
      self.cn_features_enabled = True
      
      # Enable CN-specific features
      if "enhanced_regen" in variant_spec.special_features:
        self.regen_enabled = True
      if "dt_enabled" in variant_spec.special_features:
        self.dtsa_enabled = True
      
      # Apply market-specific parameters
      self._apply_market_parameters()

  def _apply_market_parameters(self):
    """Apply Chinese market specific control parameters"""
    if not self.variant_spec:
      return
    
    # Apply CN safety limits
    self.cn_steer_limit = TESLA_CN_SAFETY_PARAMS["max_steer_angle"]
    self.cn_speed_limit = TESLA_CN_SAFETY_PARAMS["max_speed_kph"]
    self.cn_accel_limit = TESLA_CN_SAFETY_PARAMS["max_accel"]
    self.cn_decel_limit = TESLA_CN_SAFETY_PARAMS["max_decel"]

  def calculate_dtsa_torque(self, CS, actuators) -> float:
    """Calculate DTSA torque following BrownPanda implementation"""
    if not self.dtsa_enabled or not hasattr(CS, 'cn_features_enabled') or not CS.cn_features_enabled:
      return 0.0
    
    # Get current vehicle state
    vehicle_speed = CS.out.vEgo
    steering_angle = CS.out.steeringAngleDeg
    steering_torque = CS.out.steeringTorque
    
    # DTSA availability checks (BrownPanda pattern)
    min_speed = 5.0  # m/s
    max_angle = 90.0  # degrees
    
    if vehicle_speed < min_speed or abs(steering_angle) > max_angle:
      return 0.0
    
    # Calculate steering error
    steer_error = actuators.steeringAngleDeg - steering_angle
    
    # Apply variant-specific DTSA parameters
    max_torque = 200.0  # Default
    response_factor = 1.0  # Default
    
    if self.variant_spec:
      if self.variant_spec.model_marker == 1:  # Model 3 CN
        max_torque = 180.0
        response_factor = 0.9
      elif self.variant_spec.model_marker == 3:  # Model 3 CN HW4
        max_torque = 200.0
        response_factor = 1.0
    
    # Calculate speed scaling (BrownPanda pattern)
    speed_kph = vehicle_speed * 3.6
    if speed_kph < 20.0:
      speed_scale = 0.8
    elif speed_kph < 60.0:
      speed_scale = 1.0
    else:
      speed_scale = 0.7
    
    # Calculate DTSA torque with friction compensation
    dtsa_torque = steer_error * response_factor * speed_scale
    
    # Apply limits and smoothing
    dtsa_torque = np.clip(dtsa_torque, -max_torque, max_torque)
    
    # Low-pass filter for smooth operation
    alpha = 0.1  # Filter coefficient
    self.dtsa_torque_request = alpha * dtsa_torque + (1 - alpha) * self.dtsa_torque_request
    
    return self.dtsa_torque_request

  def calculate_regen_control(self, CS, actuators) -> Tuple[bool, int]:
    """Calculate regenerative braking control following BrownPanda pattern"""
    if not self.regen_enabled or not hasattr(CS, 'cn_features_enabled') or not CS.cn_features_enabled:
      return False, 0
    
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
    """BrownPanda-style comprehensive safety validation"""
    
    # Market-specific validation for Chinese variants
    if self.cn_features_enabled:
      # Speed limit enforcement
      current_speed_kph = CS.out.vEgo * 3.6
      if current_speed_kph > self.cn_speed_limit:
        self.safety_violations += 1
        return False
      
      # Steering angle limits for CN market
      if abs(actuators.steeringAngleDeg) > self.cn_steer_limit:
        self.safety_violations += 1
        return False
      
      # Acceleration limits
      if actuators.accel > self.cn_accel_limit:
        self.safety_violations += 1
        return False
      
      if actuators.accel < self.cn_decel_limit:
        self.safety_violations += 1
        return False
    
    # Control timeout validation
    current_time = self.frame * 0.01  # Assuming 100Hz frame rate
    if current_time - self.last_valid_control > self.control_timeout_threshold / 1000.0:
      self.safety_violations += 1
      return False
    
    # Safety violation limit
    if self.safety_violations >= self.max_safety_violations:
      return False
    
    return True

  def create_enhanced_steering_control(self, CS, actuators, lat_active) -> Dict[str, Any]:
    """Create enhanced steering control following BrownPanda pattern"""
    
    # Calculate base steering angle
    steer_angle = actuators.steeringAngleDeg
    
    # Apply CN market limits
    if self.cn_features_enabled:
      steer_angle = np.clip(steer_angle, -self.cn_steer_limit, self.cn_steer_limit)
    
    # Calculate DTSA torque contribution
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
    }
    
    return control_data

  def create_enhanced_longitudinal_control(self, CS, actuators) -> Dict[str, Any]:
    """Create enhanced longitudinal control following BrownPanda pattern"""
    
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
