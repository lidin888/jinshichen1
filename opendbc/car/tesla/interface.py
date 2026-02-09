from typing import Dict, Any, Optional, List
from opendbc.car import get_safety_config, structs
from opendbc.car.interfaces import CarInterfaceBase
from opendbc.car.tesla.carcontroller import CarController
from opendbc.car.tesla.carstate import CarState
from opendbc.car.tesla.values import (
    TeslaSafetyFlags, TeslaCarParamsSPFlags, CAR,
    TESLA_CN_VARIANTS, detect_tesla_cn_variant, TeslaCNVariantSpec, 
    TESLA_CN_SAFETY_PARAMS
)
from openpilot.common.params import Params


class CarInterface(CarInterfaceBase):
  CarState = CarState
  CarController = CarController

  def __init__(self, CP, CP_SP):
    super().__init__(CP, CP_SP)
    
    # BrownPanda-style variant tracking
    self.variant_spec = None
    self.market_detected = False
    self.detection_attempts = 0
    self.max_detection_attempts = 100  # 1 second at 100Hz
    
    # Enhanced safety configuration
    self.enhanced_safety_enabled = True
    self.cn_safety_override = False
    
    # BrownPanda-style validation
    self.validation_errors = 0
    self.max_validation_errors = 10
    
    # Parameters for ALCC and CONVOY control
    self.params = Params

  @staticmethod
  def _get_params(ret: structs.CarParams, candidate, fingerprint, car_fw, alpha_long, is_release, docs) -> structs.CarParams:
    ret.brand = "tesla"

    ret.safetyConfigs = [get_safety_config(structs.CarParams.SafetyModel.tesla)]

    ret.steerLimitTimer = 0.4
    ret.steerActuatorDelay = 0.1
    ret.steerAtStandstill = True

    ret.steerControlType = structs.CarParams.SteerControlType.angle
    ret.radarUnavailable = True

    ret.alphaLongitudinalAvailable = True
    if alpha_long:
      ret.openpilotLongitudinalControl = True
      ret.safetyConfigs[0].safetyParam |= TeslaSafetyFlags.LONG_CONTROL.value

      ret.vEgoStopping = 0.1
      ret.vEgoStarting = 0.1
      ret.stoppingDecelRate = 0.3

    # BrownPanda-style Chinese variant detection and configuration
    cn_variant = detect_tesla_cn_variant(fingerprint)
    
    if cn_variant:
      # Apply Chinese market specific parameters for BYD Dolphin, Deepal S05, etc.
      ret.carName = "tesla_cn"
      ret.market = "CN"
      ret.variant_spec = cn_variant
      
      # Apply CN market safety parameters (more conservative for Chinese regulations)
      ret.maxSteerAngle = TESLA_CN_SAFETY_PARAMS["max_steer_angle"]  # 110° vs 120°
      ret.maxSteerRate = TESLA_CN_SAFETY_PARAMS["max_steer_rate"]    # 450°/s vs 500°/s
      ret.maxLateralAccel = 2.5  # Conservative for CN market
      
      # Enhanced longitudinal parameters for Chinese driving conditions
      ret.longitudinalActuatorDelay = 0.5  # Conservative delay
      ret.longitudinalActuatorDelayUpper = 0.8
      
      # Enhanced steering parameters for CN market (BYD Dolphin, Deepal S05, etc.)
      ret.steerRatio = 15.0  # Conservative steering ratio for Chinese vehicles
      ret.steerActuatorDelay = 0.25  # Enhanced delay for CN market
      ret.steerLimitTimer = 1.0  # Conservative limit timer
      ret.centerToFront = ret.wheelbase * 0.45  # Conservative weight distribution
      
      # Store variant information in safety param for controller access
      ret.safetyConfigs[0].safetyParam = (ret.safetyConfigs[0].safetyParam or 0) | (cn_variant.model_marker << 8)
      
    else:
      # Standard Tesla parameters for international/non-Chinese vehicles
      ret.variant_spec = None
      ret.market = "INTL"

    return ret

  def _detect_variant_from_can(self, can_messages: Dict[int, Dict[int, int]]) -> Optional[TeslaCNVariantSpec]:
    """Enhanced variant detection following BrownPanda pattern for Chinese vehicles"""
    
    # Use the unified detection function for BYD Dolphin, Deepal S05, etc.
    return detect_tesla_cn_variant(can_messages)

  def _validate_vehicle_compatibility(self, CP: structs.CarParams) -> bool:
    """BrownPanda-style vehicle compatibility validation for Chinese vehicles"""
    
    # Basic Tesla compatibility checks
    if not hasattr(CP, 'safetyConfigs') or len(CP.safetyConfigs) == 0:
      return False
    
    # Enhanced validation for Chinese variants (BYD Dolphin, Deepal S05, etc.)
    if hasattr(CP, 'variant_spec') and CP.variant_spec:
      variant = CP.variant_spec
      
      # Validate variant parameters
      if variant.market != "CN":
        return False
      
      if variant.model_marker not in TESLA_CN_VARIANTS:
        return False
      
      # Validate safety model compatibility for Chinese vehicles
      if variant.safety_model not in ["tesla_cn", "tesla_cn_hw3", "tesla_cn_hw4"]:
        return False
    
    return True

  def init(self, CP, CP_SP):
    """Enhanced initialization with BrownPanda variant support"""
    
    # Store variant information
    if hasattr(CP, 'variant_spec'):
      self.variant_spec = CP.variant_spec
      self.market_detected = CP.variant_spec is not None
    
    # Call parent init
    super().init(CP, CP_SP)
    
    # Pass variant information to components for BYD Dolphin, Deepal S05, etc.
    if self.variant_spec:
      if hasattr(self.CS, 'variant_spec'):
        self.CS.variant_spec = self.variant_spec
      if hasattr(self.CC, 'update_variant_config'):
        self.CC.update_variant_config(self.variant_spec)

  def apply(self, c, now_nanos):
    """Enhanced apply with BrownPanda safety validation for Chinese vehicles"""
    
    # Enhanced safety validation
    if self.enhanced_safety_enabled and not self._validate_control_safety():
      # Safety violation - return empty commands
      return [], c
    
    # Handle button events with altButton family support
    self._handle_button_events(c)
    
    # Update variant detection if not yet detected (for dynamic detection)
    if not self.market_detected and self.detection_attempts < self.max_detection_attempts:
      self._update_variant_detection()
    
    # Call parent apply with enhanced safety
    return super().apply(c, now_nanos)

  def _handle_button_events(self, c):
    """Handle Tesla button events with altButton family support"""
    
    # Process button events from car state
    if hasattr(self.CS, 'button_events') and self.CS.button_events:
      for event in self.CS.button_events:
        if event.pressed:  # Only handle button presses
          self._process_button_press(event.type)

  def _process_button_press(self, button_type):
    """Process individual button press with ALCC and CONVOY functionality for Tesla"""
    
    from cereal import car
    ButtonType = car.CarState.ButtonEvent.Type
    
    # Handle standard cruise control buttons
    if button_type in [ButtonType.accelCruise, ButtonType.decelCruise, ButtonType.cancel, ButtonType.mainCruise]:
      # Standard cruise control functions are handled by selfdrived
      pass
    
    # Handle ALCC enable/disable with altButton1
    elif button_type == ButtonType.altButton1:
      # Toggle ALCC state
      current_alcc_state = self.params.get_bool("EOPLatALCC")
      new_alcc_state = not current_alcc_state
      self.params.put_bool("EOPLatALCC", new_alcc_state)
      print(f"🚗 Tesla altButton1 pressed: ALCC {'enabled' if new_alcc_state else 'disabled'}")
      
    # Handle CONVOY mode enable/disable with altButton2
    elif button_type == ButtonType.altButton2:
      # CONVOY mode is handled by the convoy controller in pathd
      # We just need to generate the appropriate button event
      print(f"🚗 Tesla altButton2 pressed: CONVOY mode toggle")
      # The convoy controller in pathd will handle the actual toggle logic
      # by processing the altButton2 event from carState.buttonEvents

  def get_button_diagnostics(self) -> Dict[str, Any]:
    """Get comprehensive button diagnostics for Tesla"""
    
    if not hasattr(self.CS, 'button_events'):
      return {"error": "Button events not available"}
    
    return {
      "button_events_available": True,
      "last_button_events": len(self.CS.button_events),
      "button_states": {
        "autopilot_stalk_state": getattr(self.CS, 'autopilot_stalk_state', 0),
        "right_scroll_state": getattr(self.CS, 'right_scroll_state', 0),
        "left_scroll_state": getattr(self.CS, 'left_scroll_state', 0),
        "button_combination_state": getattr(self.CS, 'button_combination_state', 0),
      },
      "alt_button_support": self.configure_button_support(),
    }

  def _validate_control_safety(self) -> bool:
    """BrownPanda-style control safety validation for Chinese vehicles"""
    
    # Check validation errors
    if self.validation_errors >= self.max_validation_errors:
      return False
    
    # Check for critical safety violations
    if hasattr(self.CS, 'validation_errors') and self.CS.validation_errors > 5:
      return False
    
    # Enhanced market-specific validation for Chinese vehicles
    if self.market_detected and self.variant_spec:
      # Validate against CN market parameters (BYD Dolphin, Deepal S05 limits)
      if hasattr(self.CS, 'out') and hasattr(self.CS.out, 'vEgo'):
        speed_kph = self.CS.out.vEgo * 3.6
        if speed_kph > TESLA_CN_SAFETY_PARAMS["max_speed_kph"]:
          return False
    
    return True

  def _update_variant_detection(self):
    """BrownPanda-style continuous variant detection for Chinese vehicles"""
    
    self.detection_attempts += 1
    
    # Try to detect variant from current CAN messages (BYD Dolphin, Deepal S05, etc.)
    if hasattr(self.CS, 'can_messages'):
      variant = self._detect_variant_from_can(self.CS.can_messages)
      
      if variant:
        self.variant_spec = variant
        self.market_detected = True
        
        # Update components with detected Chinese variant
        if hasattr(self.CS, 'variant_spec'):
          self.CS.variant_spec = variant
        if hasattr(self.CC, 'update_variant_config'):
          self.CC.update_variant_config(variant)

  def get_vehicle_info(self) -> Dict[str, Any]:
    """Get enhanced vehicle information following BrownPanda pattern"""
    
    info = {
      "market_detected": self.market_detected,
      "variant_spec": self.variant_spec.__dict__ if self.variant_spec else None,
      "detection_attempts": self.detection_attempts,
      "validation_errors": self.validation_errors,
      "enhanced_safety_enabled": self.enhanced_safety_enabled,
    }
    
    # Add car state information for Chinese vehicles
    if hasattr(self.CS, 'get_variant_info'):
      info["car_state"] = self.CS.get_variant_info()
    
    # Add controller information
    if hasattr(self.CC, 'safety_violations'):
      info["controller_safety_violations"] = self.CC.safety_violations
    
    return info

  def create_common_messages(self) -> Dict[str, Any]:
    """Enhanced common messages with BrownPanda support for Chinese vehicles"""
    
    messages = super().create_common_messages()
    
    # Add Chinese variant detection messages (BYD Dolphin, Deepal S05, etc.)
    messages.update({
      "BRAND_MARKER": [0x6F4],  # Chinese vehicle brand marker
      "MARKET_CODE": [0x27D],   # Market identification in EAC monitor
    })
    
    return messages

  def get_platform_codes(self) -> Dict[str, List[str]]:
    """Enhanced platform codes with Chinese variant support"""
    
    # Base Tesla platform codes (used as framework for Chinese vehicles)
    platform_codes = {
      "TESLA_MODEL_3": ["MODEL_3", "MODEL3", "BYD_DOLPHIN_TESLA", "DEEPAL_S05_TESLA"],
      "TESLA_MODEL_Y": ["MODEL_Y", "MODELY", "BYD_ATTO3_TESLA", "CHANGAN_DEEPAL_TESLA"],
      "TESLA_MODEL_X": ["MODEL_X", "MODELX", "GAC_AION_TESLA", "NIO_TESLA"],
    }
    
    # Add Chinese variant platform codes when detected
    if self.market_detected and self.variant_spec:
      variant_key = f"TESLA_CN_MODEL_{self.variant_spec.model_marker}"
      platform_codes[variant_key] = [
        f"CN_MODEL_{self.variant_spec.model_marker}",
        f"CHINESE_EV_TESLA",
        "BROWNPANDA_TESLA",
        "BYD_DOLPHIN",      # Example Chinese vehicle
        "DEEPAL_S05",       # Example Chinese vehicle
        "CHANGAN_DEEPAL",   # Example Chinese vehicle
      ]
    
    return platform_codes

  def configure_enhanced_logging(self) -> Dict[str, Any]:
    """Configure enhanced logging for BrownPanda debugging of Chinese vehicles"""
    
    return {
      "market_detection": True,
      "variant_validation": True,
      "safety_validation": True,
      "message_counters": True,
      "dtsta_state": True,
      "regen_state": True,
      "control_timing": True,
    }

  def configure_button_support(self) -> Dict[str, Any]:
    """Configure comprehensive button support for Tesla with altButton family"""
    
    return {
      "alt_button_family": True,           # Enable extended altButton support
      "tesla_specific_buttons": True,      # Tesla scroll wheels, stalks
      "button_combinations": True,         # Multi-button combinations
      "context_sensitive": True,           # Context-sensitive button functions
      "voice_control": True,               # Voice command integration
      "touchscreen_emulation": True,       # Touchscreen button support
      "brand_specific": True,              # Tesla-specific button mappings
      "chinese_variant_buttons": True,     # Chinese Tesla variant support
    }

  @staticmethod
  def _get_params_sp(stock_cp: structs.CarParams, ret: structs.CarParamsSP, candidate, fingerprint: dict[int, dict[int, int]],
                     car_fw: list[structs.CarParams.CarFw], alpha_long: bool, is_release_sp: bool, docs: bool) -> structs.CarParamsSP:

    stock_cp.enableBsm = True
    
    # Enhanced SP configuration for Chinese vehicles
    if hasattr(stock_cp, 'variant_spec') and stock_cp.variant_spec:
      ret.flags |= TeslaCarParamsSPFlags.COOP_STEERING.value  # Enable cooperative steering for CN vehicles

    return ret
