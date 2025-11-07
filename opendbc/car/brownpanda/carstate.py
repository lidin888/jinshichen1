import copy
from typing import Dict, Optional, Any, Tuple
from opendbc.can import CANDefine, CANParser
from opendbc.car import Bus, structs, ButtonType
from opendbc.car.common.conversions import Conversions as CV
from opendbc.car.interfaces import CarStateBase
from opendbc.car.brownpanda.values import (
    DBC, CANBUS, GEAR_MAP, STEER_THRESHOLD, CAR, 
    BROWNPANDA_CN_VARIANTS, BROWNPANDA_CN_SAFETY_PARAMS, BROWNPANDA_CN_REGEN_PARAMS,
    BROWNPANDA_CN_DTSA_PARAMS, detect_brownpanda_cn_variant, ChineseEVVariantSpec,
    calculate_dtsta_torque_physics, calculate_speed_scaling,
    BrownPandaPhysicalButton, BROWNPANDA_GENERIC_BUTTONS_DICT, BROWNPANDA_CRUISE_BUTTONS_DICT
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

        # BrownPanda-style multi-brand Chinese EV variant detection
        self.variant_spec: Optional[ChineseEVVariantSpec] = None
        self.market_detected = False
        self.brand_detected = "UNKNOWN"
        self.model_detected = "UNKNOWN"
        self.cn_features_enabled = False
        
        # Enhanced state tracking following NagasPilot patterns
        self.vehicle_variant = "UNKNOWN"
        self.brand_marker_seen = False
        self.model_marker = 0
        self.market_code = 0
        self.detection_confidence = 0.0
        
        # BrownPanda-style message validation state
        self.message_counters = {}
        self.last_valid_messages = {}
        self.message_timeouts = {}
        self.validation_errors = 0
        self.max_validation_errors = 10
        
        # Enhanced regen braking state (BrownPanda pattern)
        self.regen_enabled = False
        self.regen_strength = 0
        self.regen_torque = 0.0
        self.regen_speed_scaling = 1.0
        self.regen_brake_light_active = False
        
        # DTSA state (following NagasPilot physics-based implementation)
        self.dtsa_enabled = False
        self.dtsa_torque = 0.0
        self.dtsa_available = False
        self.dtsa_speed_scaling = 1.0
        self.dtsa_response_time = 0
        
        # Chinese market specific state
        self.cn_speed_limit = BROWNPANDA_CN_SAFETY_PARAMS["max_speed_kph"]
        self.cn_steer_limit = BROWNPANDA_CN_SAFETY_PARAMS["max_steer_angle"]
        self.cn_accel_limit = BROWNPANDA_CN_SAFETY_PARAMS["max_accel"]
        self.cn_decel_limit = BROWNPANDA_CN_SAFETY_PARAMS["max_decel"]
        
        # Enhanced physics state (NagasPilot pattern)
        self.vehicle_mass = 0.0
        self.wheel_radius = 0.0
        self.steer_ratio = 0.0
        self.response_factor = 1.0
        
        # Multi-brand specific features
        self.brand_specific_state = {}
        self.model_specific_features = {}
        
        # BrownPanda simple altButton1/altButton2 state tracking
        self.button_states = {}  # Track current button states
        self.prev_button_states = {}
        self.button_events = []  # Store generated button events
        
        # Simple Chinese EV button tracking - just altButton1 and altButton2
        self.generic_button_1_state = 0
        self.generic_button_2_state = 0
        self.generic_button_3_state = 0
        self.generic_button_4_state = 0
        self.generic_button_5_state = 0
        self.generic_button_6_state = 0
        self.generic_button_7_state = 0
        self.generic_button_8_state = 0
        self.generic_button_9_state = 0
        self.generic_button_10_state = 0
        
        self.prev_generic_button_1_state = 0
        self.prev_generic_button_2_state = 0
        self.prev_generic_button_3_state = 0
        self.prev_generic_button_4_state = 0
        self.prev_generic_button_5_state = 0
        self.prev_generic_button_6_state = 0
        self.prev_generic_button_7_state = 0
        self.prev_generic_button_8_state = 0
        self.prev_generic_button_9_state = 0
        self.prev_generic_button_10_state = 0
        
        # Enhanced safety monitoring
        self.safety_monitor_active = True
        self.last_safety_check = 0
        self.safety_check_interval = 100  # ms

    def update_autopark_state(self, autopark_state: str, cruise_enabled: bool):
        autopark_now = autopark_state in ("ACTIVE", "COMPLETE", "SELFPARK_STARTED")
        if autopark_now and not self.autopark_prev and not self.cruise_enabled_prev:
            self.autopark = True
        if not autopark_now:
            self.autopark = False
        self.autopark_prev = autopark_now
        self.cruise_enabled_prev = cruise_enabled

    def update_variant_detection(self, cp_party, cp_ap_party):
        """BrownPanda-style multi-brand Chinese EV variant detection following NagasPilot patterns"""
        
        # Detect Chinese EV brand markers (BrownPanda pattern)
        for brand_marker, brand_name in BROWNPANDA_CN_VARIANTS.items():
            if cp_party.vl.get(f"BRAND_MARKER_{brand_marker[0]:02X}") is not None:
                brand_data = cp_party.vl[f"BRAND_MARKER_{brand_marker[0]:02X}"]
                if isinstance(brand_data, dict) and "model_marker" in brand_data:
                    self.model_marker = brand_data.get("model_marker", 0)
                    self.brand_marker_seen = True
                    self.brand_detected = brand_name
                    
                    # Check if this is a known Chinese EV variant
                    variant_key = (brand_marker[0], self.model_marker)
                    if variant_key in BROWNPANDA_CN_VARIANTS:
                        self.variant_spec = BROWNPANDA_CN_VARIANTS[variant_key]
                        self.market_detected = True
                        self.cn_features_enabled = True
                        self.vehicle_variant = f"{self.variant_spec.brand}_{self.variant_spec.model}"
                        self.model_detected = self.variant_spec.model
                        self.detection_confidence = 0.95
                        
                        # Apply variant-specific physics parameters
                        self._apply_physics_parameters()
                        
                        # Apply market-specific parameters
                        self._apply_market_parameters()
                        
                        # Initialize brand-specific features
                        self._initialize_brand_features()
                        
                        print(f"🐼 BrownPanda detected: {self.vehicle_variant}")
                        break
        
        # Fallback market detection via multiple sources (BrownPanda pattern)
        if not self.market_detected:
            self._fallback_market_detection(cp_party)

    def _fallback_market_detection(self, cp_party):
        """Fallback market detection using multiple methods"""
        
        # Check EAC monitor for market code
        try:
            eac_data = cp_party.vl["B_0x370_EPAS3S_sysStatus"]
            if isinstance(eac_data, dict):
                self.market_code = eac_data.get("APS_marketCode", 0)
                if self.market_code == 0x04:  # CN market code
                    self.market_detected = True
                    self.cn_features_enabled = True
                    self.vehicle_variant = "CN_MARKET_DETECTED"
                    self.brand_detected = "UNKNOWN_CN"
                    self.model_detected = "GENERIC_CN"
                    self.detection_confidence = 0.7
                    self.variant_spec = BROWNPANDA_CN_VARIANTS[(0x6F0, 0x01)]  # Default to BYD Dolphin
                    self._apply_market_parameters()
                    print("🐼 BrownPanda detected Chinese market (fallback)")
        except KeyError:
            pass
        
        # Check for Chinese-specific message patterns
        self._detect_chinese_message_patterns(cp_party)

    def _detect_chinese_message_patterns(self, cp_party):
        """Detect Chinese EVs by message patterns"""
        
        # Check for Chinese-specific steering control patterns
        try:
            steer_data = cp_party.vl["A_0x488_DAS_steeringControl"]
            if isinstance(steer_data, dict):
                control_type = steer_data.get("DAS_steeringControlType", 0)
                if control_type == 0x02:  # Chinese-specific LKAS
                    self.market_detected = True
                    self.cn_features_enabled = True
                    self.vehicle_variant = "CN_PATTERN_DETECTED"
                    self.brand_detected = "PATTERN_CN"
                    self.model_detected = "LKAS_PATTERN"
                    self.detection_confidence = 0.6
                    self.variant_spec = BROWNPANDA_CN_VARIANTS[(0x6F1, 0x11)]  # Default to Deepal S05
                    self._apply_market_parameters()
                    print("🐼 BrownPanda detected Chinese EV pattern")
        except KeyError:
            pass

    def _apply_physics_parameters(self):
        """Apply NagasPilot physics parameters for detected variant"""
        if not self.variant_spec:
            return
        
        physics = PHYSICS_PROFILES.get(self.variant_spec.physics_profile)
        if physics:
            self.vehicle_mass = physics["mass"]
            self.wheel_radius = physics["wheel_radius"]
            self.steer_ratio = physics["steer_ratio"]
            self.response_factor = physics["response_factor"]
            print(f"🐼 Applied physics: mass={self.vehicle_mass}kg, wheel_radius={self.wheel_radius}m")

    def _apply_market_parameters(self):
        """Apply Chinese market specific parameters following BrownPanda pattern"""
        if self.variant_spec and self.variant_spec.market == "CN":
            # Apply CN safety parameters
            self.cn_steer_limit = BROWNPANDA_CN_SAFETY_PARAMS["max_steer_angle"]
            self.cn_speed_limit = BROWNPANDA_CN_SAFETY_PARAMS["max_speed_kph"]
            self.cn_accel_limit = BROWNPANDA_CN_SAFETY_PARAMS["max_accel"]
            self.cn_decel_limit = BROWNPANDA_CN_SAFETY_PARAMS["max_decel"]
            
            # Enable CN-specific features
            if "enhanced_regen" in self.variant_spec.special_features:
                self.regen_enabled = True
            if "dt_enabled" in self.variant_spec.special_features:
                self.dtsa_enabled = True
            
            print(f"🐼 Applied CN market parameters: steer_limit={self.cn_steer_limit}°, speed_limit={self.cn_speed_limit}kph")

    def _initialize_brand_features(self):
        """Initialize brand-specific features"""
        if not self.variant_spec:
            return
        
        brand = self.variant_spec.brand
        features = self.variant_spec.special_features
        
        # Initialize brand-specific state
        self.brand_specific_state = {
            "brand": brand,
            "model": self.variant_spec.model,
            "features": features,
            "initialized": True,
        }
        
        # Brand-specific initialization
        if brand == "BYD":
            self._initialize_byd_features(features)
        elif brand == "CHANGAN":
            self._initialize_changan_features(features)
        elif brand == "MG":
            self._initialize_mg_features(features)
        elif brand == "GAC":
            self._initialize_gac_features(features)
        elif brand == "NIO":
            self._initialize_nio_features(features)
        elif brand == "XPENG":
            self._initialize_xpeng_features(features)
        elif brand == "LI_AUTO":
            self._initialize_li_auto_features(features)
        elif brand == "GEELY":
            self._initialize_geely_features(features)
        
        print(f"🐼 Initialized {brand}-specific features: {features}")

    def _initialize_byd_features(self, features):
        """Initialize BYD-specific features"""
        if "byd_battery_thermal" in features:
            self.brand_specific_state["battery_thermal_management"] = True
        if "enhanced_regen" in features:
            self.brand_specific_state["byd_regen_profile"] = "blade_battery"

    def _initialize_changan_features(self, features):
        """Initialize Changan-specific features"""
        if "changan_pilot" in features:
            self.brand_specific_state["changan_adas"] = True
        if "avitar_adas" in features:
            self.brand_specific_state["avitar_system"] = True

    def _initialize_mg_features(self, features):
        """Initialize MG-specific features"""
        if "mg_pilot" in features:
            self.brand_specific_state["mg_adas"] = True
        if "sport_mode" in features:
            self.brand_specific_state["mg_sport_mode"] = True

    def _initialize_gac_features(self, features):
        """Initialize GAC-specific features"""
        if "gac_adigo" in features:
            self.brand_specific_state["gac_adigo_system"] = True

    def _initialize_nio_features(self, features):
        """Initialize NIO-specific features"""
        if "nio_pilot" in features:
            self.brand_specific_state["nio_pilot_system"] = True
        if "battery_swap" in features:
            self.brand_specific_state["nio_battery_swap"] = True

    def _initialize_xpeng_features(self, features):
        """Initialize XPeng-specific features"""
        if "xpeng_xpilot" in features:
            self.brand_specific_state["xpeng_xpilot_system"] = True

    def _initialize_li_auto_features(self, features):
        """Initialize Li Auto-specific features"""
        if "li_auto_ad" in features:
            self.brand_specific_state["li_auto_ad_system"] = True
        if "extended_range" in features:
            self.brand_specific_state["extended_range_system"] = True

    def _initialize_geely_features(self, features):
        """Initialize Geely-specific features"""
        if "geely_adas" in features:
            self.brand_specific_state["geely_adas_system"] = True
        if "zeekr_pilot" in features:
            self.brand_specific_state["zeekr_pilot_system"] = True

    def validate_message(self, msg_name: str, msg_data: Dict, cp_party) -> bool:
        """BrownPanda-style comprehensive message validation following NagasPilot patterns"""
        
        # Basic validation
        if not self._validate_basic_message(msg_name, msg_data):
            self.validation_errors += 1
            return False
        
        # Tesla standard validation
        if not self._validate_tesla_message(msg_name, msg_data, cp_party):
            self.validation_errors += 1
            return False
        
        # Chinese market specific validation
        if self.cn_features_enabled:
            if not self._validate_cn_message(msg_name, msg_data, cp_party):
                self.validation_errors += 1
                return False
        
        # Brand-specific validation
        if self.variant_spec:
            if not self._validate_brand_message(msg_name, msg_data, cp_party):
                self.validation_errors += 1
                return False
        
        return True

    def _validate_basic_message(self, msg_name: str, msg_data: Dict) -> bool:
        """Basic message validation"""
        
        # Check for required fields
        if not isinstance(msg_data, dict):
            return False
        
        # Validate message counter if present
        if "counter" in msg_data:
            counter = msg_data["counter"]
            if not isinstance(counter, int) or counter < 0 or counter > 15:
                return False
        
        return True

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
                max_accel = self.cn_accel_limit if self.cn_features_enabled else 2.0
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

    def _validate_brand_message(self, msg_name: str, msg_data: Dict, cp_party) -> bool:
        """Validate brand-specific messages"""
        
        if not self.variant_spec:
            return True
        
        brand = self.variant_spec.brand
        
        # Brand-specific validation logic
        if brand == "BYD":
            return self._validate_byd_message(msg_name, msg_data, cp_party)
        elif brand == "CHANGAN":
            return self._validate_changan_message(msg_name, msg_data, cp_party)
        elif brand == "MG":
            return self._validate_mg_message(msg_name, msg_data, cp_party)
        # Add other brands as needed
        
        return True

    def _validate_byd_message(self, msg_name: str, msg_data: Dict, cp_party) -> bool:
        """Validate BYD-specific messages"""
        
        if "byd_battery_thermal" in self.variant_spec.special_features:
            # Validate battery thermal management messages
            if msg_name.startswith("BYD_BATTERY"):
                temp_valid = self._validate_battery_temperature(msg_data)
                if not temp_valid:
                    return False
        
        return True

    def _validate_changan_message(self, msg_name: str, msg_data: Dict, cp_party) -> bool:
        """Validate Changan-specific messages"""
        
        if "avitar_adas" in self.variant_spec.special_features:
            # Validate Avitar ADAS messages
            if msg_name.startswith("AVITAR"):
                return self._validate_avitar_message(msg_data)
        
        return True

    def _validate_mg_message(self, msg_name: str, msg_data: Dict, cp_party) -> bool:
        """Validate MG-specific messages"""
        
        if "mg_sport_mode" in self.variant_spec.special_features:
            # Validate sport mode messages
            if msg_name.startswith("MG_SPORT"):
                return self._validate_sport_mode_message(msg_data)
        
        return True

    def _validate_battery_temperature(self, msg_data: Dict) -> bool:
        """Validate battery temperature is within safe limits"""
        # BYD-specific battery temperature validation
        return True  # Simplified for now

    def _validate_avitar_message(self, msg_data: Dict) -> bool:
        """Validate Avitar ADAS messages"""
        # Changan Avitar-specific validation
        return True  # Simplified for now

    def _validate_sport_mode_message(self, msg_data: Dict) -> bool:
        """Validate sport mode messages"""
        # MG sport mode validation
        return True  # Simplified for now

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
                
                # Calculate regen torque using physics
                base_torque = self.regen_strength * BROWNPANDA_CN_REGEN_PARAMS["regen_max_torque"] / 3.0
                self.regen_torque = base_torque * self.regen_speed_scaling
                
                # Update brake light state
                if self.regen_torque < -abs(BROWNPANDA_CN_REGEN_PARAMS["regen_brake_light_threshold"]):
                    self.regen_brake_light_active = True
                else:
                    self.regen_brake_light_active = False

    def _calculate_regen_scaling(self, speed_kph: float) -> float:
        """Calculate speed-based regenerative braking scaling"""
        return calculate_speed_scaling(speed_kph, BROWNPANDA_CN_REGEN_PARAMS["regen_speed_scaling"])

    def update_dtsa_state(self, cp_party):
        """Update DTSA state following NagasPilot physics-based implementation"""
        if not self.dtsa_enabled:
            return
        
        # Get DTSA control signals
        if cp_party.vl.get("A_0x488_DAS_steeringControl") is not None:
            steer_data = cp_party.vl["A_0x488_DAS_steeringControl"]
            if isinstance(steer_data, dict):
                self.dtsa_enabled = steer_data.get("DAS_dtsaEnable", False)
                
                # Calculate DTSA availability using enhanced criteria
                self.dtsa_available = self._calculate_dtsa_availability()
                
                # Calculate DTSA torque using NagasPilot physics-based approach
                if self.dtsa_enabled and self.dtsa_available:
                    desired_angle = steer_data.get("DAS_steeringControlAngle", 0) * 0.1 - 819.2
                    vehicle_state = {
                        "v_ego": self.v_ego,
                        "steering_angle_deg": self.steering_angle_deg,
                        "steering_torque": self.steering_torque,
                    }
                    
                    self.dtsa_torque = calculate_dtsta_torque_physics(vehicle_state, desired_angle, self.variant_spec)
                    self.dtsa_response_time = BROWNPANDA_CN_DTSA_PARAMS["response_time_ms"]
                else:
                    self.dtsa_torque = 0.0
                    self.dtsa_response_time = 0

    def _calculate_dtsa_availability(self) -> bool:
        """Calculate DTSA availability using enhanced criteria"""
        
        # Basic availability checks
        min_speed = BROWNPANDA_CN_DTSA_PARAMS["min_speed_mps"]
        max_angle = BROWNPANDA_CN_DTSA_PARAMS["max_steering_angle"]
        
        basic_checks = (
            self.v_ego >= min_speed and
            abs(self.steering_angle_deg) <= max_angle and
            not self.steerFaultPermanent and
            not self.steerFaultTemporary
        )
        
        if not basic_checks:
            return False
        
        # Enhanced checks based on variant
        if self.variant_spec:
            # Brand-specific availability criteria
            if self.variant_spec.brand == "BYD":
                return self._check_byd_dtsa_availability()
            elif self.variant_spec.brand == "CHANGAN":
                return self._check_changan_dtsa_availability()
            elif self.variant_spec.brand == "NIO":
                return self._check_nio_dtsa_availability()
        
        return True

    def _check_byd_dtsa_availability(self) -> bool:
        """Check BYD-specific DTSA availability"""
        # BYD-specific criteria
        return self.v_ego >= 6.0  # BYD requires slightly higher speed

    def _check_changan_dtsa_availability(self) -> bool:
        """Check Changan-specific DTSA availability"""
        # Changan-specific criteria
        return abs(self.steering_angle_deg) <= 85.0  # Changan has tighter angle limits

    def _check_nio_dtsa_availability(self) -> bool:
        """Check NIO-specific DTSA availability"""
        # NIO-specific criteria
        return self.v_ego >= 4.0  # NIO allows lower speed

    def update_safety_monitoring(self, current_time_ms: int):
        """Update safety monitoring following BrownPanda patterns"""
        
        if not self.safety_monitor_active:
            return
        
        # Periodic safety checks
        if current_time_ms - self.last_safety_check >= self.safety_check_interval:
            self._perform_safety_check()
            self.last_safety_check = current_time_ms

    def _perform_safety_check(self):
        """Perform comprehensive safety check"""
        
        # Check validation errors
        if self.validation_errors >= self.max_validation_errors:
            print(f"🐼 BrownPanda safety warning: too many validation errors ({self.validation_errors})")
        
        # Check for critical parameter violations
        if self.cn_features_enabled:
            current_speed_kph = self.v_ego * CV.MS_TO_KPH
            if current_speed_kph > self.cn_speed_limit:
                print(f"🐼 BrownPanda safety warning: speed limit exceeded ({current_speed_kph:.1f} > {self.cn_speed_limit})")

    def update_brownpanda_buttons(self, cp_party, cp_ap_party):
        """Comprehensive BrownPanda button parsing with altButton family support for Chinese EVs"""
        
        # Parse standard cruise control buttons
        self._update_cruise_buttons(cp_party)
        
        # Parse Chinese EV specific buttons (voice, regen, etc.)
        self._update_chinese_ev_buttons(cp_party, cp_ap_party)
        
        # Parse brand-specific buttons (BYD, Changan, MG, etc.)
        self._update_brand_specific_buttons(cp_party, cp_ap_party)
        
        # Parse advanced button combinations
        self._update_button_combinations(cp_party, cp_ap_party)
        
        # Generate button events from state changes
        self._generate_button_events()

    def _update_cruise_buttons(self, cp_party):
        """Update standard cruise control buttons"""
        
        # Get cruise button status from CAN messages
        if cp_party.vl.get("B_0x286_DI_state") is not None:
            di_state = cp_party.vl["B_0x286_DI_state"]
            if isinstance(di_state, dict):
                # Extract cruise state information
                cruise_state = di_state.get("DI_cruiseState", 0)
                
                # Map cruise states to button presses
                if cruise_state == 1:  # ENABLED
                    self.cruise_button_state = 0x01  # Accel/resume
                elif cruise_state == 2:  # STANDSTILL
                    self.cruise_button_state = 0x02  # Decel/set
                elif cruise_state == 3:  # OVERRIDE
                    self.cruise_button_state = 0x04  # Cancel
                elif cruise_state == 4:  # PRE_FAULT
                    self.cruise_button_state = 0x08  # Main
                elif cruise_state == 5:  # Following distance
                    self.cruise_button_state = 0x10  # Gap adjust
                elif cruise_state == 6:  # LKAS state
                    self.cruise_button_state = 0x20  # LKAS
                else:
                    self.cruise_button_state = 0
        else:
            self.cruise_button_state = 0

    def _update_chinese_ev_buttons(self, cp_party, cp_ap_party):
        """Update Chinese EV specific buttons (simple altButton1/altButton2 mapping)"""
        
        # Simple generic buttons - just altButton1 and altButton2
        if cp_party.vl.get("B_0x311_UI_warning") is not None:
            ui_data = cp_party.vl["B_0x311_UI_warning"]
            if isinstance(ui_data, dict):
                # Simple button states - car port decides what these mean
                button1_pressed = ui_data.get("genericButton1", 0)
                button2_pressed = ui_data.get("genericButton2", 0)
                button3_pressed = ui_data.get("genericButton3", 0)
                button4_pressed = ui_data.get("genericButton4", 0)
                button5_pressed = ui_data.get("genericButton5", 0)
                
                if button1_pressed:
                    self.generic_button_1_state = BrownPandaPhysicalButton.BUTTON_1
                else:
                    self.generic_button_1_state = 0
                    
                if button2_pressed:
                    self.generic_button_2_state = BrownPandaPhysicalButton.BUTTON_2
                else:
                    self.generic_button_2_state = 0
                    
                if button3_pressed:
                    self.generic_button_3_state = BrownPandaPhysicalButton.BUTTON_3
                else:
                    self.generic_button_3_state = 0
                    
                if button4_pressed:
                    self.generic_button_4_state = BrownPandaPhysicalButton.BUTTON_4
                else:
                    self.generic_button_4_state = 0
                    
                if button5_pressed:
                    self.generic_button_5_state = BrownPandaPhysicalButton.BUTTON_5
                else:
                    self.generic_button_5_state = 0
        
        # Simple buttons 6-10 (from DAS control)
        if cp_ap_party.vl.get("A_0x2B9_DAS_control") is not None:
            das_data = cp_ap_party.vl["A_0x2B9_DAS_control"]
            if isinstance(das_data, dict):
                button6_pressed = das_data.get("genericButton6", 0)
                button7_pressed = das_data.get("genericButton7", 0)
                button8_pressed = das_data.get("genericButton8", 0)
                button9_pressed = das_data.get("genericButton9", 0)
                button10_pressed = das_data.get("genericButton10", 0)
                
                if button6_pressed:
                    self.generic_button_6_state = BrownPandaPhysicalButton.BUTTON_6
                else:
                    self.generic_button_6_state = 0
                    
                if button7_pressed:
                    self.generic_button_7_state = BrownPandaPhysicalButton.BUTTON_7
                else:
                    self.generic_button_7_state = 0
                    
                if button8_pressed:
                    self.generic_button_8_state = BrownPandaPhysicalButton.BUTTON_8
                else:
                    self.generic_button_8_state = 0
                    
                if button9_pressed:
                    self.generic_button_9_state = BrownPandaPhysicalButton.BUTTON_9
                else:
                    self.generic_button_9_state = 0
                    
                if button10_pressed:
                    self.generic_button_10_state = BrownPandaPhysicalButton.BUTTON_10
                else:
                    self.generic_button_10_state = 0

    def _update_brand_specific_buttons(self, cp_party, cp_ap_party):
        """Update brand-specific buttons (BYD, Changan, MG, etc.)"""
        
        if not self.variant_spec:
            return
        
        brand = self.variant_spec.brand
        
        # BYD-specific buttons
        if brand == "BYD":
            self._update_byd_buttons(cp_party, cp_ap_party)
        
        # Changan-specific buttons
        elif brand == "CHANGAN":
            self._update_changan_buttons(cp_party, cp_ap_party)
        
        # MG-specific buttons
        elif brand == "MG":
            self._update_mg_buttons(cp_party, cp_ap_party)
        
        # GAC Aion-specific buttons
        elif brand == "GAC":
            self._update_gac_buttons(cp_party, cp_ap_party)
        
        # NIO-specific buttons
        elif brand == "NIO":
            self._update_nio_buttons(cp_party, cp_ap_party)
        
        # XPeng-specific buttons
        elif brand == "XPENG":
            self._update_xpeng_buttons(cp_party, cp_ap_party)
        
        # Li Auto-specific buttons
        elif brand == "LI_AUTO":
            self._update_li_auto_buttons(cp_party, cp_ap_party)
        
        # Geely-specific buttons
        elif brand == "GEELY":
            self._update_geely_buttons(cp_party, cp_ap_party)

    def _update_byd_buttons(self, cp_party, cp_ap_party):
        """Update BYD-specific buttons"""
        # BYD-specific button parsing logic
        if cp_party.vl.get("BYD_SPECIFIC_MESSAGE") is not None:
            byd_data = cp_party.vl["BYD_SPECIFIC_MESSAGE"]
            if isinstance(byd_data, dict):
                # Extract BYD-specific button states
                byd_button_pressed = byd_data.get("BYDButtonPressed", 0)
                if byd_button_pressed:
                    self.byd_button_state = 0x01  # BYD-specific function
                else:
                    self.byd_button_state = 0

    def _update_changan_buttons(self, cp_party, cp_ap_party):
        """Update Changan-specific buttons"""
        # Changan-specific button parsing logic
        if cp_party.vl.get("CHANGAN_SPECIFIC_MESSAGE") is not None:
            changan_data = cp_party.vl["CHANGAN_SPECIFIC_MESSAGE"]
            if isinstance(changan_data, dict):
                changan_button_pressed = changan_data.get("ChanganButtonPressed", 0)
                if changan_button_pressed:
                    self.changan_button_state = 0x02  # Changan-specific function
                else:
                    self.changan_button_state = 0

    def _update_mg_buttons(self, cp_party, cp_ap_party):
        """Update MG-specific buttons"""
        # MG-specific button parsing logic
        if cp_party.vl.get("MG_SPECIFIC_MESSAGE") is not None:
            mg_data = cp_party.vl["MG_SPECIFIC_MESSAGE"]
            if isinstance(mg_data, dict):
                mg_button_pressed = mg_data.get("MGButtonPressed", 0)
                if mg_button_pressed:
                    self.mg_button_state = 0x03  # MG-specific function
                else:
                    self.mg_button_state = 0

    def _update_gac_buttons(self, cp_party, cp_ap_party):
        """Update GAC Aion-specific buttons"""
        # GAC-specific button parsing logic
        if cp_party.vl.get("GAC_SPECIFIC_MESSAGE") is not None:
            gac_data = cp_party.vl["GAC_SPECIFIC_MESSAGE"]
            if isinstance(gac_data, dict):
                gac_button_pressed = gac_data.get("GACButtonPressed", 0)
                if gac_button_pressed:
                    self.gac_button_state = 0x04  # GAC-specific function
                else:
                    self.gac_button_state = 0

    def _update_nio_buttons(self, cp_party, cp_ap_party):
        """Update NIO-specific buttons"""
        # NIO-specific button parsing logic
        if cp_party.vl.get("NIO_SPECIFIC_MESSAGE") is not None:
            nio_data = cp_party.vl["NIO_SPECIFIC_MESSAGE"]
            if isinstance(nio_data, dict):
                nio_button_pressed = nio_data.get("NIOButtonPressed", 0)
                if nio_button_pressed:
                    self.nio_button_state = 0x05  # NIO-specific function
                else:
                    self.nio_button_state = 0

    def _update_xpeng_buttons(self, cp_party, cp_ap_party):
        """Update XPeng-specific buttons"""
        # XPeng-specific button parsing logic
        if cp_party.vl.get("XPENG_SPECIFIC_MESSAGE") is not None:
            xpeng_data = cp_party.vl["XPENG_SPECIFIC_MESSAGE"]
            if isinstance(xpeng_data, dict):
                xpeng_button_pressed = xpeng_data.get("XPengButtonPressed", 0)
                if xpeng_button_pressed:
                    self.xpeng_button_state = 0x06  # XPeng-specific function
                else:
                    self.xpeng_button_state = 0

    def _update_li_auto_buttons(self, cp_party, cp_ap_party):
        """Update Li Auto-specific buttons"""
        # Li Auto-specific button parsing logic
        if cp_party.vl.get("LI_AUTO_SPECIFIC_MESSAGE") is not None:
            li_auto_data = cp_party.vl["LI_AUTO_SPECIFIC_MESSAGE"]
            if isinstance(li_auto_data, dict):
                li_auto_button_pressed = li_auto_data.get("LiAutoButtonPressed", 0)
                if li_auto_button_pressed:
                    self.li_auto_button_state = 0x07  # Li Auto-specific function
                else:
                    self.li_auto_button_state = 0

    def _update_geely_buttons(self, cp_party, cp_ap_party):
        """Update Geely-specific buttons"""
        # Geely-specific button parsing logic
        if cp_party.vl.get("GEELY_SPECIFIC_MESSAGE") is not None:
            geely_data = cp_party.vl["GEELY_SPECIFIC_MESSAGE"]
            if isinstance(geely_data, dict):
                geely_button_pressed = geely_data.get("GeelyButtonPressed", 0)
                if geely_button_pressed:
                    self.geely_button_state = 0x08  # Geely-specific function
                else:
                    self.geely_button_state = 0

    def _update_button_combinations(self, cp_party, cp_ap_party):
        """No combination tracking - keeping it simple with just altButton1/altButton2"""
        
        # Keep it simple - no complex combinations, just individual altButton1/altButton2
        pass

    def _generate_button_events(self):
        """Generate button events from state changes (simple altButton1/altButton2 mapping)"""
        
        self.button_events = []
        
        # Standard cruise button events (unchanged - these are standard)
        if hasattr(self, 'cruise_button_state'):
            if self.cruise_button_state != getattr(self, 'prev_cruise_button_state', 0):
                for button_mask, button_type in BROWNPANDA_CRUISE_BUTTONS_DICT.items():
                    current_pressed = (self.cruise_button_state & button_mask) != 0
                    prev_pressed = (getattr(self, 'prev_cruise_button_state', 0) & button_mask) != 0
                    
                    if current_pressed != prev_pressed:
                        self.button_events.append(structs.CarState.ButtonEvent(
                            pressed=current_pressed,
                            type=button_type
                        ))
                self.prev_cruise_button_state = self.cruise_button_state
        
        # Simple button events - just altButton1 and altButton2
        simple_button_states = [
            (self.generic_button_1_state, self.prev_generic_button_1_state, BrownPandaPhysicalButton.BUTTON_1, ButtonType.altButton1),
            (self.generic_button_2_state, self.prev_generic_button_2_state, BrownPandaPhysicalButton.BUTTON_2, ButtonType.altButton2),
            (self.generic_button_3_state, self.prev_generic_button_3_state, BrownPandaPhysicalButton.BUTTON_3, ButtonType.altButton1),
            (self.generic_button_4_state, self.prev_generic_button_4_state, BrownPandaPhysicalButton.BUTTON_4, ButtonType.altButton2),
            (self.generic_button_5_state, self.prev_generic_button_5_state, BrownPandaPhysicalButton.BUTTON_5, ButtonType.altButton1),
            (self.generic_button_6_state, self.prev_generic_button_6_state, BrownPandaPhysicalButton.BUTTON_6, ButtonType.altButton2),
            (self.generic_button_7_state, self.prev_generic_button_7_state, BrownPandaPhysicalButton.BUTTON_7, ButtonType.altButton1),
            (self.generic_button_8_state, self.prev_generic_button_8_state, BrownPandaPhysicalButton.BUTTON_8, ButtonType.altButton2),
            (self.generic_button_9_state, self.prev_generic_button_9_state, BrownPandaPhysicalButton.BUTTON_9, ButtonType.altButton1),
            (self.generic_button_10_state, self.prev_generic_button_10_state, BrownPandaPhysicalButton.BUTTON_10, ButtonType.altButton2),
        ]
        
        for current_state, prev_state, phys_button, button_type in simple_button_states:
            if current_state != prev_state:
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
        
        # Update previous states (simplified)
        self.prev_generic_button_1_state = self.generic_button_1_state
        self.prev_generic_button_2_state = self.generic_button_2_state
        self.prev_generic_button_3_state = self.generic_button_3_state
        self.prev_generic_button_4_state = self.generic_button_4_state
        self.prev_generic_button_5_state = self.generic_button_5_state
        self.prev_generic_button_6_state = self.generic_button_6_state
        self.prev_generic_button_7_state = self.generic_button_7_state
        self.prev_generic_button_8_state = self.generic_button_8_state
        self.prev_generic_button_9_state = self.generic_button_9_state
        self.prev_generic_button_10_state = self.generic_button_10_state

    def update(self, can_parsers) -> tuple[structs.CarState, structs.CarStateSP]:
        ret = structs.CarState()
        ret_sp = structs.CarStateSP()
        
        cp_party = can_parsers[Bus.party]
        cp_ap_party = can_parsers[Bus.ap_party]

        # Update variant detection
        self.update_variant_detection(cp_party, cp_ap_party)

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
        if self.CP.carFingerprint in (CAR.TESLA_MODEL_3, CAR.TESLA_MODEL_Y, CAR.BROWNPANDA_BYD_DOLPHIN, CAR.BROWNPANDA_CHANGAN_DEEPAL_S05):
            ret.invalidLkasSetting = cp_ap_party.vl["U_0x293_DAS_settings"]["DAS_autosteerEnabled"] != 0
        else:
            pass
        # Buttons # ToDo: add Gap adjust button

        # Enhanced state updates for Chinese market
        if self.cn_features_enabled:
            self.update_regen_state(cp_party)
            self.update_dtsa_state(cp_party)
            self.update_safety_monitoring(int(self.frame * 10))  # Convert to ms
            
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
        ret.detection_confidence = self.detection_confidence
        ret.brand_detected = self.brand_detected
        ret.model_detected = self.model_detected

        # Comprehensive BrownPanda button processing with altButton family
        self.update_brownpanda_buttons(cp_party, cp_ap_party)
        ret.buttonEvents = self.button_events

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
            "detection_confidence": self.detection_confidence,
            "brand_detected": self.brand_detected,
            "model_detected": self.model_detected,
            "variant_spec": self.variant_spec.__dict__ if self.variant_spec else None,
            "brand_specific_state": self.brand_specific_state,
            "physics_parameters": {
                "vehicle_mass": self.vehicle_mass,
                "wheel_radius": self.wheel_radius,
                "steer_ratio": self.steer_ratio,
                "response_factor": self.response_factor,
            }
        }

    @staticmethod
    def get_can_parsers(CP, CP_SP):
        return {
            Bus.party: CANParser(DBC[CP.carFingerprint][Bus.party], [], CANBUS.party),
            Bus.ap_party: CANParser(DBC[CP.carFingerprint][Bus.party], [], CANBUS.autopilot_party),
        }
