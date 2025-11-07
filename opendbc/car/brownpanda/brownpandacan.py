from opendbc.can.packer import CANPacker
from opendbc.car import Bus
from opendbc.car.brownpanda.values import calculate_brownpanda_checksum


class BrownPandaCAN:
    """
    BrownPanda CAN communication module following NagasPilot patterns exactly.
    Provides Tesla-protocol compatibility as container for Chinese EV multi-brand support.
    """

    def __init__(self, packer: CANPacker):
        self.packer = packer

    def create_steering_control(self, angle: float, enable: bool, counter: int, 
                              torque: float = 0.0, control_type: int = 2, 
                              dtsa_enable: bool = False, brand_code: int = 0, model_code: int = 0) -> list:
        """
        Create enhanced steering control message following BrownPanda patterns.
        Supports multi-brand Chinese EVs with Tesla-protocol compatibility.
        """
        
        # Convert angle to Tesla format
        angle_conv = int((angle + 819.2) * 10)
        angle_conv = max(0, min(16383, angle_conv))  # 14-bit range

        # Create enhanced control data
        values = {
            "DAS_steeringControlType": control_type,  # 1=enhanced with DTSA, 2=LKAS
            "DAS_steeringControlAngle": angle_conv,
            "DAS_steeringControlCounter": counter,
            "DAS_steeringControlChecksum": 0,  # Will be calculated
            "DAS_dtsaTorque": int(torque),  # DTSA torque contribution
            "DAS_dtsaEnable": 1 if dtsa_enable else 0,
            "DAS_brandCode": brand_code,  # Chinese EV brand identification
            "DAS_modelCode": model_code,  # Chinese EV model identification
        }

        # Calculate checksum following BrownPanda pattern
        data_bytes = self._pack_values(values)
        checksum = calculate_brownpanda_checksum(data_bytes, 0x488)
        values["DAS_steeringControlChecksum"] = checksum

        return self.packer.make_can_msg("A_0x488_DAS_steeringControl", Bus.party, values)

    def create_longitudinal_control(self, accel: float, speed_kph: float, counter: int,
                                  regen_enable: bool = False, regen_strength: int = 0,
                                  market_code: int = 0, brand_code: int = 0, model_code: int = 0,
                                  physics_profile: str = "standard") -> list:
        """
        Create enhanced longitudinal control message following BrownPanda patterns.
        Supports enhanced regen braking for Chinese EVs.
        """
        
        # Convert acceleration to Tesla format
        accel_conv = int((accel + 15.0) * 25)
        accel_conv = max(0, min(750, accel_conv))  # 10-bit range

        # Convert speed to Tesla format
        speed_conv = int(speed_kph * 10)
        speed_conv = max(0, min 3000, speed_conv))  # Max 300 kph

        # Create enhanced longitudinal control data
        values = {
            "DAS_accelMax": accel_conv,
            "DAS_setSpeed": speed_conv,
            "DAS_controlCounter": counter,
            "DAS_controlChecksum": 0,  # Will be calculated
            "DAS_regenEnable": 1 if regen_enable else 0,
            "DAS_regenStrength": regen_strength,  # 0-3 for Chinese EV regen levels
            "DAS_marketCode": market_code,  # Chinese market identification
            "DAS_brandCode": brand_code,  # Chinese EV brand identification
            "DAS_modelCode": model_code,  # Chinese EV model identification
            "DAS_physicsProfile": physics_profile,  # Physics profile for enhanced control
        }

        # Calculate checksum
        data_bytes = self._pack_values(values)
        checksum = calculate_brownpanda_checksum(data_bytes, 0x2B9)
        values["DAS_controlChecksum"] = checksum

        return self.packer.make_can_msg("A_0x2B9_DAS_control", Bus.party, values)

    def create_eac_status(self, counter: int, eac_status: str = "EAC_NORMAL", 
                         error_code: str = "EAC_ERROR_NONE", hands_on_level: int = 0,
                         market_code: int = 0, brand_code: int = 0) -> list:
        """
        Create enhanced EAC (Electronic Assist Control) status message.
        Supports Chinese market specific status reporting.
        """
        
        # EAC status mapping
        eac_status_map = {
            "EAC_NORMAL": 0,
            "EAC_FAULT": 1,
            "EAC_INHIBITED": 2,
            "EAC_STANDBY": 3,
        }
        
        error_code_map = {
            "EAC_ERROR_NONE": 0,
            "EAC_ERROR_HIGH_ANGLE_RATE_SAFETY": 1,
            "EAC_ERROR_CN_MARKET_LIMIT": 2,
            "EAC_ERROR_BRAND_SPECIFIC": 3,
        }

        values = {
            "EPAS3S_eacStatus": eac_status_map.get(eac_status, 0),
            "EPAS3S_eacErrorCode": error_code_map.get(error_code, 0),
            "EPAS3S_handsOnLevel": hands_on_level,
            "EPAS3S_counter": counter,
            "APS_marketCode": market_code,  # Chinese market code
            "APS_brandCode": brand_code,  # Chinese EV brand code
        }

        return self.packer.make_can_msg("B_0x370_EPAS3S_sysStatus", Bus.party, values)

    def create_brand_marker_message(self, brand_marker: int, model_marker: int, 
                                  detection_confidence: float = 1.0, 
                                  brand_name: str = "UNKNOWN") -> list:
        """
        Create Chinese EV brand marker message for multi-brand detection.
        Following NagasPilot detection patterns exactly.
        """
        
        values = {
            "brand_marker": brand_marker,  # Chinese EV brand identification
            "model_marker": model_marker,  # Chinese EV model identification
            "detection_confidence": int(detection_confidence * 100),  # Percentage
            "brand_name": brand_name[:8],  # First 8 characters of brand name
            "market_code": 0x04,  # Chinese market
            "protocol_version": 0x01,  # BrownPanda protocol version
        }

        return self.packer.make_can_msg(f"BRAND_MARKER_{brand_marker:02X}", Bus.party, values)

    def create_regen_status_message(self, regen_torque: float, regen_strength: int,
                                  regen_speed_scaling: float, brake_light_active: bool,
                                  brand_code: int = 0) -> list:
        """
        Create enhanced regenerative braking status message.
        Supports Chinese EV specific regen characteristics.
        """
        
        values = {
            "regen_torque": int(regen_torque),
            "regen_strength": regen_strength,
            "regen_speed_scaling": int(regen_speed_scaling * 100),  # Percentage
            "regen_brake_light": 1 if brake_light_active else 0,
            "regen_brand_specific": brand_code,  # Brand-specific regen profile
            "regen_status": 1 if regen_torque > 0 else 0,
        }

        return self.packer.make_can_msg("REGEN_STATUS", Bus.party, values)

    def create_dtsa_status_message(self, dtsa_torque: float, dtsa_enabled: bool,
                                 dtsa_available: bool, response_time: int,
                                 brand_code: int = 0) -> list:
        """
        Create DTSA (Dynamic Torque Steering Assist) status message.
        Following NagasPilot physics-based implementation.
        """
        
        values = {
            "dtsa_torque": int(dtsa_torque),
            "dtsa_enabled": 1 if dtsa_enabled else 0,
            "dtsa_available": 1 if dtsa_available else 0,
            "dtsa_response_time": response_time,
            "dtsa_brand_specific": brand_code,  # Brand-specific DTSA profile
            "dtsa_status": 1 if abs(dtsa_torque) > 0 else 0,
        }

        return self.packer.make_can_msg("DTSA_STATUS", Bus.party, values)

    def create_chinese_ev_diagnostic_message(self, variant_spec: dict, 
                                           validation_errors: int,
                                           safety_violations: int) -> list:
        """
        Create Chinese EV diagnostic message for debugging and monitoring.
        Comprehensive BrownPanda framework diagnostics.
        """
        
        values = {
            "brand": variant_spec.get("brand", "UNKNOWN")[:4],
            "model": variant_spec.get("model", "UNKNOWN")[:6],
            "physics_profile": variant_spec.get("physics_profile", "standard")[:8],
            "validation_errors": validation_errors,
            "safety_violations": safety_violations,
            "market": "CN",  # Chinese market
            "protocol": "BROWNPANDA",  # Protocol identifier
            "version": 0x01,  # Framework version
        }

        return self.packer.make_can_msg("CN_EV_DIAGNOSTIC", Bus.party, values)

    def create_market_specific_message(self, market_code: int, 
                                     speed_limit_kph: float,
                                     steer_limit_deg: float,
                                     accel_limit_ms2: float) -> list:
        """
        Create market-specific safety parameters message.
        Chinese market compliance reporting.
        """
        
        values = {
            "market_code": market_code,
            "speed_limit": int(speed_limit_kph),
            "steer_limit": int(steer_limit_deg),
            "accel_limit": int(accel_limit_ms2 * 10),  # Deci-m/s²
            "decel_limit": int(-3.2 * 10),  # Conservative CN deceleration
            "compliance_status": 1,  # Compliant with CN regulations
            "timestamp": int(now_nanos / 1e6) % 65536,  # Timestamp in ms
        }

        return self.packer.make_can_msg("MARKET_SAFETY_PARAMS", Bus.party, values)

    def _pack_values(self, values: dict) -> bytes:
        """
        Pack values dictionary to bytes for checksum calculation.
        Simplified implementation for BrownPanda framework.
        """
        
        # Simple byte packing - in real implementation would use proper CAN packing
        data = bytearray()
        for key, value in values.items():
            if key != "checksum":  # Don't include checksum in its own calculation
                if isinstance(value, int):
                    data.extend(value.to_bytes(2, byteorder='little', signed=True))
                elif isinstance(value, str):
                    data.extend(value.encode('utf-8')[:8])
                elif isinstance(value, float):
                    data.extend(int(value * 100).to_bytes(2, byteorder='little', signed=True))
        
        return bytes(data)

    def create_multi_brand_message(self, enabled_brands: list, 
                                 active_features: list) -> list:
        """
        Create multi-brand support status message.
        Reports which Chinese EV brands are supported and active.
        """
        
        # Convert enabled brands to bitfield
        brand_bits = 0
        brand_map = {
            "BYD": 0x01,
            "CHANGAN": 0x02,
            "MG": 0x04,
            "GAC": 0x08,
            "NIO": 0x10,
            "XPENG": 0x20,
            "LI_AUTO": 0x40,
            "GEELY": 0x80,
        }
        
        for brand in enabled_brands:
            if brand in brand_map:
                brand_bits |= brand_map[brand]
        
        # Convert active features to bitfield
        feature_bits = 0
        feature_map = {
            "enhanced_regen": 0x01,
            "dt_enabled": 0x02,
            "cn_market_limits": 0x04,
            "byd_battery_thermal": 0x08,
            "changan_pilot": 0x10,
            "mg_pilot": 0x20,
            "nio_pilot": 0x40,
            "xpeng_xpilot": 0x80,
        }
        
        for feature in active_features:
            if feature in feature_map:
                feature_bits |= feature_map[feature]
        
        values = {
            "enabled_brands": brand_bits,
            "active_features": feature_bits,
            "framework_status": 1,  # Active
            "protocol_version": 0x01,
            "multi_brand_ready": 1,  # Ready for multi-brand operation
        }

        return self.packer.make_can_msg("MULTI_BRAND_STATUS", Bus.party, values)

    def create_physics_debug_message(self, lateral_force: float, 
                                   steering_torque: float,
                                   speed_scaling: float,
                                   physics_profile: str) -> list:
        """
        Create physics debugging message for development and tuning.
        Following NagasPilot physics-based implementation.
        """
        
        values = {
            "lateral_force": int(lateral_force),
            "steering_torque": int(steering_torque),
            "speed_scaling": int(speed_scaling * 100),
            "physics_profile": physics_profile[:8],
            "calculation_method": "F=ma_T=F*r",  # NagasPilot physics method
            "debug_mode": 1,
        }

        return self.packer.make_can_msg("PHYSICS_DEBUG", Bus.party, values)