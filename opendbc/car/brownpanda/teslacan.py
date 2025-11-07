from typing import Dict, Any, Optional
from opendbc.car.common.conversions import Conversions as CV
from opendbc.car.tesla.values import CANBUS, CarControllerParams, calculate_tesla_checksum


class TeslaCAN:
  def __init__(self, packer):
    self.packer = packer

  def create_steering_control(self, angle, enabled, control_type):
    values = {
      "DAS_steeringAngleRequest": -angle,
      "DAS_steeringHapticRequest": 0,
      "DAS_steeringControlType": control_type if enabled else 0,
    }

    return self.packer.make_can_msg("A_0x488_DAS_steeringControl", CANBUS.party, values)

  def create_enhanced_steering_control(self, angle: float, control_type: int, enabled: bool, 
                                     counter: int, dtsa_enable: bool = False) -> Dict[str, Any]:
    """
    Create enhanced Tesla steering control message with BrownPanda extensions
    for Chinese vehicle variants (BYD Dolphin, Deepal S05, etc.)
    """
    # Validate inputs following BrownPanda safety pattern
    angle = max(-360.0, min(360.0, angle))
    control_type = max(0, min(3, control_type))
    counter = counter % 16
    
    # Create enhanced steering control data
    values = {
      "DAS_steeringAngleRequest": -angle,
      "DAS_steeringHapticRequest": 0,
      "DAS_steeringControlType": control_type if enabled else 0,
      "DAS_steeringControlCounter": counter,
      # BrownPanda extension: DTSA enable flag for Chinese vehicles
      "DAS_dtsaEnable": 1 if dtsa_enable else 0,
    }
    
    # Calculate enhanced checksum following BrownPanda pattern
    msg = self.packer.make_can_msg("A_0x488_DAS_steeringControl", CANBUS.party, values)
    data_bytes = msg[2]  # Get the data bytes from the message
    checksum = calculate_tesla_checksum(data_bytes[:3], 0x488)  # Only first 3 bytes for steering
    
    # Update checksum in the message
    values["DAS_steeringControlChecksum"] = checksum
    
    return self.packer.make_can_msg("A_0x488_DAS_steeringControl", CANBUS.party, values)

  def create_longitudinal_command(self, acc_state, accel, counter, v_ego, active):
    from opendbc.car.interfaces import V_CRUISE_MAX

    set_speed = max(v_ego * CV.MS_TO_KPH, 0)
    if active:
      # TODO: this causes jerking after gas override when above set speed
      set_speed = 0 if accel < 0 else V_CRUISE_MAX

    values = {
      "DAS_setSpeed": set_speed,
      "DAS_accState": acc_state,
      "DAS_aebEvent": 0,
      "DAS_jerkMin": CarControllerParams.JERK_LIMIT_MIN,
      "DAS_jerkMax": CarControllerParams.JERK_LIMIT_MAX,
      "DAS_accelMin": accel,
      "DAS_accelMax": max(accel, 0),
      "DAS_controlCounter": counter,
    }
    return self.packer.make_can_msg("A_0x2B9_DAS_control", CANBUS.party, values)

  def create_enhanced_longitudinal_command(self, accel: float, speed_kph: float, counter: int,
                                         regen_enable: bool = False, regen_strength: int = 0,
                                         market_code: int = 0) -> Dict[str, Any]:
    """
    Create enhanced Tesla longitudinal command with BrownPanda extensions
    for Chinese vehicle regenerative braking and market identification
    """
    from opendbc.car.interfaces import V_CRUISE_MAX
    
    # Validate inputs following BrownPanda safety pattern
    accel = max(-15.0, min(5.44, accel))
    speed_kph = max(0.0, min(409.4, speed_kph))
    counter = counter % 8
    regen_strength = max(0, min(3, regen_strength))
    market_code = max(0, min(7, market_code))
    
    # Convert acceleration to Tesla format
    accel_min = int((accel + 15.0) / 0.04)
    accel_max = int((accel + 15.0) / 0.04)
    
    # Convert speed to Tesla format
    speed_raw = int(speed_kph / 0.1)
    
    # Create enhanced longitudinal control data
    values = {
      "DAS_setSpeed": speed_raw,
      "DAS_accState": 4,  # ACC_ON
      "DAS_aebEvent": 0,
      "DAS_jerkMin": CarControllerParams.JERK_LIMIT_MIN,
      "DAS_jerkMax": CarControllerParams.JERK_LIMIT_MAX,
      "DAS_accelMin": accel_min,
      "DAS_accelMax": max(accel_max, 0),
      "DAS_controlCounter": counter,
      # BrownPanda extensions for Chinese vehicles
      "DAS_regenEnable": 1 if regen_enable else 0,
      "DAS_regenStrength": regen_strength,
    }
    
    # Calculate enhanced checksum
    msg = self.packer.make_can_msg("A_0x2B9_DAS_control", CANBUS.party, values)
    data_bytes = msg[2]
    checksum = calculate_tesla_checksum(data_bytes[:7], 0x2B9)  # First 7 bytes for control
    
    # Update checksum in the message
    values["DAS_controlChecksum"] = checksum
    
    return self.packer.make_can_msg("A_0x2B9_DAS_control", CANBUS.party, values)

  def create_steering_allowed(self):
    values = {
      "APS_eacAllow": 1,
    }

    return self.packer.make_can_msg("A_0x27D_APS_eacMonitor", CANBUS.party, values)

  def create_enhanced_eac_monitor(self, eac_enable: bool, counter: int, market_code: int = 0) -> Dict[str, Any]:
    """
    Create enhanced Tesla EAC monitor with BrownPanda extensions
    for Chinese vehicle market identification and enhanced safety
    """
    # Validate inputs
    counter = counter % 16
    market_code = max(0, min(7, market_code))
    
    # Create enhanced EAC monitor data
    values = {
      "APS_eacAllow": 1 if eac_enable else 0,
      "APS_eacMonitorCounter": counter,
      # BrownPanda extension: market code for Chinese vehicle identification
      "APS_marketCode": market_code,
    }
    
    # Calculate enhanced checksum
    msg = self.packer.make_can_msg("A_0x27D_APS_eacMonitor", CANBUS.party, values)
    data_bytes = msg[2]
    checksum = calculate_tesla_checksum(data_bytes[:2], 0x27D)  # First 2 bytes for EAC
    
    # Update checksum in the message
    values["APS_eacMonitorChecksum"] = checksum
    
    return self.packer.make_can_msg("A_0x27D_APS_eacMonitor", CANBUS.party, values)

  def create_brand_marker_message(self, market_code: int, model_marker: int) -> Dict[str, Any]:
    """
    Create BrownPanda-style brand marker message for Chinese vehicle identification
    Supports BYD Dolphin, Deepal S05, and other Chinese EV models
    """
    from opendbc.car.tesla.values import TESLA_CN_BRAND_MARKER
    
    # Validate inputs
    market_code = max(0, min(7, market_code))
    model_marker = max(0, min(15, model_marker))
    
    # Create brand marker data for Chinese vehicle identification
    values = {
      "market_code": market_code,
      "model_marker": model_marker,
      "variant_active": 1,  # Indicate Chinese variant is active
    }
    
    return self.packer.make_can_msg("BRAND_MARKER", CANBUS.party, values)

  def create_enhanced_display_control(self, lane_depart_left: bool = False, 
                                    lane_depart_right: bool = False, 
                                    steer_alert: int = 0, 
                                    lane_keep_active: bool = False) -> Dict[str, Any]:
    """
    Create enhanced display control message following BrownPanda display pattern
    for Chinese vehicle lane departure and steering alerts
    """
    # Validate inputs
    steer_alert = max(0, min(3, steer_alert))
    
    # Calculate departure state
    depart_state = 0
    if lane_depart_left and lane_depart_right:
      depart_state = 3  # Both sides
    elif lane_depart_left:
      depart_state = 1  # Left only
    elif lane_depart_right:
      depart_state = 2  # Right only
    
    # Create enhanced display data for Chinese vehicles
    values = {
      "cmdDispDepartLeft": 1 if lane_depart_left else 0,
      "cmdDispDepartRight": 1 if lane_depart_right else 0,
      "cmdSteerAlert": steer_alert,
      "cmdDispLnActive": 1 if lane_keep_active else 0,
      "cmdDepartState": depart_state,
    }
    
    return self.packer.make_can_msg("DISP_COMMAND", CANBUS.party, values)


def tesla_checksum(address: int, sig, d: bytearray) -> int:
  checksum = (address & 0xFF) + ((address >> 8) & 0xFF)
  checksum_byte = sig.start_bit // 8
  for i in range(len(d)):
    if i != checksum_byte:
      checksum += d[i]
  return checksum & 0xFF


def validate_enhanced_tesla_message(msg_id: int, data: bytes, expected_format: str) -> bool:
  """
  Validate enhanced Tesla message following BrownPanda validation pattern
  for Chinese vehicle compatibility checking
  """
  
  # Check message length
  if expected_format == "steering" and len(data) != 4:
    return False
  elif expected_format == "longitudinal" and len(data) != 8:
    return False
  elif expected_format == "eac" and len(data) != 3:
    return False
  
  # Validate checksum using Tesla sum-of-bytes
  if expected_format == "steering":
    expected_checksum = calculate_tesla_checksum(data[:3], 0x488)
    actual_checksum = data[3]
  elif expected_format == "longitudinal":
    expected_checksum = calculate_tesla_checksum(data[:7], 0x2B9)
    actual_checksum = data[7]
  elif expected_format == "eac":
    expected_checksum = calculate_tesla_checksum(data[:2], 0x27D)
    actual_checksum = data[2]
  else:
    return False
  
  return expected_checksum == actual_checksum


def extract_enhanced_tesla_signals(data: bytes, msg_format: str) -> Dict[str, Any]:
  """
  Extract signals from enhanced Tesla message for Chinese vehicle processing
  """
  
  signals = {}
  
  if msg_format == "steering" and len(data) >= 4:
    # Extract steering angle (14 bits, 0.1 deg resolution, -819.2 offset)
    angle_raw = (data[0] & 0x7F) | ((data[1] & 0x3F) << 7)
    signals["angle_deg"] = angle_raw * 0.1 - 819.2
    
    # Extract steering type (2 bits)
    signals["steer_type"] = (data[2] >> 6) & 0x03
    
    # Extract counter (4 bits)
    signals["counter"] = data[2] & 0x0F
    
    # Extract DTSA enable (BrownPanda extension for Chinese vehicles)
    signals["dtsa_enable"] = (data[2] >> 4) & 0x01
    
    # Extract checksum
    signals["checksum"] = data[3]
    
  elif msg_format == "longitudinal" and len(data) >= 8:
    # Extract speed (12 bits, 0.1 kph resolution)
    speed_raw = data[0] | ((data[1] & 0x0F) << 8)
    signals["speed_kph"] = speed_raw * 0.1
    
    # Extract acceleration (9 bits each, 0.04 resolution, -15 offset)
    accel_min_raw = ((data[3] >> 2) & 0x7F) | ((data[4] & 0x03) << 7)
    accel_max_raw = ((data[4] >> 2) & 0x7F) | ((data[5] & 0x03) << 7)
    signals["accel_min"] = accel_min_raw * 0.04 - 15.0
    signals["accel_max"] = accel_max_raw * 0.04 - 15.0
    
    # Extract counter (3 bits)
    signals["counter"] = (data[6] >> 5) & 0x07
    
    # Extract regen control (BrownPanda extensions for Chinese vehicles)
    signals["regen_enable"] = (data[6] >> 6) & 0x01
    signals["regen_strength"] = (data[6] >> 4) & 0x03
    
    # Extract checksum
    signals["checksum"] = data[7]
    
  elif msg_format == "eac" and len(data) >= 3:
    # Extract EAC allow
    signals["eac_allow"] = data[0] & 0x01
    
    # Extract counter (4 bits)
    signals["counter"] = data[1] & 0x0F
    
    # Extract market code (BrownPanda extension for Chinese vehicle identification)
    signals["market_code"] = (data[0] >> 1) & 0x07
    
    # Extract checksum
    signals["checksum"] = data[2]
  
  return signals
