from dataclasses import dataclass, field
from enum import Enum, IntFlag
from typing import Dict, List, Optional, Union
from opendbc.car import ACCELERATION_DUE_TO_GRAVITY, Bus, CarSpecs, DbcDict, PlatformConfig, Platforms
from opendbc.car.lateral import AngleSteeringLimits, ISO_LATERAL_ACCEL
from opendbc.car.structs import CarParams, CarState
from opendbc.car.docs_definitions import CarDocs, CarFootnote, CarHarness, CarParts, Column
from opendbc.car.fw_query_definitions import FwQueryConfig, Request, StdQueries

Ecu = CarParams.Ecu


# Tesla generic altButton mapping - simple with just altButton1 and altButton2
from opendbc.car import ButtonType

class TeslaPhysicalButton:
  """Generic Tesla physical button locations - map to altButton1 and altButton2"""
  
  # Tesla physical button locations (generic, no pre-defined functions)
  RIGHT_STALK_UP = 0x01
  RIGHT_STALK_DOWN = 0x02
  RIGHT_STALK_IN = 0x03
  RIGHT_STALK_FULL = 0x04
  RIGHT_SCROLL_UP = 0x05
  RIGHT_SCROLL_DOWN = 0x06
  RIGHT_SCROLL_PRESS = 0x07
  LEFT_SCROLL_UP = 0x08
  LEFT_SCROLL_DOWN = 0x09
  LEFT_SCROLL_PRESS = 0x0A
  STEERING_WHEEL_1 = 0x0B  # Generic wheel button 1
  STEERING_WHEEL_2 = 0x0C  # Generic wheel button 2
  VOICE_BUTTON = 0x0D      # Voice button (if available)
  HAZARD_BUTTON = 0x0E     # Hazard button
  PARK_BUTTON = 0x0F       # Park button

# Simple Tesla button mapping - just altButton1 and altButton2 for maximum flexibility
TESLA_GENERIC_BUTTONS_DICT = {
  # Standard cruise buttons (unchanged)
  TeslaPhysicalButton.RIGHT_STALK_UP: ButtonType.accelCruise,     # Standard cruise
  TeslaPhysicalButton.RIGHT_STALK_DOWN: ButtonType.decelCruise,   # Standard cruise
  TeslaPhysicalButton.RIGHT_STALK_IN: ButtonType.cancel,          # Standard cruise
  TeslaPhysicalButton.RIGHT_STALK_FULL: ButtonType.mainCruise,    # Standard cruise
  
  # Tesla-specific buttons mapped to just altButton1 and altButton2
  TeslaPhysicalButton.RIGHT_SCROLL_UP: ButtonType.altButton1,     # Generic alt 1
  TeslaPhysicalButton.RIGHT_SCROLL_DOWN: ButtonType.altButton2,   # Generic alt 2
  TeslaPhysicalButton.RIGHT_SCROLL_PRESS: ButtonType.altButton1,  # Generic alt 1
  TeslaPhysicalButton.LEFT_SCROLL_UP: ButtonType.altButton2,      # Generic alt 2
  TeslaPhysicalButton.LEFT_SCROLL_DOWN: ButtonType.altButton1,    # Generic alt 1
  TeslaPhysicalButton.LEFT_SCROLL_PRESS: ButtonType.altButton2,   # Generic alt 2
  
  # Additional buttons mapped to altButton1/2
  TeslaPhysicalButton.STEERING_WHEEL_1: ButtonType.altButton1,    # Generic alt 1
  TeslaPhysicalButton.STEERING_WHEEL_2: ButtonType.altButton2,    # Generic alt 2
  TeslaPhysicalButton.VOICE_BUTTON: ButtonType.altButton1,        # Generic alt 1
  TeslaPhysicalButton.HAZARD_BUTTON: ButtonType.altButton2,       # Generic alt 2
  TeslaPhysicalButton.PARK_BUTTON: ButtonType.altButton1,         # Generic alt 1
}

# BrownPanda-style Chinese Tesla variant support
TESLA_CN_BRAND_MARKER = 0x6F4  # Chinese Tesla brand identification

# Chinese Tesla model markers within brand
TESLA_CN_MODEL_3 = 1           # Model 3 (Chinese variant)
TESLA_CN_MODEL_Y = 2           # Model Y (Chinese variant) 
TESLA_CN_MODEL_3_HW4 = 3       # Model 3 HW4 (Chinese variant)
TESLA_CN_MODEL_Y_HW4 = 4       # Model Y HW4 (Chinese variant)

@dataclass
class TeslaCNVariantSpec:
  """BrownPanda-style variant specifications for Chinese Tesla models"""
  model_marker: int
  market: str = "CN"
  safety_model: str = "tesla_cn"
  dt_enabled: bool = True
  regen_enabled: bool = True
  special_features: List[str] = None
  
  def __post_init__(self):
    if self.special_features is None:
      self.special_features = []

# Enhanced Chinese Tesla variants following BrownPanda patterns
TESLA_CN_VARIANTS = {
  # Model 3 Chinese variants
  TESLA_CN_MODEL_3: TeslaCNVariantSpec(
    model_marker=TESLA_CN_MODEL_3,
    market="CN",
    safety_model="tesla_cn_hw3",
    dt_enabled=True,
    regen_enabled=True,
    special_features=["enhanced_regen", "cn_market_limits"]
  ),
  
  TESLA_CN_MODEL_3_HW4: TeslaCNVariantSpec(
    model_marker=TESLA_CN_MODEL_3_HW4,
    market="CN", 
    safety_model="tesla_cn_hw4",
    dt_enabled=True,
    regen_enabled=True,
    special_features=["hw4_cameras", "enhanced_regen", "cn_market_limits"]
  ),
  
  # Model Y Chinese variants
  TESLA_CN_MODEL_Y: TeslaCNVariantSpec(
    model_marker=TESLA_CN_MODEL_Y,
    market="CN",
    safety_model="tesla_cn_hw3", 
    dt_enabled=True,
    regen_enabled=True,
    special_features=["suv_suspension", "enhanced_regen", "cn_market_limits"]
  ),
  
  TESLA_CN_MODEL_Y_HW4: TeslaCNVariantSpec(
    model_marker=TESLA_CN_MODEL_Y_HW4,
    market="CN",
    safety_model="tesla_cn_hw4",
    dt_enabled=True,
    regen_enabled=True,
    special_features=["hw4_cameras", "suv_suspension", "enhanced_regen", "cn_market_limits"]
  )
}

# BrownPanda-style market-specific safety parameters
TESLA_CN_SAFETY_PARAMS = {
  "max_steer_angle": 110.0,      # Reduced for Chinese market regulations
  "max_steer_rate": 450.0,       # Conservative steering rate limit
  "max_accel": 1.8,              # Reduced acceleration for city driving
  "max_decel": -3.2,             # Conservative braking limits
  "max_speed_kph": 120.0,        # Chinese highway speed limit compliance
  "steer_ratio_min": 12.0,       # Minimum steering ratio
  "steer_ratio_max": 20.0,       # Maximum steering ratio
}

# Enhanced regen braking parameters for Chinese market
TESLA_CN_REGEN_PARAMS = {
  "regen_max_torque": 200.0,     # Maximum regenerative braking torque (Nm)
  "regen_speed_scaling": [       # Speed-based regen scaling
    (0.0, 1.0),    # Full regen at low speed
    (30.0, 0.9),   # Slightly reduced at 30 kph
    (60.0, 0.7),   # Reduced at highway speeds
    (100.0, 0.5),  # Minimal at high speed
  ],
  "regen_ramp_rate": 0.5,        # Regen torque ramp rate (Nm/sec)
  "regen_hysteresis": 0.1,       # Hysteresis for regen transitions
}


class Footnote(Enum):
  HW_TYPE = CarFootnote(
    "Some 2023 model years have HW4. To check which hardware type your vehicle has, look for " +
    "<b>Autopilot computer</b> under <b>Software -> Additional Vehicle Information</b> on your vehicle's touchscreen. </br></br>" +
    "See <a href=\"https://www.notateslaapp.com/news/2173/how-to-check-if-your-tesla-has-hardware-4-ai4-or-hardware-3\">this page</a> for more information.",
    Column.MODEL)

  SETUP = CarFootnote(
    "See more setup details for <a href=\"https://github.com/commaai/openpilot/wiki/tesla\" target=\"_blank\">Tesla</a>.",
    Column.MAKE, setup_note=True)


@dataclass
class TeslaCarDocsHW3(CarDocs):
  package: str = "All"
  car_parts: CarParts = field(default_factory=CarParts.common([CarHarness.tesla_a]))
  footnotes: list[Enum] = field(default_factory=lambda: [Footnote.HW_TYPE, Footnote.SETUP])


@dataclass
class TeslaCarDocsHW4(CarDocs):
  package: str = "All"
  car_parts: CarParts = field(default_factory=CarParts.common([CarHarness.tesla_b]))
  footnotes: list[Enum] = field(default_factory=lambda: [Footnote.HW_TYPE, Footnote.SETUP])


@dataclass
class TeslaPlatformConfig(PlatformConfig):
  dbc_dict: DbcDict = field(default_factory=lambda: {Bus.party: 'tesla_model3_party', Bus.adas: 'tesla_model3_vehicle'})


# BrownPanda-style checksum calculation (Tesla sum-of-bytes)
def calculate_tesla_checksum(data: bytes, message_id: int) -> int:
  """Calculate Tesla sum-of-bytes checksum following BrownPanda pattern"""
  checksum = 0
  for byte in data:
    checksum += byte
  checksum = checksum & 0xFF  # Take lower 8 bits
  return checksum


# BrownPanda-style unified vehicle detection
def detect_tesla_cn_variant(can_messages: Dict[int, Dict[int, int]]) -> Optional[TeslaCNVariantSpec]:
  """Detect Chinese Tesla variant using BrownPanda pattern"""
  
  # Check for Chinese Tesla brand marker
  if TESLA_CN_BRAND_MARKER in can_messages:
    data = can_messages[TESLA_CN_BRAND_MARKER]
    model_marker = data.get(0, 0) & 0x0F  # Lower 4 bits for model
    
    if model_marker in TESLA_CN_VARIANTS:
      return TESLA_CN_VARIANTS[model_marker]
  
  # Fallback: detect based on other Chinese market indicators
  # Check for CN-specific message patterns
  for msg_id, data in can_messages.items():
    # Look for CN market code in EAC monitor (0x27D)
    if msg_id == 0x27D and 0 in data:
      market_code = (data[0] >> 1) & 0x07
      if market_code == 0x04:  # CN market code
        # Default to Model 3 CN variant if market detected
        return TESLA_CN_VARIANTS[TESLA_CN_MODEL_3]
  
  return None


class CAR(Platforms):
  # Enhanced Chinese Tesla variants with BrownPanda support
  TESLA_MODEL_3_CN = TeslaPlatformConfig(
    [
      TeslaCarDocsHW3("Tesla Model 3 (Chinese Variant) 2019-23"),
      TeslaCarDocsHW4("Tesla Model 3 (Chinese Variant HW4) 2024-25"),
    ],
    CarSpecs(mass=1899., wheelbase=2.875, steerRatio=12.0),
  )
  TESLA_MODEL_Y_CN = TeslaPlatformConfig(
    [
      TeslaCarDocsHW3("Tesla Model Y (Chinese Variant) 2020-23"),
      TeslaCarDocsHW4("Tesla Model Y (Chinese Variant HW4) 2024-25"),
    ],
    CarSpecs(mass=2072., wheelbase=2.890, steerRatio=12.0),
  )
  
  TESLA_MODEL_3 = TeslaPlatformConfig(
    [
      # TODO: do we support 2017? It's HW3
      TeslaCarDocsHW3("Tesla Model 3 (with HW3) 2019-23"),
      TeslaCarDocsHW4("Tesla Model 3 (with HW4) 2024-25"),
    ],
    CarSpecs(mass=1899., wheelbase=2.875, steerRatio=12.0),
  )
  TESLA_MODEL_Y = TeslaPlatformConfig(
    [
      TeslaCarDocsHW3("Tesla Model Y (with HW3) 2020-23"),
      TeslaCarDocsHW4("Tesla Model Y (with HW4) 2024-25"),
     ],
    CarSpecs(mass=2072., wheelbase=2.890, steerRatio=12.0),
  )
  TESLA_MODEL_X = TeslaPlatformConfig(
    [TeslaCarDocsHW4("Tesla Model X (with HW4) 2024")],
    CarSpecs(mass=2495., wheelbase=2.960, steerRatio=12.0),
  )


FW_QUERY_CONFIG = FwQueryConfig(
  requests=[
    Request(
      [StdQueries.TESTER_PRESENT_REQUEST, StdQueries.SUPPLIER_SOFTWARE_VERSION_REQUEST],
      [StdQueries.TESTER_PRESENT_RESPONSE, StdQueries.SUPPLIER_SOFTWARE_VERSION_RESPONSE],
      bus=0,
    )
  ]
)


class CANBUS:
  party = 0
  autopilot_party = 1


GEAR_MAP = {
  "DI_GEAR_INVALID": CarState.GearShifter.unknown,
  "DI_GEAR_P": CarState.GearShifter.park,
  "DI_GEAR_R": CarState.GearShifter.reverse,
  "DI_GEAR_N": CarState.GearShifter.neutral,
  "DI_GEAR_D": CarState.GearShifter.drive,
  "DI_GEAR_SNA": CarState.GearShifter.unknown,
}


# Add extra tolerance for average banked road since safety doesn't have the roll
AVERAGE_ROAD_ROLL = 0.06  # ~3.4 degrees, 6% superelevation. higher actual roll lowers lateral acceleration


class CarControllerParams:
  ANGLE_LIMITS: AngleSteeringLimits = AngleSteeringLimits(
    # EPAS faults above this angle
    360,  # deg
    # Tesla uses a vehicle model instead, check carcontroller.py for details
    ([], []),
    ([], []),

    # Vehicle model angle limits
    # Add extra tolerance for average banked road since safety doesn't have the roll
    MAX_LATERAL_ACCEL=ISO_LATERAL_ACCEL + (ACCELERATION_DUE_TO_GRAVITY * AVERAGE_ROAD_ROLL),  # ~3.6 m/s^2
    MAX_LATERAL_JERK=3.0 + (ACCELERATION_DUE_TO_GRAVITY * AVERAGE_ROAD_ROLL),  # ~3.6 m/s^3

    # limit angle rate to both prevent a fault and for low speed comfort (~12 mph rate down to 0 mph)
    MAX_ANGLE_RATE=5,  # deg/20ms frame, EPS faults at 12 at a standstill
  )

  STEER_STEP = 2  # Angle command is sent at 50 Hz
  ACCEL_MAX = 2.0    # m/s^2
  ACCEL_MIN = -3.48  # m/s^2
  JERK_LIMIT_MAX = 4.9  # m/s^3, ACC faults at 5.0
  JERK_LIMIT_MIN = -4.9  # m/s^3, ACC faults at 5.0


class TeslaSafetyFlags(IntFlag):
  LONG_CONTROL = 1


class TeslaFlags(IntFlag):
  LONG_CONTROL = 1


DBC = CAR.create_dbc_map()

STEER_THRESHOLD = 1


class TeslaCarParamsSPFlags(IntFlag):
  COOP_STEERING = 1


# BrownPanda-style testing framework
def validate_tesla_cn_implementation():
  """Validate Chinese Tesla implementation following BrownPanda testing patterns"""
  
  # Test variant detection
  test_messages = {
    TESLA_CN_BRAND_MARKER: {0: TESLA_CN_MODEL_3},
    0x27D: {0: 0x09}  # CN market code
  }
  
  variant = detect_tesla_cn_variant(test_messages)
  assert variant is not None, "Failed to detect Chinese Tesla variant"
  assert variant.model_marker == TESLA_CN_MODEL_3, "Incorrect model detection"
  
  # Test checksum calculation
  test_data = bytes([0x01, 0x02, 0x03, 0x04])
  checksum = calculate_tesla_checksum(test_data, 0x488)
  assert checksum == 10, f"Checksum calculation failed: {checksum} != 10"
  
  print("✅ Chinese Tesla implementation validation passed")


if __name__ == "__main__":
  validate_tesla_cn_implementation()

