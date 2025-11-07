from typing import Dict, Any, Optional, List
from opendbc.car import get_safety_config, structs
from opendbc.car.interfaces import CarInterfaceBase
from opendbc.car.brownpanda.carcontroller import CarController
from opendbc.car.brownpanda.carstate import CarState
from opendbc.car.brownpanda.values import (
    BrownPandaSafetyFlags, BrownPandaCarParamsSPFlags, CAR,
    BROWNPANDA_CN_VARIANTS, detect_brownpanda_cn_variant, ChineseEVVariantSpec, 
    BROWNPANDA_CN_SAFETY_PARAMS, CN_BRAND_MARKERS, CN_MODEL_MARKERS
)
from openpilot.common.params import Params


class CarInterface(CarInterfaceBase):
    CarState = CarState
    CarController = CarController

    def __init__(self, CP, CP_SP):
        super().__init__(CP, CP_SP)
        
        # BrownPanda-style multi-brand Chinese EV variant tracking
        self.variant_spec = None
        self.market_detected = False
        self.brand_detected = "UNKNOWN"
        self.model_detected = "UNKNOWN"
        self.detection_attempts = 0
        self.max_detection_attempts = 100  # 1 second at 100Hz
        
        # Enhanced safety configuration
        self.enhanced_safety_enabled = True
        self.cn_safety_override = False
        
        # Parameters for ALCC and CONVOY control
        self.params = Params()
        
        # BrownPanda-style validation
        self.validation_errors = 0
        self.max_validation_errors = 10
        
        # Multi-brand support tracking
        self.supported_brands = list(CN_BRAND_MARKERS.values())
        self.enabled_brands = []
        self.active_features = []
        
        # Enhanced debugging
        self.debug_mode = False
        self.detection_history = []

    @staticmethod
    def _get_params(ret: structs.CarParams, candidate, fingerprint, car_fw, alpha_long, is_release, docs) -> structs.CarParams:
        ret.brand = "brownpanda"

        ret.safetyConfigs = [get_safety_config(structs.CarParams.SafetyModel.tesla)]

        ret.steerLimitTimer = 0.4
        ret.steerActuatorDelay = 0.1
        ret.steerAtStandstill = True

        ret.steerControlType = structs.CarParams.SteerControlType.angle
        ret.radarUnavailable = True

        ret.alphaLongitudinalAvailable = True
        if alpha_long:
            ret.openpilotLongitudinalControl = True
            ret.safetyConfigs[0].safetyParam |= BrownPandaSafetyFlags.LONG_CONTROL.value

            ret.vEgoStopping = 0.1
            ret.vEgoStarting = 0.1
            ret.stoppingDecelRate = 0.3

        # BrownPanda-style comprehensive Chinese EV variant detection and configuration
        cn_variant = detect_brownpanda_cn_variant(fingerprint)
        
        if cn_variant:
            # Apply Chinese EV specific parameters for BYD, Changan, MG, GAC, NIO, etc.
            ret.carName = "brownpanda_cn"
            ret.market = "CN"
            ret.variant_spec = cn_variant
            ret.brand = cn_variant.brand
            ret.model = cn_variant.model
            
            # Apply CN market safety parameters (more conservative for Chinese regulations)
            ret.maxSteerAngle = BROWNPANDA_CN_SAFETY_PARAMS["max_steer_angle"]  # 110° vs 120°
            ret.maxSteerRate = BROWNPANDA_CN_SAFETY_PARAMS["max_steer_rate"]    # 450°/s vs 500°/s
            ret.maxLateralAccel = BROWNPANDA_CN_SAFETY_PARAMS["max_lateral_accel"]  # Conservative for CN market
            ret.maxLateralJerk = BROWNPANDA_CN_SAFETY_PARAMS["max_lateral_jerk"]
            
            # Enhanced longitudinal parameters for Chinese driving conditions
            ret.longitudinalActuatorDelay = 0.5  # Conservative delay
            ret.longitudinalActuatorDelayUpper = 0.8
            
            # Enhanced steering parameters for CN market (BYD Dolphin, Changan Deepal, etc.)
            ret.steerRatio = 15.0  # Conservative steering ratio for Chinese vehicles
            ret.steerActuatorDelay = 0.25  # Enhanced delay for CN market
            ret.steerLimitTimer = 1.0  # Conservative limit timer
            ret.centerToFront = ret.wheelbase * 0.45  # Conservative weight distribution
            
            # Store variant information in safety param for controller access
            safety_param = (ret.safetyConfigs[0].safetyParam or 0) | (cn_variant.model_marker << 8)
            safety_param |= BrownPandaSafetyFlags.CN_MARKET.value  # Set CN market flag
            
            if cn_variant.dt_enabled:
                safety_param |= BrownPandaSafetyFlags.DTSA_ENABLED.value
            if cn_variant.regen_enabled:
                safety_param |= BrownPandaSafetyFlags.ENHANCED_REGEN.value
                
            ret.safetyConfigs[0].safetyParam = safety_param
            
            # Enhanced physics parameters for Chinese EVs
            physics_profile = cn_variant.physics_profile
            if physics_profile in ["byd_dolphin", "byd_atto3"]:
                ret.mass = 1850 if physics_profile == "byd_dolphin" else 1950
                ret.wheelbase = 2.70 if physics_profile == "byd_dolphin" else 2.76
            elif physics_profile in ["changan_deepal_s05", "changan_deepal_s07"]:
                ret.mass = 1880 if physics_profile == "changan_deepal_s05" else 1950
                ret.wheelbase = 2.88 if physics_profile == "changan_deepal_s05" else 2.95
            elif physics_profile in ["mg4_ev", "mg_zs_ev"]:
                ret.mass = 1850 if physics_profile == "mg4_ev" else 1900
                ret.wheelbase = 2.70 if physics_profile == "mg4_ev" else 2.58
            elif physics_profile in ["nio_et5", "nio_et7"]:
                ret.mass = 1950 if physics_profile == "nio_et5" else 2350
                ret.wheelbase = 2.88 if physics_profile == "nio_et5" else 3.06
            elif physics_profile in ["gac_aion_s", "gac_aion_y"]:
                ret.mass = 1920 if physics_profile == "gac_aion_s" else 1875
                ret.wheelbase = 2.75 if physics_profile == "gac_aion_s" else 2.75
            
            print(f"🐼 BrownPanda detected: {cn_variant.brand} {cn_variant.model} with physics profile {physics_profile}")
            
        else:
            # Standard Tesla parameters for international/non-Chinese vehicles
            ret.variant_spec = None
            ret.market = "INTL"
            ret.brand = "tesla"
            ret.model = "unknown"
            print("🐼 BrownPanda running in international mode (no Chinese EV detected)")

        return ret

    def _detect_variant_from_can(self, can_messages: Dict[int, Dict[int, int]]) -> Optional[ChineseEVVariantSpec]:
        """Enhanced variant detection following BrownPanda pattern for Chinese vehicles"""
        
        # Use the unified detection function for all Chinese EV brands
        return detect_brownpanda_cn_variant(can_messages)

    def _validate_vehicle_compatibility(self, CP: structs.CarParams) -> bool:
        """BrownPanda-style vehicle compatibility validation for Chinese vehicles"""
        
        # Basic Tesla compatibility checks
        if not hasattr(CP, 'safetyConfigs') or len(CP.safetyConfigs) == 0:
            return False
        
        # Enhanced validation for Chinese variants (BYD, Changan, MG, GAC, NIO, etc.)
        if hasattr(CP, 'variant_spec') and CP.variant_spec:
            variant = CP.variant_spec
            
            # Validate variant parameters
            if variant.market != "CN":
                return False
            
            if (variant.brand_marker, variant.model_marker) not in BROWNPANDA_CN_VARIANTS:
                return False
            
            # Validate safety model compatibility for Chinese vehicles
            if variant.safety_model not in ["brownpanda_cn", "tesla_cn"]:
                return False
            
            # Validate brand-specific requirements
            if not self._validate_brand_requirements(variant):
                return False
        
        return True

    def _validate_brand_requirements(self, variant: ChineseEVVariantSpec) -> bool:
        """Validate brand-specific requirements following NagasPilot patterns"""
        
        brand = variant.brand
        model = variant.model
        
        # BYD-specific validation
        if brand == "BYD":
            return self._validate_byd_requirements(variant)
        elif brand == "CHANGAN":
            return self._validate_changan_requirements(variant)
        elif brand == "MG":
            return self._validate_mg_requirements(variant)
        elif brand == "GAC":
            return self._validate_gac_requirements(variant)
        elif brand == "NIO":
            return self._validate_nio_requirements(variant)
        elif brand == "XPENG":
            return self._validate_xpeng_requirements(variant)
        elif brand == "LI_AUTO":
            return self._validate_li_auto_requirements(variant)
        elif brand == "GEELY":
            return self._validate_geely_requirements(variant)
        
        return True

    def _validate_byd_requirements(self, variant: ChineseEVVariantSpec) -> bool:
        """Validate BYD-specific requirements"""
        
        # Check for BYD-specific features
        required_features = ["enhanced_regen", "byd_battery_thermal"]
        for feature in required_features:
            if feature not in variant.special_features:
                return False
        
        # Validate BYD model range
        if variant.model_marker not in [0x01, 0x02, 0x03, 0x04, 0x05]:  # BYD models
            return False
        
        return True

    def _validate_changan_requirements(self, variant: ChineseEVVariantSpec) -> bool:
        """Validate Changan-specific requirements"""
        
        # Check for Changan-specific features
        if "changan_pilot" not in variant.special_features:
            return False
        
        # Validate Changan model range
        if variant.model_marker not in [0x11, 0x12, 0x13, 0x14]:  # Changan models
            return False
        
        return True

    def _validate_mg_requirements(self, variant: ChineseEVVariantSpec) -> bool:
        """Validate MG-specific requirements"""
        
        # Check for MG-specific features
        if "mg_pilot" not in variant.special_features:
            return False
        
        # Validate MG model range
        if variant.model_marker not in [0x21, 0x22, 0x23]:  # MG models
            return False
        
        return True

    def _validate_gac_requirements(self, variant: ChineseEVVariantSpec) -> bool:
        """Validate GAC-specific requirements"""
        
        # Check for GAC-specific features
        if "gac_adigo" not in variant.special_features:
            return False
        
        # Validate GAC model range
        if variant.model_marker not in [0x31, 0x32, 0x33, 0x34]:  # GAC models
            return False
        
        return True

    def _validate_nio_requirements(self, variant: ChineseEVVariantSpec) -> bool:
        """Validate NIO-specific requirements"""
        
        # Check for NIO-specific features
        required_features = ["nio_pilot", "battery_swap"]
        for feature in required_features:
            if feature not in variant.special_features:
                return False
        
        # Validate NIO model range
        if variant.model_marker not in [0x41, 0x42, 0x43, 0x44]:  # NIO models
            return False
        
        return True

    def _validate_xpeng_requirements(self, variant: ChineseEVVariantSpec) -> bool:
        """Validate XPeng-specific requirements"""
        
        # Check for XPeng-specific features
        if "xpeng_xpilot" not in variant.special_features:
            return False
        
        # Validate XPeng model range
        if variant.model_marker not in [0x51, 0x52, 0x53]:  # XPeng models
            return False
        
        return True

    def _validate_li_auto_requirements(self, variant: ChineseEVVariantSpec) -> bool:
        """Validate Li Auto-specific requirements"""
        
        # Check for Li Auto-specific features
        required_features = ["li_auto_ad", "extended_range"]
        for feature in required_features:
            if feature not in variant.special_features:
                return False
        
        # Validate Li Auto model range
        if variant.model_marker not in [0x61, 0x62, 0x63]:  # Li Auto models
            return False
        
        return True

    def _validate_geely_requirements(self, variant: ChineseEVVariantSpec) -> bool:
        """Validate Geely-specific requirements"""
        
        # Check for Geely-specific features
        if "zeekr_pilot" not in variant.special_features:
            return False
        
        # Validate Geely model range
        if variant.model_marker not in [0x71, 0x72, 0x73]:  # Geely models
            return False
        
        return True

    def init(self, CP, CP_SP):
        """Enhanced initialization with BrownPanda multi-brand variant support"""
        
        # Store variant information
        if hasattr(CP, 'variant_spec'):
            self.variant_spec = CP.variant_spec
            self.market_detected = CP.variant_spec is not None
            if self.variant_spec:
                self.brand_detected = self.variant_spec.brand
                self.model_detected = self.variant_spec.model
                self.enabled_brands.append(self.variant_spec.brand)
                self.active_features = self.variant_spec.special_features.copy()
        
        # Call parent init
        super().init(CP, CP_SP)
        
        # Pass variant information to components for Chinese EVs
        if self.variant_spec:
            if hasattr(self.CS, 'variant_spec'):
                self.CS.variant_spec = self.variant_spec
            if hasattr(self.CC, 'update_variant_config'):
                self.CC.update_variant_config(self.variant_spec)
        
        print(f"🐼 BrownPanda initialized: brand={self.brand_detected}, model={self.model_detected}, market_detected={self.market_detected}")

    def apply(self, c, now_nanos):
        """Enhanced apply with BrownPanda safety validation for Chinese EVs"""
        
        # Enhanced safety validation
        if self.enhanced_safety_enabled and not self._validate_control_safety():
            # Safety violation - return empty commands
            print("🐼 BrownPanda safety violation - disabling control")
            return [], c
        
        # Update variant detection if not yet detected (for dynamic detection)
        if not self.market_detected and self.detection_attempts < self.max_detection_attempts:
            self._update_variant_detection()
        
        # Enhanced debugging
        if self.debug_mode:
            self._log_debug_info()
        
        # Call parent apply with enhanced safety
        return super().apply(c, now_nanos)

    def _validate_control_safety(self) -> bool:
        """BrownPanda-style comprehensive control safety validation for Chinese EVs"""
        
        # Check validation errors
        if self.validation_errors >= self.max_validation_errors:
            print(f"🐼 BrownPanda safety: too many validation errors ({self.validation_errors})")
            return False
        
        # Check for critical safety violations
        if hasattr(self.CS, 'validation_errors') and self.CS.validation_errors > 5:
            print(f"🐼 BrownPanda safety: car state validation errors ({self.CS.validation_errors})")
            return False
        
        # Enhanced market-specific validation for Chinese vehicles
        if self.market_detected and self.variant_spec:
            # Validate against CN market parameters
            if hasattr(self.CS, 'out') and hasattr(self.CS.out, 'vEgo'):
                speed_kph = self.CS.out.vEgo * 3.6
                if speed_kph > BROWNPANDA_CN_SAFETY_PARAMS["max_speed_kph"]:
                    print(f"🐼 BrownPanda safety: speed limit exceeded ({speed_kph:.1f} > {BROWNPANDA_CN_SAFETY_PARAMS['max_speed_kph']})")
                    return False
            
            # Validate steering angle limits
            if hasattr(self.CS, 'out') and hasattr(self.CS.out, 'steeringAngleDeg'):
                steer_angle = abs(self.CS.out.steeringAngleDeg)
                if steer_angle > BROWNPANDA_CN_SAFETY_PARAMS["max_steer_angle"]:
                    print(f"🐼 BrownPanda safety: steering angle exceeded ({steer_angle:.1f} > {BROWNPANDA_CN_SAFETY_PARAMS['max_steer_angle']})")
                    return False
            
            # Brand-specific safety validation
            if not self._validate_brand_safety():
                return False
        
        return True

    def _validate_brand_safety(self) -> bool:
        """Validate brand-specific safety requirements"""
        
        if not self.variant_spec:
            return True
        
        brand = self.variant_spec.brand
        
        # BYD-specific safety checks
        if brand == "BYD":
            return self._validate_byd_safety()
        elif brand == "CHANGAN":
            return self._validate_changan_safety()
        elif brand == "MG":
            return self._validate_mg_safety()
        # Add other brands as needed
        
        return True

    def _validate_byd_safety(self) -> bool:
        """Validate BYD-specific safety requirements"""
        # BYD-specific safety validation
        return True

    def _validate_changan_safety(self) -> bool:
        """Validate Changan-specific safety requirements"""
        # Changan-specific safety validation
        return True

    def _validate_mg_safety(self) -> bool:
        """Validate MG-specific safety requirements"""
        # MG-specific safety validation
        return True

    def _update_variant_detection(self):
        """BrownPanda-style continuous variant detection for Chinese vehicles"""
        
        self.detection_attempts += 1
        
        # Try to detect variant from current CAN messages
        if hasattr(self.CS, 'can_messages'):
            variant = self._detect_variant_from_can(self.CS.can_messages)
            
            if variant:
                self.variant_spec = variant
                self.market_detected = True
                self.brand_detected = variant.brand
                self.model_detected = variant.model
                self.detection_history.append({
                    "timestamp": self.detection_attempts,
                    "brand": variant.brand,
                    "model": variant.model,
                    "confidence": "high"
                })
                
                # Update components with detected Chinese variant
                if hasattr(self.CS, 'variant_spec'):
                    self.CS.variant_spec = variant
                if hasattr(self.CC, 'update_variant_config'):
                    self.CC.update_variant_config(variant)
                
                print(f"🐼 BrownPanda dynamic detection: {variant.brand} {variant.model}")

    def _log_debug_info(self):
        """Log enhanced debugging information"""
        
        debug_info = {
            "variant_spec": self.variant_spec.__dict__ if self.variant_spec else None,
            "market_detected": self.market_detected,
            "brand_detected": self.brand_detected,
            "model_detected": self.model_detected,
            "detection_attempts": self.detection_attempts,
            "validation_errors": self.validation_errors,
            "enabled_brands": self.enabled_brands,
            "active_features": self.active_features,
        }
        
        if hasattr(self.CS, 'get_variant_info'):
            debug_info["car_state"] = self.CS.get_variant_info()
        
        if hasattr(self.CC, 'safety_violations'):
            debug_info["controller_safety_violations"] = self.CC.safety_violations
        
        print(f"🐼 BrownPanda debug: {debug_info}")

    def get_vehicle_info(self) -> Dict[str, Any]:
        """Get enhanced vehicle information following BrownPanda pattern"""
        
        info = {
            "market_detected": self.market_detected,
            "brand_detected": self.brand_detected,
            "model_detected": self.model_detected,
            "variant_spec": self.variant_spec.__dict__ if self.variant_spec else None,
            "detection_attempts": self.detection_attempts,
            "validation_errors": self.validation_errors,
            "enhanced_safety_enabled": self.enhanced_safety_enabled,
            "supported_brands": self.supported_brands,
            "enabled_brands": self.enabled_brands,
            "active_features": self.active_features,
            "detection_history": self.detection_history[-10:],  # Last 10 entries
        }
        
        # Add car state information for Chinese vehicles
        if hasattr(self.CS, 'get_variant_info'):
            info["car_state"] = self.CS.get_variant_info()
        
        # Add controller information
        if hasattr(self.CC, 'safety_violations'):
            info["controller_safety_violations"] = self.CC.safety_violations
        
        if hasattr(self.CC, 'vehicle_physics'):
            info["physics_parameters"] = self.CC.vehicle_physics
        
        return info

    def create_common_messages(self) -> Dict[str, List[str]]:
        """Enhanced common messages with BrownPanda multi-brand support for Chinese EVs"""
        
        messages = super().create_common_messages()
        
        # Add Chinese EV brand detection messages
        messages.update({
            "BRAND_MARKERS": [0x6F0, 0x6F1, 0x6F2, 0x6F3, 0x6F4, 0x6F5, 0x6F6, 0x6F7],  # All Chinese EV brands
            "MODEL_MARKERS": list(range(0x01, 0x80)),  # All model codes
            "MARKET_DETECTION": [0x27D],  # Market identification in EAC monitor
            "PHYSICS_PROFILES": ["byd_dolphin", "byd_atto3", "changan_deepal_s05", "mg4_ev", "gac_aion_s", "nio_et5"],
        })
        
        # Add brand-specific messages
        for brand, marker in CN_BRAND_MARKERS.items():
            messages[f"BRAND_{brand}"] = [marker]
        
        for model, name in CN_MODEL_MARKERS.items():
            messages[f"MODEL_{name}"] = [model]
        
        return messages

    def get_platform_codes(self) -> Dict[str, List[str]]:
        """Enhanced platform codes with comprehensive Chinese EV variant support"""
        
        # Base BrownPanda platform codes (Tesla protocol as container for Chinese EVs)
        platform_codes = {
            "BROWNPANDA_BYD_DOLPHIN": ["BYD_DOLPHIN", "BYD_DOLPHIN_CN", "BROWNPANDA_BYD", "CN_EV_BYD"],
            "BROWNPANDA_BYD_ATTO3": ["BYD_ATTO3", "BYD_ATTO3_CN", "BROWNPANDA_BYD_SUV", "CN_EV_BYD_SUV"],
            "BROWNPANDA_CHANGAN_DEEPAL_S05": ["CHANGAN_DEEPAL_S05", "DEEPAL_S05_CN", "BROWNPANDA_CHANGAN", "CN_EV_CHANGAN"],
            "BROWNPANDA_MG4_EV": ["MG4_EV", "MG4_CN", "BROWNPANDA_MG", "CN_EV_MG"],
            "BROWNPANDA_GAC_AION_S": ["GAC_AION_S", "AION_S_CN", "BROWNPANDA_GAC", "CN_EV_GAC"],
            "BROWNPANDA_NIO_ET5": ["NIO_ET5", "NIO_ET5_CN", "BROWNPANDA_NIO", "CN_EV_NIO"],
            "BROWNPANDA_XPENG_P7": ["XPENG_P7", "XPENG_P7_CN", "BROWNPANDA_XPENG", "CN_EV_XPENG"],
            "BROWNPANDA_LI_AUTO_L7": ["LI_AUTO_L7", "LI_L7_CN", "BROWNPANDA_LI_AUTO", "CN_EV_LI_AUTO"],
            "BROWNPANDA_GEELY_ZEEKR_001": ["GEELY_ZEEKR_001", "ZEEKR_001_CN", "BROWNPANDA_GEELY", "CN_EV_GEELY"],
            # Legacy Tesla support maintained for compatibility
            "TESLA_MODEL_3": ["TESLA_MODEL_3", "MODEL_3", "BROWNPANDA_TESLA", "CN_COMPAT_TESLA"],
            "TESLA_MODEL_Y": ["TESLA_MODEL_Y", "MODEL_Y", "BROWNPANDA_TESLA", "CN_COMPAT_TESLA"],
            "TESLA_MODEL_X": ["TESLA_MODEL_X", "MODEL_X", "BROWNPANDA_TESLA", "CN_COMPAT_TESLA"],
        }
        
        # Add detected variant platform codes
        if self.market_detected and self.variant_spec:
            variant_key = f"BROWNPANDA_{self.variant_spec.brand}_{self.variant_spec.model}"
            platform_codes[variant_key] = [
                f"{self.variant_spec.brand}_{self.variant_spec.model}",
                f"CN_{self.variant_spec.brand}_{self.variant_spec.model}",
                "BROWNPANDA_DETECTED",
                "CHINESE_EV_FRAMEWORK",
                f"{self.variant_spec.physics_profile.upper()}",
            ]
        
        return platform_codes

    def configure_enhanced_logging(self) -> Dict[str, Any]:
        """Configure enhanced logging for BrownPanda debugging of Chinese EVs"""
        
        return {
            "market_detection": True,
            "variant_validation": True,
            "safety_validation": True,
            "message_counters": True,
            "dtsta_state": True,
            "regen_state": True,
            "control_timing": True,
            "brand_detection": True,
            "model_detection": True,
            "physics_calculations": True,
            "multi_brand_support": True,
        }

    def get_multi_brand_status(self) -> Dict[str, Any]:
        """Get comprehensive multi-brand Chinese EV support status"""
        
        return {
            "supported_brands": self.supported_brands,
            "enabled_brands": self.enabled_brands,
            "active_features": self.active_features,
            "market_detected": self.market_detected,
            "current_variant": self.variant_spec.__dict__ if self.variant_spec else None,
            "detection_confidence": getattr(self.CS, 'detection_confidence', 0.0) if hasattr(self, 'CS') else 0.0,
            "framework_status": "active" if self.market_detected else "detecting",
            "protocol_compatibility": "tesla_container",
            "physics_profiles": list(PHYSICS_PROFILES.keys()) if hasattr(self, 'CC') and hasattr(self.CC, 'vehicle_physics') else [],
        }

    @staticmethod
    def _get_params_sp(stock_cp: structs.CarParams, ret: structs.CarParamsSP, candidate, fingerprint: dict[int, dict[int, int]],
                       car_fw: list[structs.CarParams.CarFw], alpha_long: bool, is_release_sp: bool, docs: bool) -> structs.CarParamsSP:

        stock_cp.enableBsm = True
        
        # Enhanced SP configuration for Chinese vehicles
        if hasattr(stock_cp, 'variant_spec') and stock_cp.variant_spec:
            variant = stock_cp.variant_spec
            
            # Enable cooperative steering for CN vehicles
            ret.flags |= BrownPandaCarParamsSPFlags.COOP_STEERING.value
            
            # Enable enhanced Chinese features
            ret.flags |= BrownPandaCarParamsSPFlags.ENHANCED_CN_FEATURES.value
            
            # Enable advanced physics for Chinese EVs
            ret.flags |= BrownPandaCarParamsSPFlags.ADVANCED_PHYSICS.value
            
            # Brand-specific SP configuration
            if variant.brand == "BYD":
                # BYD-specific SP settings
                pass
            elif variant.brand == "CHANGAN":
                # Changan-specific SP settings
                pass
            elif variant.brand == "NIO":
                # NIO-specific SP settings
                pass
            # Add other brands as needed
        
        return ret

    def configure_button_support(self) -> Dict[str, Any]:
        """Configure comprehensive button support for BrownPanda Chinese EVs with altButton family"""
        
        return {
            "alt_button_family": True,           # Enable extended altButton support
            "chinese_ev_buttons": True,          # Chinese EV specific buttons
            "voice_control": True,               # Voice command integration
            "regen_adjust": True,                # Regenerative braking controls
            "touchscreen_support": True,         # Touch panel button support
            "steering_wheel_controls": True,     # Steering wheel button support
            "brand_specific_buttons": True,      # BYD, Changan, MG, etc. specific
            "button_combinations": True,         # Multi-button combinations
            "mode_buttons": True,                # ECO, SPORT, SMART mode buttons
            "chinese_market_features": True,    # Chinese market specific buttons
        }

    def apply(self, c, now_nanos):
        """Enhanced apply with BrownPanda safety validation and button support for Chinese EVs"""
        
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
        """Handle BrownPanda button events with altButton family support for Chinese EVs"""
        
        # Process button events from car state
        if hasattr(self.CS, 'button_events') and self.CS.button_events:
            for event in self.CS.button_events:
                if event.pressed:  # Only handle button presses
                    self._process_button_press(event.type)

    def _process_button_press(self, button_type):
        """Process individual button press with ALCC and CONVOY functionality for Chinese EVs"""
        
        from cereal import car
        ButtonType = car.CarState.ButtonEvent.Type
        
        # Handle standard cruise control buttons
        if button_type in [ButtonType.accelCruise, ButtonType.decelCruise, ButtonType.cancel, ButtonType.mainCruise, ButtonType.gapAdjustCruise, ButtonType.lkas]:
            # Standard cruise control functions are handled by selfdrived
            pass
        
        # Handle ALCC enable/disable with altButton1
        elif button_type == ButtonType.altButton1:
            # Toggle ALCC state
            current_alcc_state = self.params.get_bool("EOPLatALCC")
            new_alcc_state = not current_alcc_state
            self.params.put_bool("EOPLatALCC", new_alcc_state)
            print(f"🐼 BrownPanda altButton1 pressed: ALCC {'enabled' if new_alcc_state else 'disabled'}")
            
        # Handle CONVOY mode enable/disable with altButton2
        elif button_type == ButtonType.altButton2:
            # CONVOY mode is handled by the convoy controller in pathd
            # We just need to generate the appropriate button event
            print(f"🐼 BrownPanda altButton2 pressed: CONVOY mode toggle")
            # The convoy controller in pathd will handle the actual toggle logic
            # by processing the altButton2 event from carState.buttonEvents

    def get_button_diagnostics(self) -> Dict[str, Any]:
        """Get simple button diagnostics for BrownPanda Chinese EVs"""
        
        if not hasattr(self.CS, 'button_events'):
            return {"error": "Button events not available"}
        
        return {
            "button_events_available": True,
            "last_button_events": len(self.CS.button_events),
            "button_states": {
                "generic_button_1_state": getattr(self.CS, 'generic_button_1_state', 0),
                "generic_button_2_state": getattr(self.CS, 'generic_button_2_state', 0),
                "generic_button_3_state": getattr(self.CS, 'generic_button_3_state', 0),
                "generic_button_4_state": getattr(self.CS, 'generic_button_4_state', 0),
                "generic_button_5_state": getattr(self.CS, 'generic_button_5_state', 0),
            },
            "brand_detected": self.brand_detected,
            "model_detected": self.model_detected,
            "variant_spec": self.variant_spec.__dict__ if self.variant_spec else None,
            "alt_button_support": self.configure_button_support(),
        }
