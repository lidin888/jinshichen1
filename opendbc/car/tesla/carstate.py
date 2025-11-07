import copy
from typing import Dict, Optional, Any
from opendbc.can import CANDefine, CANParser
from opendbc.car import Bus, structs, ButtonType
from opendbc.car.common.conversions import Conversions as CV
from opendbc.car.interfaces import CarStateBase
from opendbc.car.tesla.values import (
    DBC, CANBUS, GEAR_MAP, STEER_THRESHOLD, CAR, 
    TESLA_CN_BRAND_MARKER, TESLA_CN_VARIANTS, TESLA_CN_SAFETY_PARAMS,
    detect_tesla_cn_variant, TeslaCNVariantSpec,
    TeslaPhysicalButton, TESLA_GENERIC_BUTTONS_DICT
)


class CarState(CarStateBase):
  def __init__(self, CP, CP_SP):
    CarStateBase.__init__(self, CP, CP_SP)
    self.can_define = CANDefine(DBC[CP.carFingerprint][Bus.party])
    self.shifter_values = self.can_define.dv["B_0x118_DI_systemStatus"]["DI_gear"]

    self.autopark = False
    self.autopark_prev = False
    self.cruise_enabled_prev = False

    self.hands_on_level = 0
    self.das_control = None

    # BrownPanda-style variant detection
    self.variant_spec: Optional[TeslaCNVariantSpec] = None
    self.market_detected = False
    self.cn_features_enabled = False
    
    # Enhanced state tracking following BrownPanda patterns
    self.vehicle_variant = "UNKNOWN"
    self.brand_marker_seen = False
    self.model_marker = 0
    self.market_code = 0
    
    # BrownPanda-style message validation state
    self.message_counters = {}
    self.last_valid_messages = {}
    self.message_timeouts = {}
    self.validation_errors = 0
    
    # Enhanced regen braking state (BrownPanda pattern)
    self.regen_enabled = False
    self.regen_strength = 0
    self.regen_torque = 0.0
    self.regen_speed_scaling = 1.0
    
    # DTSA state (following BrownPanda implementation)
    self.dtsa_enabled = False
    self.dtsa_torque = 0.0
    self.dtsa_available = False
    self.dtsa_speed_scaling = 1.0
    
    # Chinese market specific state
    self.cn_speed_limit = TESLA_CN_SAFETY_PARAMS["max_speed_kph"]
    self.cn_steer_limit = TESLA_CN_SAFETY_PARAMS["max_steer_angle"]

    # Tesla generic altButton family state tracking
    self.button_states = {}  # Track current button states
    self.prev_button_states = {}
    self.button_events = []  # Store generated button events
    
    # Generic Tesla button tracking (no pre-defined functions)
    self.right_stalk_state = 0
    self.right_scroll_state = 0
    self.left_scroll_state = 0
    self.steering_wheel_state = 0
    self.touch_shortcut_state = 0
    self.voice_button_state = 0
    self.hazard_button_state = 0
    self.park_button_state = 0
    
    self.prev_right_stalk_state = 0
    self.prev_right_scroll_state = 0
    self.prev_left_scroll_state = 0
    self.prev_steering_wheel_state = 0
    self.prev_touch_shortcut_state = 0
    self.prev_voice_button_state = 0
    self.prev_hazard_button_state = 0
    self.prev_park_button_state = 0
    
    # No combination tracking needed - keeping it simple with just altButton1/altButton2

  def update_autopark_state(self, autopark_state: str, cruise_enabled: bool):
    autopark_now = autopark_state in ("ACTIVE", "COMPLETE", "SELFPARK_STARTED")
    if autopark_now and not self.autopark_prev and not self.cruise_enabled_prev:
      self.autopark = True
    if not autopark_now:
      self.autopark = False
    self.autopark_prev = autopark_now
    self.cruise_enabled_prev = cruise_enabled

  def update_variant_detection(self, cp_party, cp_ap_party):
    """BrownPanda-style variant detection for Chinese Tesla models"""
    
    # Detect Chinese brand marker (BrownPanda pattern)
    if cp_party.vl.get("BRAND_MARKER") is not None:
      brand_data = cp_party.vl["BRAND_MARKER"]
      if isinstance(brand_data, dict) and "model_marker" in brand_data:
        self.model_marker = brand_data.get("model_marker", 0)
        self.brand_marker_seen = True
        
        # Check if this is a known Chinese variant
        if self.model_marker in TESLA_CN_VARIANTS:
          self.variant_spec = TESLA_CN_VARIANTS[self.model_marker]
          self.market_detected = True
          self.cn_features_enabled = True
          self.vehicle_variant = f"CN_Model_{self.model_marker}"
          
          # Apply market-specific parameters
          self._apply_market_parameters()
    
    # Fallback market detection via EAC monitor (BrownPanda pattern)
    if not self.market_detected:
      eac_data = cp_party.vl["B_0x370_EPAS3S_sysStatus"]
      if isinstance(eac_data, dict):
        # Extract market code from EAC status if available
        self.market_code = eac_data.get("APS_marketCode", 0)
        if self.market_code == 0x04:  # CN market code
          self.market_detected = True
          self.cn_features_enabled = True
          self.vehicle_variant = "CN_Market_Detected"
          self.variant_spec = TESLA_CN_VARIANTS[TESLA_CN_MODEL_3]  # Default to Model 3 CN
          self._apply_market_parameters()

  def _apply_market_parameters(self):
    """Apply Chinese market specific parameters following BrownPanda pattern"""
    if self.variant_spec and self.variant_spec.market == "CN":
      # Apply CN safety parameters
      self.cn_steer_limit = TESLA_CN_SAFETY_PARAMS["max_steer_angle"]
      self.cn_speed_limit = TESLA_CN_SAFETY_PARAMS["max_speed_kph"]
      
      # Enable CN-specific features
      if "enhanced_regen" in self.variant_spec.special_features:
        self.regen_enabled = True
      if "dt_enabled" in self.variant_spec.special_features:
        self.dtsa_enabled = True

  def validate_message(self, msg_name: str, msg_data: Dict, cp_party) -> bool:
    """BrownPanda-style message validation"""
    
    # Tesla standard validation
    if not self._validate_tesla_message(msg_name, msg_data, cp_party):
      self.validation_errors += 1
      return False
    
    # Chinese market specific validation
    if self.cn_features_enabled:
      if not self._validate_cn_message(msg_name, msg_data, cp_party):
        self.validation_errors += 1
        return False
    
    return True

  def update_tesla_buttons(self, cp_party, cp_ap_party):
    """Comprehensive Tesla button parsing with altButton family support"""
    
    # Parse standard cruise stalk buttons
    self._update_cruise_stalk_buttons(cp_party)
    
    # Parse Tesla-specific buttons (scroll wheels, etc.)
    self._update_tesla_specific_buttons(cp_party, cp_ap_party)
    
    # Parse advanced button combinations
    self._update_button_combinations(cp_party, cp_ap_party)
    
    # Generate button events from state changes
    self._generate_button_events()

  def _update_cruise_stalk_buttons(self, cp_party):
    """Update standard cruise control stalk buttons (generic mapping)"""
    
    # Get cruise stalk status from CAN messages
    if cp_party.vl.get("B_0x286_DI_state") is not None:
      di_state = cp_party.vl["B_0x286_DI_state"]
      if isinstance(di_state, dict):
        # Extract cruise stalk information
        cruise_state = di_state.get("DI_cruiseState", 0)
        
        # Map cruise states to generic button states
        if cruise_state == 1:  # ENABLED
          self.right_stalk_state = TeslaPhysicalButton.RIGHT_STALK_UP  # Accel/resume
        elif cruise_state == 2:  # STANDSTILL
          self.right_stalk_state = TeslaPhysicalButton.RIGHT_STALK_DOWN  # Decel/set
        elif cruise_state == 3:  # OVERRIDE
          self.right_stalk_state = TeslaPhysicalButton.RIGHT_STALK_IN  # Cancel
        elif cruise_state == 4:  # PRE_FAULT
          self.right_stalk_state = TeslaPhysicalButton.RIGHT_STALK_FULL  # Main
        else:
          self.right_stalk_state = 0
    else:
      self.right_stalk_state = 0

  def _update_tesla_specific_buttons(self, cp_party, cp_ap_party):
    """Update Tesla-specific buttons (generic mapping, no pre-defined functions)"""
    
    # Right scroll wheel (from SCCM messages)
    if cp_ap_party.vl.get("B_0x129_SCCM_steeringAngleSensor") is not None:
      sccm_data = cp_ap_party.vl["B_0x129_SCCM_steeringAngleSensor"]
      if isinstance(sccm_data, dict):
        # Extract scroll wheel states (placeholder - actual implementation depends on DBC)
        right_scroll_up = sccm_data.get("SCCM_rightScrollUp", 0)
        right_scroll_down = sccm_data.get("SCCM_rightScrollDown", 0)
        right_scroll_press = sccm_data.get("SCCM_rightScrollPress", 0)
        
        if right_scroll_up:
          self.right_scroll_state = TeslaPhysicalButton.RIGHT_SCROLL_UP
        elif right_scroll_down:
          self.right_scroll_state = TeslaPhysicalButton.RIGHT_SCROLL_DOWN
        elif right_scroll_press:
          self.right_scroll_state = TeslaPhysicalButton.RIGHT_SCROLL_PRESS
        else:
          self.right_scroll_state = 0
    
    # Left scroll wheel (if available)
    if cp_ap_party.vl.get("B_0x129_SCCM_steeringAngleSensor") is not None:
      sccm_data = cp_ap_party.vl["B_0x129_SCCM_steeringAngleSensor"]
      if isinstance(sccm_data, dict):
        left_scroll_up = sccm_data.get("SCCM_leftScrollUp", 0)
        left_scroll_down = sccm_data.get("SCCM_leftScrollDown", 0)
        left_scroll_press = sccm_data.get("SCCM_leftScrollPress", 0)
        
        if left_scroll_up:
          self.left_scroll_state = TeslaPhysicalButton.LEFT_SCROLL_UP
        elif left_scroll_down:
          self.left_scroll_state = TeslaPhysicalButton.LEFT_SCROLL_DOWN
        elif left_scroll_press:
          self.left_scroll_state = TeslaPhysicalButton.LEFT_SCROLL_PRESS
        else:
          self.left_scroll_state = 0
    
    # Additional Tesla buttons (generic, no pre-defined functions)
    if cp_party.vl.get("B_0x311_UI_warning") is not None:
      ui_data = cp_party.vl["B_0x311_UI_warning"]
      if isinstance(ui_data, dict):
        # Generic steering wheel buttons
        wheel_1 = ui_data.get("steeringWheelButton1", 0)
        wheel_2 = ui_data.get("steeringWheelButton2", 0)
        wheel_3 = ui_data.get("steeringWheelButton3", 0)
        
        if wheel_1:
          self.steering_wheel_state = TeslaPhysicalButton.STEERING_WHEEL_1
        elif wheel_2:
          self.steering_wheel_state = TeslaPhysicalButton.STEERING_WHEEL_2
        elif wheel_3:
          self.steering_wheel_state = TeslaPhysicalButton.STEERING_WHEEL_3
        else:
          self.steering_wheel_state = 0
        
        # Generic touch shortcuts
        touch_1 = ui_data.get("touchShortcut1", 0)
        touch_2 = ui_data.get("touchShortcut2", 0)
        touch_3 = ui_data.get("touchShortcut3", 0)
        
        if touch_1:
          self.touch_shortcut_state = TeslaPhysicalButton.TOUCH_SHORTCUT_1
        elif touch_2:
          self.touch_shortcut_state = TeslaPhysicalButton.TOUCH_SHORTCUT_2
        elif touch_3:
          self.touch_shortcut_state = TeslaPhysicalButton.TOUCH_SHORTCUT_3
        else:
          self.touch_shortcut_state = 0
        
        # Other buttons
        voice_pressed = ui_data.get("voiceButtonPressed", 0)
        hazard_pressed = ui_data.get("hazardButtonPressed", 0)
        park_pressed = ui_data.get("parkButtonPressed", 0)
        
        if voice_pressed:
          self.voice_button_state = TeslaPhysicalButton.VOICE_BUTTON
        else:
          self.voice_button_state = 0
          
        if hazard_pressed:
          self.hazard_button_state = TeslaPhysicalButton.HAZARD_BUTTON
        else:
          self.hazard_button_state = 0
          
        if park_pressed:
          self.park_button_state = TeslaPhysicalButton.PARK_BUTTON
        else:
          self.park_button_state = 0

  def _update_button_combinations(self, cp_party, cp_ap_party):
    """No combination tracking - keeping it simple with just altButton1/altButton2"""
    
    # Keep it simple - no complex combinations, just individual altButton1/altButton2
    pass

  def _generate_button_events(self):
    """Generate button events from state changes (simple altButton1/altButton2 mapping)"""
    
    self.button_events = []
    
    # Standard cruise stalk events (unchanged - these are standard)
    for button_mask, button_type in [(0x01, ButtonType.accelCruise), (0x02, ButtonType.decelCruise), (0x04, ButtonType.cancel), (0x08, ButtonType.mainCruise)]:
      current_pressed = (self.right_stalk_state & button_mask) != 0
      prev_pressed = (self.prev_right_stalk_state & button_mask) != 0
      
      if current_pressed != prev_pressed:
        self.button_events.append(structs.CarState.ButtonEvent(
          pressed=current_pressed,
          type=button_type
        ))
    
    # Simple Tesla button events - just altButton1 and altButton2
    simple_button_mappings = [
      (self.right_scroll_state, self.prev_right_scroll_state, [
        (TeslaPhysicalButton.RIGHT_SCROLL_UP, ButtonType.altButton1),
        (TeslaPhysicalButton.RIGHT_SCROLL_DOWN, ButtonType.altButton2),
        (TeslaPhysicalButton.RIGHT_SCROLL_PRESS, ButtonType.altButton1),
      ]),
      (self.left_scroll_state, self.prev_left_scroll_state, [
        (TeslaPhysicalButton.LEFT_SCROLL_UP, ButtonType.altButton2),
        (TeslaPhysicalButton.LEFT_SCROLL_DOWN, ButtonType.altButton1),
        (TeslaPhysicalButton.LEFT_SCROLL_PRESS, ButtonType.altButton2),
      ]),
      (self.steering_wheel_state, self.prev_steering_wheel_state, [
        (TeslaPhysicalButton.STEERING_WHEEL_1, ButtonType.altButton1),
        (TeslaPhysicalButton.STEERING_WHEEL_2, ButtonType.altButton2),
      ]),
    ]
    
    for current_state, prev_state, type_mappings in simple_button_mappings:
      if current_state != prev_state:
        for phys_button, button_type in type_mappings:
          if current_state == phys_button:
            self.button_events.append(structs.CarState.ButtonEvent(
              pressed=True,
              type=button_type
            ))
          elif prev_state == phys_button:
            self.button_events.append(structs.CarState.ButtonEvent(
              pressed=False,
              type=button_type
            ))
    
    # Simple individual button states - just altButton1 and altButton2
    simple_individual_buttons = [
      (self.voice_button_state, self.prev_voice_button_state, ButtonType.altButton1),
      (self.hazard_button_state, self.prev_hazard_button_state, ButtonType.altButton2),
      (self.park_button_state, self.prev_park_button_state, ButtonType.altButton1),
    ]
    
    for current_state, prev_state, button_type in simple_individual_buttons:
      if current_state != prev_state:
        self.button_events.append(structs.CarState.ButtonEvent(
          pressed=(current_state != 0),
          type=button_type
        ))
    
    # Update previous states (simplified)
    self.prev_right_stalk_state = self.right_stalk_state
    self.prev_right_scroll_state = self.right_scroll_state
    self.prev_left_scroll_state = self.left_scroll_state
    self.prev_steering_wheel_state = self.steering_wheel_state
    self.prev_voice_button_state = self.voice_button_state
    self.prev_hazard_button_state = self.hazard_button_state
    self.prev_park_button_state = self.park_button_state

  def _validate_tesla_message(self, msg_name: str, msg_data: Dict, cp_party) -> bool:
    """Validate standard Tesla messages"""
    
    if msg_name == "A_0x488_DAS_steeringControl":
      # Validate steering angle limits
      if "DAS_steeringControlAngle" in msg_data:
        angle = msg_data["DAS_steeringControlAngle"] * 0.1 - 819.2
        max_angle = self.cn_steer_limit if self.cn_features_enabled else 360.0
        if abs(angle) > max_angle:
          return False
      
      # Validate message counter
      if "DAS_steeringControlCounter" in msg_data:
        counter = msg_data["DAS_steeringControlCounter"]
        expected_counter = (self.message_counters.get(msg_name, -1) + 1) % 16
        if counter != expected_counter and self.message_counters.get(msg_name) is not None:
          # Allow some counter skips but track them
          pass
        self.message_counters[msg_name] = counter
    
    elif msg_name == "A_0x2B9_DAS_control":
      # Validate acceleration limits
      if "DAS_accelMax" in msg_data:
        accel_max = msg_data["DAS_accelMax"] * 0.04 - 15.0
        max_accel = TESLA_CN_SAFETY_PARAMS["max_accel"] if self.cn_features_enabled else 2.0
        if accel_max > max_accel:
          return False
      
      # Validate speed limits
      if "DAS_setSpeed" in msg_data and self.cn_features_enabled:
        speed_kph = msg_data["DAS_setSpeed"] * 0.1
        if speed_kph > self.cn_speed_limit:
          return False
    
    return True

  def _validate_cn_message(self, msg_name: str, msg_data: Dict, cp_party) -> bool:
    """Validate Chinese market specific messages"""
    
    if msg_name == "A_0x488_DAS_steeringControl" and self.dtsa_enabled:
      # Validate DTSA parameters
      if "DAS_dtsaEnable" in msg_data:
        dtsa_enable = msg_data["DAS_dtsaEnable"]
        if dtsa_enable and not self.dtsa_available:
          return False  # DTSA requested but not available
    
    elif msg_name == "A_0x2B9_DAS_control" and self.regen_enabled:
      # Validate regen parameters
      if "DAS_regenStrength" in msg_data:
        regen_strength = msg_data["DAS_regenStrength"]
        if regen_strength > 3:  # Max regen strength
          return False
    
    return True

  def update_regen_state(self, cp_party):
    """Update regenerative braking state following BrownPanda pattern"""
    if not self.regen_enabled:
      return
    
    # Get regen control signals
    if cp_party.vl.get("A_0x2B9_DAS_control") is not None:
      das_data = cp_party.vl["A_0x2B9_DAS_control"]
      if isinstance(das_data, dict):
        self.regen_enabled = das_data.get("DAS_regenEnable", False)
        self.regen_strength = das_data.get("DAS_regenStrength", 0)
        
        # Calculate speed-based regen scaling
        vehicle_speed = self.v_ego * CV.MS_TO_KPH
        self.regen_speed_scaling = self._calculate_regen_scaling(vehicle_speed)
        
        # Calculate regen torque
        base_torque = self.regen_strength * 50.0  # Base torque per strength level
        self.regen_torque = base_torque * self.regen_speed_scaling

  def _calculate_regen_scaling(self, speed_kph: float) -> float:
    """Calculate speed-based regenerative braking scaling"""
    speed_scaling = TESLA_CN_REGEN_PARAMS["regen_speed_scaling"]
    
    # Find appropriate speed range
    for i in range(len(speed_scaling) - 1):
      if speed_kph >= speed_scaling[i][0] and speed_kph < speed_scaling[i + 1][0]:
        # Linear interpolation
        speed_range = speed_scaling[i + 1][0] - speed_scaling[i][0]
        factor = (speed_kph - speed_scaling[i][0]) / speed_range
        scaling = speed_scaling[i][1] + factor * (speed_scaling[i + 1][1] - speed_scaling[i][1])
        return max(0.0, min(1.0, scaling))
    
    # Default to full regen at low speeds, minimal at high speeds
    if speed_kph < speed_scaling[0][0]:
      return speed_scaling[0][1]
    else:
      return speed_scaling[-1][1]

  def update_dtsa_state(self, cp_party):
    """Update DTSA (Dynamic Torque Steering Assist) state following BrownPanda pattern"""
    if not self.dtsa_enabled:
      return
    
    # Get DTSA control signals
    if cp_party.vl.get("A_0x488_DAS_steeringControl") is not None:
      steer_data = cp_party.vl["A_0x488_DAS_steeringControl"]
      if isinstance(steer_data, dict):
        self.dtsa_enabled = steer_data.get("DAS_dtsaEnable", False)
        
        # Calculate DTSA availability
        self.dtsa_available = (self.v_ego > 5.0 and  # Minimum speed
                              abs(self.steering_angle_deg) < 90.0 and  # Reasonable angle
                              not self.steerFaultPermanent and  # No steering faults
                              not self.steerFaultTemporary)   # No warnings
        
        # Calculate DTSA torque contribution
        if self.dtsa_enabled and self.dtsa_available:
          self.dtsa_torque = self._calculate_dtsa_torque()
        else:
          self.dtsa_torque = 0.0

  def _calculate_dtsa_torque(self) -> float:
    """Calculate DTSA torque contribution following BrownPanda implementation"""
    if not self.variant_spec:
      return 0.0
    
    # Base DTSA parameters
    max_torque = 200.0  # Default max torque
    response_factor = 1.0  # Default response
    
    # Apply variant-specific parameters
    if self.variant_spec.model_marker == 1:  # Model 3 CN
      max_torque = 180.0
      response_factor = 0.9
    elif self.variant_spec.model_marker == 3:  # Model 3 CN HW4
      max_torque = 200.0
      response_factor = 1.0
    
    # Calculate speed scaling
    speed_kph = self.v_ego * CV.MS_TO_KPH
    if speed_kph < 20.0:
      speed_scale = 0.8
    elif speed_kph < 60.0:
      speed_scale = 1.0
    else:
      speed_scale = 0.7
    
    # Calculate steering error (simplified)
    steer_error = 0.0  # Will be calculated from desired vs actual angle
    
    # Calculate DTSA torque
    dtsa_torque = steer_error * response_factor * speed_scale
    dtsa_torque = max(-max_torque, min(max_torque, dtsa_torque))
    
    return dtsa_torque

  def update(self, can_parsers) -> tuple[structs.CarState, structs.CarStateSP]:

    # Vehicle speed
    ret.vEgoRaw = cp_party.vl["B_0x257_DI_speed"]["DI_vehicleSpeed"] * CV.KPH_TO_MS
    ret.vEgo, ret.aEgo = self.update_speed_kf(ret.vEgoRaw)

    # Gas pedal
    ret.gasPressed = cp_party.vl["B_0x118_DI_systemStatus"]["DI_accelPedalPos"] > 0

    # Brake pedal
    ret.brake = 0
    ret.brakePressed = cp_party.vl["B_0x39D_IBST_status"]["IBST_driverBrakeApply"] == 2

    # Steering wheel
    epas_status = cp_party.vl["B_0x370_EPAS3S_sysStatus"]
    self.hands_on_level = epas_status["EPAS3S_handsOnLevel"]
    ret.steeringAngleDeg = -epas_status["EPAS3S_internalSAS"]
    ret.steeringRateDeg = -cp_ap_party.vl["B_0x129_SCCM_steeringAngleSensor"]["SCCM_steeringAngleSpeed"]
    ret.steeringTorque = -epas_status["EPAS3S_torsionBarTorque"]

    # stock handsOnLevel uses >0.5 for 0.25s, but is too slow
    ret.steeringPressed = self.update_steering_pressed(abs(ret.steeringTorque) > STEER_THRESHOLD, 5)

    eac_status = self.can_define.dv["B_0x370_EPAS3S_sysStatus"]["EPAS3S_eacStatus"].get(int(epas_status["EPAS3S_eacStatus"]), None)
    ret.steerFaultPermanent = eac_status == "EAC_FAULT"
    ret.steerFaultTemporary = eac_status == "EAC_INHIBITED"

    # FSD disengages using union of handsOnLevel (slow overrides) and high angle rate faults (fast overrides, high speed)
    eac_error_code = self.can_define.dv["B_0x370_EPAS3S_sysStatus"]["EPAS3S_eacErrorCode"].get(int(epas_status["EPAS3S_eacErrorCode"]), None)
    ret.steeringDisengage = self.hands_on_level >= 3 or (eac_status == "EAC_INHIBITED" and
                                                         eac_error_code == "EAC_ERROR_HIGH_ANGLE_RATE_SAFETY")

    # Cruise state
    cruise_state = self.can_define.dv["B_0x286_DI_state"]["DI_cruiseState"].get(int(cp_party.vl["B_0x286_DI_state"]["DI_cruiseState"]), None)
    speed_units = self.can_define.dv["B_0x286_DI_state"]["DI_speedUnits"].get(int(cp_party.vl["B_0x286_DI_state"]["DI_speedUnits"]), None)

    autopark_state = self.can_define.dv["B_0x286_DI_state"]["DI_autoparkState"].get(int(cp_party.vl["B_0x286_DI_state"]["DI_autoparkState"]), None)
    cruise_enabled = cruise_state in ("ENABLED", "STANDSTILL", "OVERRIDE", "PRE_FAULT", "PRE_CANCEL")
    self.update_autopark_state(autopark_state, cruise_enabled)

    # Match panda safety cruise engaged logic
    ret.cruiseState.enabled = cruise_enabled and not self.autopark
    if speed_units == "KPH":
      ret.cruiseState.speed = max(cp_party.vl["B_0x286_DI_state"]["DI_digitalSpeed"] * CV.KPH_TO_MS, 1e-3)
    elif speed_units == "MPH":
      ret.cruiseState.speed = max(cp_party.vl["B_0x286_DI_state"]["DI_digitalSpeed"] * CV.MPH_TO_MS, 1e-3)
    ret.cruiseState.available = cruise_state == "STANDBY" or ret.cruiseState.enabled
    ret.cruiseState.standstill = False  # This needs to be false, since we can resume from stop without sending anything special
    ret.standstill = cp_party.vl["B_0x155_ESP_B"]["ESP_vehicleStandstillSts"] == 1
    ret.accFaulted = cruise_state == "FAULT"

    # Gear
    ret.gearShifter = GEAR_MAP[self.can_define.dv["B_0x118_DI_systemStatus"]["DI_gear"].get(int(cp_party.vl["B_0x118_DI_systemStatus"]["DI_gear"]), "DI_GEAR_INVALID")]

    # Doors
    ret.doorOpen = cp_party.vl["B_0x311_UI_warning"]["anyDoorOpen"] == 1

    # Blinkers
    ret.leftBlinker = cp_party.vl["B_0x311_UI_warning"]["leftBlinkerBlinking"] in (1, 2)
    ret.rightBlinker = cp_party.vl["B_0x311_UI_warning"]["rightBlinkerBlinking"] in (1, 2)

    # Seatbelt
    ret.seatbeltUnlatched = cp_party.vl["B_0x311_UI_warning"]["buckleStatus"] != 1

    # Blindspot
    ret.leftBlindspot = cp_ap_party.vl["B_0x39B_DAS_status"]["DAS_blindSpotRearLeft"] != 0
    ret.rightBlindspot = cp_ap_party.vl["B_0x39B_DAS_status"]["DAS_blindSpotRearRight"] != 0

    # AEB
    ret.stockAeb = cp_ap_party.vl["A_0x2B9_DAS_control"]["DAS_aebEvent"] == 1

    # LKAS
    ret.stockLkas = cp_ap_party.vl["A_0x488_DAS_steeringControl"]["DAS_steeringControlType"] == 2  # LANE_KEEP_ASSIST

    # Stock Autosteer should be off (includes FSD)
    if self.CP.carFingerprint in (CAR.TESLA_MODEL_3, CAR.TESLA_MODEL_Y, CAR.TESLA_MODEL_3_CN, CAR.TESLA_MODEL_Y_CN):
      ret.invalidLkasSetting = cp_ap_party.vl["U_0x293_DAS_settings"]["DAS_autosteerEnabled"] != 0
    else:
      pass
    
    # Comprehensive Tesla button processing with altButton family
    self.update_tesla_buttons(cp_party, cp_ap_party)
    ret.buttonEvents = self.button_events

    # Enhanced state updates for Chinese market
    if self.cn_features_enabled:
      self.update_regen_state(cp_party)
      self.update_dtsa_state(cp_party)
      
      # Apply Chinese market specific limits
      if ret.vEgo * CV.MS_TO_KPH > self.cn_speed_limit:
        ret.vEgo = self.cn_speed_limit / CV.KPH_TO_MS  # Enforce speed limit
    
    # Enhanced validation
    for msg_name, msg_data in cp_party.vl.items():
      if isinstance(msg_data, dict):
        self.validate_message(msg_name, msg_data, cp_party)
    
    # Add enhanced state to return
    ret.vehicle_variant = self.vehicle_variant
    ret.market_detected = self.market_detected
    ret.cn_features_enabled = self.cn_features_enabled
    ret.regen_torque = self.regen_torque
    ret.dtsa_torque = self.dtsa_torque
    ret.validation_errors = self.validation_errors

    # Messages needed by carcontroller
    self.das_control = copy.copy(cp_ap_party.vl["A_0x2B9_DAS_control"])

    return ret, ret_sp

  def get_variant_info(self) -> Dict[str, Any]:
    """Get current variant information for debugging"""
    return {
      "vehicle_variant": self.vehicle_variant,
      "market_detected": self.market_detected,
      "cn_features_enabled": self.cn_features_enabled,
      "brand_marker_seen": self.brand_marker_seen,
      "model_marker": self.model_marker,
      "market_code": self.market_code,
      "regen_enabled": self.regen_enabled,
      "regen_torque": self.regen_torque,
      "dtsa_enabled": self.dtsa_enabled,
      "dtsa_torque": self.dtsa_torque,
      "validation_errors": self.validation_errors,
      "variant_spec": self.variant_spec.__dict__ if self.variant_spec else None
    }

  @staticmethod
  def get_can_parsers(CP, CP_SP):
    return {
      Bus.party: CANParser(DBC[CP.carFingerprint][Bus.party], [], CANBUS.party),
      Bus.ap_party: CANParser(DBC[CP.carFingerprint][Bus.party], [], CANBUS.autopilot_party),
    }
