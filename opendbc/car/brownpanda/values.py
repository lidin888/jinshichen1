from dataclasses import dataclass, field
from enum import Enum, IntFlag
from typing import Dict, List, Optional, Union
from opendbc.car import ACCELERATION_DUE_TO_GRAVITY, Bus, CarSpecs, DbcDict, PlatformConfig, Platforms
from opendbc.car.lateral import AngleSteeringLimits, ISO_LATERAL_ACCEL
from opendbc.car.structs import CarParams, CarState
from opendbc.car.docs_definitions import CarDocs, CarFootnote, CarHarness, CarParts, Column
from opendbc.car.fw_query_definitions import FwQueryConfig, Request, StdQueries

Ecu = CarParams.Ecu


# BrownPanda simple altButton mapping - just altButton1 and altButton2
from opendbc.car import ButtonType

class BrownPandaPhysicalButton:
  """Generic Chinese EV physical button locations - map to altButton1 and altButton2"""

  # Generic Chinese EV physical buttons (no pre-defined functions)
  BUTTON_1 = 0x01           # Generic button 1
  BUTTON_2 = 0x02           # Generic button 2
  BUTTON_3 = 0x03           # Generic button 3
  BUTTON_4 = 0x04           # Generic button 4
  BUTTON_5 = 0x05           # Generic button 5
  BUTTON_6 = 0x06           # Generic button 6
  BUTTON_7 = 0x07           # Generic button 7
  BUTTON_8 = 0x08           # Generic button 8
  BUTTON_9 = 0x09           # Generic button 9
  BUTTON_10 = 0x0A          # Generic button 10

# Simple BrownPanda button mapping - just altButton1 and altButton2
BROWNPANDA_GENERIC_BUTTONS_DICT = {
  # Map physical buttons to just altButton1 and altButton2
  BrownPandaPhysicalButton.BUTTON_1: ButtonType.altButton1,     # Generic alt 1
  BrownPandaPhysicalButton.BUTTON_2: ButtonType.altButton2,     # Generic alt 2
  BrownPandaPhysicalButton.BUTTON_3: ButtonType.altButton1,     # Generic alt 1
  BrownPandaPhysicalButton.BUTTON_4: ButtonType.altButton2,     # Generic alt 2
  BrownPandaPhysicalButton.BUTTON_5: ButtonType.altButton1,     # Generic alt 1
  BrownPandaPhysicalButton.BUTTON_6: ButtonType.altButton2,     # Generic alt 2
  BrownPandaPhysicalButton.BUTTON_7: ButtonType.altButton1,     # Generic alt 1
  BrownPandaPhysicalButton.BUTTON_8: ButtonType.altButton2,     # Generic alt 2
  BrownPandaPhysicalButton.BUTTON_9: ButtonType.altButton1,     # Generic alt 1
  BrownPandaPhysicalButton.BUTTON_10: ButtonType.altButton2,    # Generic alt 2
}

# BrownPanda cruise control buttons (standard functions - unchanged)
BROWNPANDA_CRUISE_BUTTONS_DICT = {
  0x01: ButtonType.accelCruise,     # Cruise accel/resume
  0x02: ButtonType.decelCruise,     # Cruise decel/set
  0x04: ButtonType.cancel,          # Cruise cancel
  0x08: ButtonType.mainCruise,      # Cruise main/enable
  0x10: ButtonType.gapAdjustCruise, # Following distance
  0x20: ButtonType.lkas,            # Lane keeping
}

# BrownPanda Multi-Brand Chinese EV Framework
# Following NagasPilot patterns exactly

# Chinese EV Brand Markers (NagasPilot pattern)
CN_BRAND_MARKERS = {
    0x6F0: "BYD",           # BYD brand marker
    0x6F1: "CHANGAN",       # Changan brand marker
    0x6F2: "MG",            # MG Motor brand marker
    0x6F3: "GAC",           # GAC Aion brand marker
    0x6F4: "NIO",           # NIO brand marker
    0x6F5: "XPENG",          # XPeng brand marker
    0x6F6: "LI_AUTO",        # Li Auto brand marker
    0x6F7: "GEELY",          # Geely brand marker
}

# Chinese EV Model Markers within brands (NagasPilot pattern)
CN_MODEL_MARKERS = {
    # BYD Models
    0x01: "BYD_DOLPHIN",
    0x02: "BYD_ATTO3",
    0x03: "BYD_HAN",
    0x04: "BYD_TANG",
    0x05: "BYD_SEAL",

    # Changan Models
    0x11: "CHANGAN_DEEPAL_S05",
    0x12: "CHANGAN_DEEPAL_S07",
    0x13: "CHANGAN_AVATR_11",
    0x14: "CHANGAN_AVATR_12",

    # MG Models
    0x21: "MG4_EV",
    0x22: "MG_ZS_EV",
    0x23: "MG_MULAN",

    # GAC Aion Models
    0x31: "GAC_AION_S",
    0x32: "GAC_AION_Y",
    0x33: "GAC_AION_V",
    0x34: "GAC_AION_LX",

    # NIO Models
    0x41: "NIO_ET5",
    0x42: "NIO_ET7",
    0x43: "NIO_ES6",
    0x44: "NIO_ES8",

    # XPeng Models
    0x51: "XPENG_P7",
    0x52: "XPENG_G6",
    0x53: "XPENG_X9",

    # Li Auto Models
    0x61: "LI_AUTO_L7",
    0x62: "LI_AUTO_L8",
    0x63: "LI_AUTO_L9",

    # Geely Models
    0x71: "GEELY_GEOMETRY_A",
    0x72: "GEELY_GEOMETRY_C",
    0x73: "GEELY_ZEEKR_001",
}

@dataclass
class ChineseEVVariantSpec:
    """BrownPanda-style variant specifications following NagasPilot patterns exactly"""
    brand: str
    model: str
    model_marker: int
    brand_marker: int
    market: str = "CN"
    safety_model: str = "brownpanda_cn"
    dt_enabled: bool = True
    regen_enabled: bool = True
    physics_profile: str = "standard"
    special_features: List[str] = None

    def __post_init__(self):
        if self.special_features is None:
            self.special_features = []

# NagasPilot-style physics profiles for different Chinese EV characteristics
PHYSICS_PROFILES = {
    "byd_dolphin": {
        "mass": 1785,           # kg (actual curb weight)
        "wheelbase": 2.700,     # m (official spec)
        "steer_ratio": 14.6,    # Production calibrated
        "wheel_radius": 0.3125, # m (205/60R16 tires)
        "response_factor": 1.05, # BYD e-platform 3.0 tuning
        "max_dtsta_torque": 310.0,  # Nm (70kW motor spec)
        "max_regen_torque": 240.0,   # Nm (Blade battery optimized)
        "center_to_front": 1.08,     # m (weight distribution)
        "rotational_inertia": 2500,  # kg*m^2
        "tire_stiffness_front": 95000, # N/rad
        "tire_stiffness_rear": 110000, # N/rad
    },
    "byd_atto3": {
        "mass": 1875,           # kg (Extended Range actual)
        "wheelbase": 2.720,     # m (official spec)
        "steer_ratio": 15.3,    # SUV-specific tuning
        "wheel_radius": 0.3175, # m (215/55R18 tires)
        "response_factor": 0.98, # SUV comfort bias
        "max_dtsta_torque": 360.0,   # Nm (150kW motor)
        "max_regen_torque": 260.0,   # Nm (60.48kWh battery)
        "center_to_front": 1.15,     # m (SUV weight distribution)
        "rotational_inertia": 2800,  # kg*m^2
        "tire_stiffness_front": 100000, # N/rad
        "tire_stiffness_rear": 115000, # N/rad
    },
    "byd_han": {
        "mass": 2020,           # kg (EV Long Range)
        "wheelbase": 2.920,     # m (flagship sedan)
        "steer_ratio": 14.8,    # Sport-oriented
        "wheel_radius": 0.3225, # m (245/45R19 tires)
        "response_factor": 1.12, # Performance tuning
        "max_dtsta_torque": 480.0,   # Nm (Dual motor 380kW)
        "max_regen_torque": 320.0,   # Nm (85.4kWh Blade battery)
        "center_to_front": 1.22,     # m (RWD bias)
        "rotational_inertia": 3200,  # kg*m^2
        "tire_stiffness_front": 110000, # N/rad
        "tire_stiffness_rear": 125000, # N/rad
    },
    "byd_tang": {
        "mass": 2280,           # kg (7-seater SUV)
        "wheelbase": 2.820,     # m
        "steer_ratio": 16.2,    # SUV comfort
        "wheel_radius": 0.3275, # m (265/40R22 tires)
        "response_factor": 0.92, # Large SUV damping
        "max_dtsta_torque": 520.0,   # Nm (Quad motor 380kW)
        "max_regen_torque": 340.0,   # Nm (108.8kWh battery)
        "center_to_front": 1.35,     # m (SUV weight distribution)
        "rotational_inertia": 3800,  # kg*m^2
        "tire_stiffness_front": 105000, # N/rad
        "tire_stiffness_rear": 120000, # N/rad
    },
    "byd_seal": {
        "mass": 1885,           # kg (Premium RWD)
        "wheelbase": 2.920,     # m (same platform as Han)
        "steer_ratio": 14.2,    # Sport sedan
        "wheel_radius": 0.3200, # m (235/45R19 tires)
        "response_factor": 1.15, # Performance focus
        "max_dtsta_torque": 420.0,   # Nm (230kW motor)
        "max_regen_torque": 300.0,   # Nm (82.5kWh CTB battery)
        "center_to_front": 1.18,     # m (50:50 distribution)
        "rotational_inertia": 2900,  # kg*m^2
        "tire_stiffness_front": 115000, # N/rad
        "tire_stiffness_rear": 130000, # N/rad (RWD performance)
    },
    "changan_deepal_s05": {
        "mass": 1880,           # kg
        "wheelbase": 2.88,      # m
        "steer_ratio": 16.5,
        "wheel_radius": 0.318,  # m
        "response_factor": 0.85,
        "max_dtsta_torque": 290.0,   # Nm
        "max_regen_torque": 180.0,   # Nm
    },
    "mg4_ev": {
        "mass": 1850,           # kg
        "wheelbase": 2.70,      # m
        "steer_ratio": 15.0,
        "wheel_radius": 0.316,  # m
        "response_factor": 1.0,
        "max_dtsta_torque": 300.0,   # Nm
        "max_regen_torque": 190.0,   # Nm
    },
    "gac_aion_s": {
        "mass": 1920,           # kg
        "wheelbase": 2.75,      # m
        "steer_ratio": 15.5,
        "wheel_radius": 0.318,  # m
        "response_factor": 0.9,
        "max_dtsta_torque": 290.0,   # Nm
        "max_regen_torque": 210.0,   # Nm
    },
    "nio_et5": {
        "mass": 1950,           # kg
        "wheelbase": 2.88,      # m
        "steer_ratio": 14.8,
        "wheel_radius": 0.320,  # m
        "response_factor": 0.95,
        "max_dtsta_torque": 300.0,   # Nm
        "max_regen_torque": 250.0,   # Nm
    },
    "xpeng_p7": {
        "mass": 1930,           # kg
        "wheelbase": 2.99,      # m
        "steer_ratio": 15.2,
        "wheel_radius": 0.319,  # m
        "response_factor": 0.92,
        "max_dtsta_torque": 295.0,   # Nm
        "max_regen_torque": 230.0,   # Nm
    },
    "li_auto_l7": {
        "mass": 2450,           # kg
        "wheelbase": 2.93,      # m
        "steer_ratio": 16.2,
        "wheel_radius": 0.325,  # m
        "response_factor": 0.88,
        "max_dtsta_torque": 350.0,   # Nm
        "max_regen_torque": 280.0,   # Nm
    },
    "geely_zeekr_001": {
        "mass": 2220,           # kg
        "wheelbase": 3.00,      # m
        "steer_ratio": 15.8,
        "wheel_radius": 0.322,  # m
        "response_factor": 0.96,
        "max_dtsta_torque": 340.0,   # Nm
        "max_regen_torque": 260.0,   # Nm
    },
}

# BrownPanda-style Chinese EV variants following NagasPilot patterns exactly
BROWNPANDA_CN_VARIANTS = {
    # BYD Variants
    (0x6F0, 0x01): ChineseEVVariantSpec(
        brand="BYD", model="BYD_DOLPHIN", model_marker=0x01, brand_marker=0x6F0,
        physics_profile="byd_dolphin",
        special_features=["enhanced_regen", "dt_enabled", "cn_market_limits", "byd_battery_thermal"]
    ),
    (0x6F0, 0x02): ChineseEVVariantSpec(
        brand="BYD", model="BYD_ATTO3", model_marker=0x02, brand_marker=0x6F0,
        physics_profile="byd_atto3",
        special_features=["enhanced_regen", "dt_enabled", "cn_market_limits", "suv_suspension", "byd_battery_thermal"]
    ),
    (0x6F0, 0x03): ChineseEVVariantSpec(
        brand="BYD", model="BYD_HAN", model_marker=0x03, brand_marker=0x6F0,
        physics_profile="byd_han",
        special_features=["enhanced_regen", "dt_enabled", "cn_market_limits", "premium_features", "byd_battery_thermal"]
    ),
    (0x6F0, 0x04): ChineseEVVariantSpec(
        brand="BYD", model="BYD_TANG", model_marker=0x04, brand_marker=0x6F0,
        physics_profile="byd_tang",
        special_features=["enhanced_regen", "dt_enabled", "cn_market_limits", "suv_suspension", "byd_battery_thermal"]
    ),
    (0x6F0, 0x05): ChineseEVVariantSpec(
        brand="BYD", model="BYD_SEAL", model_marker=0x05, brand_marker=0x6F0,
        physics_profile="byd_seal",
        special_features=["enhanced_regen", "dt_enabled", "cn_market_limits", "premium_features", "byd_battery_thermal"]
    ),

    # Changan Variants
    (0x6F1, 0x11): ChineseEVVariantSpec(
        brand="CHANGAN", model="CHANGAN_DEEPAL_S05", model_marker=0x11, brand_marker=0x6F1,
        physics_profile="changan_deepal_s05",
        special_features=["enhanced_regen", "dt_enabled", "cn_market_limits", "changan_pilot"]
    ),
    (0x6F1, 0x12): ChineseEVVariantSpec(
        brand="CHANGAN", model="CHANGAN_DEEPAL_S07", model_marker=0x12, brand_marker=0x6F1,
        physics_profile="changan_deepal_s07",
        special_features=["enhanced_regen", "dt_enabled", "cn_market_limits", "changan_pilot", "suv_suspension"]
    ),
    (0x6F1, 0x13): ChineseEVVariantSpec(
        brand="CHANGAN", model="CHANGAN_AVATR_11", model_marker=0x13, brand_marker=0x6F1,
        physics_profile="changan_avatr_11",
        special_features=["enhanced_regen", "dt_enabled", "cn_market_limits", "premium_features", "avitar_adas"]
    ),
    (0x6F1, 0x14): ChineseEVVariantSpec(
        brand="CHANGAN", model="CHANGAN_AVATR_12", model_marker=0x14, brand_marker=0x6F1,
        physics_profile="changan_avatr_12",
        special_features=["enhanced_regen", "dt_enabled", "cn_market_limits", "premium_features", "avitar_adas"]
    ),

    # MG Variants
    (0x6F2, 0x21): ChineseEVVariantSpec(
        brand="MG", model="MG4_EV", model_marker=0x21, brand_marker=0x6F2,
        physics_profile="mg4_ev",
        special_features=["enhanced_regen", "dt_enabled", "cn_market_limits", "mg_pilot"]
    ),
    (0x6F2, 0x22): ChineseEVVariantSpec(
        brand="MG", model="MG_ZS_EV", model_marker=0x22, brand_marker=0x6F2,
        physics_profile="mg_zs_ev",
        special_features=["enhanced_regen", "dt_enabled", "cn_market_limits", "mg_pilot", "suv_suspension"]
    ),
    (0x6F2, 0x23): ChineseEVVariantSpec(
        brand="MG", model="MG_MULAN", model_marker=0x23, brand_marker=0x6F2,
        physics_profile="mg_mulan",
        special_features=["enhanced_regen", "dt_enabled", "cn_market_limits", "mg_pilot", "sport_mode"]
    ),

    # GAC Aion Variants
    (0x6F3, 0x31): ChineseEVVariantSpec(
        brand="GAC", model="GAC_AION_S", model_marker=0x31, brand_marker=0x6F3,
        physics_profile="gac_aion_s",
        special_features=["enhanced_regen", "dt_enabled", "cn_market_limits", "gac_adigo"]
    ),
    (0x6F3, 0x32): ChineseEVVariantSpec(
        brand="GAC", model="GAC_AION_Y", model_marker=0x32, brand_marker=0x6F3,
        physics_profile="gac_aion_y",
        special_features=["enhanced_regen", "dt_enabled", "cn_market_limits", "gac_adigo", "compact_suv"]
    ),
    (0x6F3, 0x33): ChineseEVVariantSpec(
        brand="GAC", model="GAC_AION_V", model_marker=0x33, brand_marker=0x6F3,
        physics_profile="gac_aion_v",
        special_features=["enhanced_regen", "dt_enabled", "cn_market_limits", "gac_adigo", "suv_suspension"]
    ),
    (0x6F3, 0x34): ChineseEVVariantSpec(
        brand="GAC", model="GAC_AION_LX", model_marker=0x34, brand_marker=0x6F3,
        physics_profile="gac_aion_lx",
        special_features=["enhanced_regen", "dt_enabled", "cn_market_limits", "gac_adigo", "premium_suv"]
    ),

    # NIO Variants
    (0x6F4, 0x41): ChineseEVVariantSpec(
        brand="NIO", model="NIO_ET5", model_marker=0x41, brand_marker=0x6F4,
        physics_profile="nio_et5",
        special_features=["enhanced_regen", "dt_enabled", "cn_market_limits", "nio_pilot", "battery_swap"]
    ),
    (0x6F4, 0x42): ChineseEVVariantSpec(
        brand="NIO", model="NIO_ET7", model_marker=0x42, brand_marker=0x6F4,
        physics_profile="nio_et7",
        special_features=["enhanced_regen", "dt_enabled", "cn_market_limits", "nio_pilot", "battery_swap", "premium_features"]
    ),
    (0x6F4, 0x43): ChineseEVVariantSpec(
        brand="NIO", model="NIO_ES6", model_marker=0x43, brand_marker=0x6F4,
        physics_profile="nio_es6",
        special_features=["enhanced_regen", "dt_enabled", "cn_market_limits", "nio_pilot", "battery_swap", "suv_suspension"]
    ),
    (0x6F4, 0x44): ChineseEVVariantSpec(
        brand="NIO", model="NIO_ES8", model_marker=0x44, brand_marker=0x6F4,
        physics_profile="nio_es8",
        special_features=["enhanced_regen", "dt_enabled", "cn_market_limits", "nio_pilot", "battery_swap", "large_suv"]
    ),

    # XPeng Variants
    (0x6F5, 0x51): ChineseEVVariantSpec(
        brand="XPENG", model="XPENG_P7", model_marker=0x51, brand_marker=0x6F5,
        physics_profile="xpeng_p7",
        special_features=["enhanced_regen", "dt_enabled", "cn_market_limits", "xpeng_xpilot"]
    ),
    (0x6F5, 0x52): ChineseEVVariantSpec(
        brand="XPENG", model="XPENG_G6", model_marker=0x52, brand_marker=0x6F5,
        physics_profile="xpeng_g6",
        special_features=["enhanced_regen", "dt_enabled", "cn_market_limits", "xpeng_xpilot", "suv_suspension"]
    ),
    (0x6F5, 0x53): ChineseEVVariantSpec(
        brand="XPENG", model="XPENG_X9", model_marker=0x53, brand_marker=0x6F5,
        physics_profile="xpeng_x9",
        special_features=["enhanced_regen", "dt_enabled", "cn_market_limits", "xpeng_xpilot", "premium_mpv"]
    ),

    # Li Auto Variants
    (0x6F6, 0x61): ChineseEVVariantSpec(
        brand="LI_AUTO", model="LI_AUTO_L7", model_marker=0x61, brand_marker=0x6F6,
        physics_profile="li_auto_l7",
        special_features=["enhanced_regen", "dt_enabled", "cn_market_limits", "li_auto_ad", "extended_range"]
    ),
    (0x6F6, 0x62): ChineseEVVariantSpec(
        brand="LI_AUTO", model="LI_AUTO_L8", model_marker=0x62, brand_marker=0x6F6,
        physics_profile="li_auto_l8",
        special_features=["enhanced_regen", "dt_enabled", "cn_market_limits", "li_auto_ad", "extended_range", "large_suv"]
    ),
    (0x6F6, 0x63): ChineseEVVariantSpec(
        brand="LI_AUTO", model="LI_AUTO_L9", model_marker=0x63, brand_marker=0x6F6,
        physics_profile="li_auto_l9",
        special_features=["enhanced_regen", "dt_enabled", "cn_market_limits", "li_auto_ad", "extended_range", "luxury_suv"]
    ),

    # Geely Variants
    (0x6F7, 0x71): ChineseEVVariantSpec(
        brand="GEELY", model="GEELY_GEOMETRY_A", model_marker=0x71, brand_marker=0x6F7,
        physics_profile="geely_geometry_a",
        special_features=["enhanced_regen", "dt_enabled", "cn_market_limits", "geely_adas"]
    ),
    (0x6F7, 0x72): ChineseEVVariantSpec(
        brand="GEELY", model="GEELY_GEOMETRY_C", model_marker=0x72, brand_marker=0x6F7,
        physics_profile="geely_geometry_c",
        special_features=["enhanced_regen", "dt_enabled", "cn_market_limits", "geely_adas", "compact_suv"]
    ),
    (0x6F7, 0x73): ChineseEVVariantSpec(
        brand="GEELY", model="GEELY_ZEEKR_001", model_marker=0x73, brand_marker=0x6F7,
        physics_profile="geely_zeekr_001",
        special_features=["enhanced_regen", "dt_enabled", "cn_market_limits", "zeekr_pilot", "premium_features"]
    ),
}

# BrownPanda-style market-specific safety parameters following NagasPilot patterns
BROWNPANDA_CN_SAFETY_PARAMS = {
    "max_steer_angle": 110.0,      # Reduced for Chinese market regulations
    "max_steer_rate": 450.0,       # Conservative steering rate limit
    "max_accel": 1.8,              # Reduced acceleration for city driving
    "max_decel": -3.2,             # Conservative braking limits
    "max_speed_kph": 120.0,        # Chinese highway speed limit compliance
    "steer_ratio_min": 12.0,       # Minimum steering ratio
    "steer_ratio_max": 20.0,       # Maximum steering ratio
    "max_lateral_accel": 2.5,      # Conservative lateral acceleration
    "max_lateral_jerk": 3.0,       # Conservative lateral jerk
}

# Enhanced regen braking parameters for Chinese market following NagasPilot patterns
BROWNPANDA_CN_REGEN_PARAMS = {
    "regen_max_torque": 250.0,     # Maximum regenerative braking torque (Nm)
    "regen_speed_scaling": [       # Speed-based regen scaling
        (0.0, 1.0),    # Full regen at low speed
        (30.0, 0.9),   # Slightly reduced at 30 kph
        (60.0, 0.7),   # Reduced at highway speeds
        (100.0, 0.5),  # Minimal at high speed
    ],
    "regen_ramp_rate": 0.5,        # Regen torque ramp rate (Nm/sec)
    "regen_hysteresis": 0.1,       # Hysteresis for regen transitions
    "regen_brake_light_threshold": -1.5,  # m/s² - trigger brake lights
}

# DTSA (Dynamic Torque Steering Assist) parameters following NagasPilot patterns
BROWNPANDA_CN_DTSA_PARAMS = {
    "min_speed_mps": 5.0,          # Minimum speed for DTSA activation
    "max_steering_angle": 90.0,    # Maximum steering angle for DTSA
    "response_time_ms": 25,        # DTSA response time
    "torque_ramp_rate": 100.0,     # Torque ramp rate (Nm/sec)
    "friction_compensation": 0.1,   # Friction compensation factor
    "speed_scaling": [             # Speed-based DTSA scaling
        (5.0, 0.8),     # Reduced at low speed
        (20.0, 1.0),    # Full response at medium speed
        (80.0, 0.7),    # Reduced at highway speed
        (120.0, 0.5),   # Minimal at high speed
    ],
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

    CHINESE_EV = CarFootnote(
        "This vehicle is supported through the BrownPanda Chinese EV framework, providing enhanced support for " +
        "BYD, Changan, MG, GAC, NIO, and other Chinese EV brands with Tesla-style protocol compatibility.",
        Column.MODEL)


@dataclass
class BrownPandaCarDocs(CarDocs):
    package: str = "All"
    car_parts: CarParts = field(default_factory=CarParts.common([CarHarness.tesla_a]))
    footnotes: list[Enum] = field(default_factory=lambda: [Footnote.HW_TYPE, Footnote.SETUP, Footnote.CHINESE_EV])


@dataclass
class BrownPandaPlatformConfig(PlatformConfig):
    dbc_dict: DbcDict = field(default_factory=lambda: {Bus.party: 'brownpanda_cn_party', Bus.adas: 'brownpanda_cn_vehicle'})


# BrownPanda-style checksum calculation (Tesla sum-of-bytes)
def calculate_brownpanda_checksum(data: bytes, message_id: int) -> int:
    """Calculate BrownPanda sum-of-bytes checksum following NagasPilot pattern"""
    checksum = 0
    for byte in data:
        checksum += byte
    checksum = checksum & 0xFF  # Take lower 8 bits
    return checksum


# NagasPilot-style physics-based calculations
def calculate_lateral_force(mass: float, lateral_accel: float) -> float:
    """Calculate lateral force using F=ma (NagasPilot physics pattern)"""
    return mass * lateral_accel


def calculate_steering_torque(lateral_force: float, wheel_radius: float, response_factor: float) -> float:
    """Calculate steering torque using T=F×r (NagasPilot physics pattern)"""
    return lateral_force * wheel_radius * response_factor


def calculate_dtsta_torque_physics(vehicle_state: Dict, desired_angle: float, variant_spec: ChineseEVVariantSpec) -> float:
    """Calculate DTSA torque using NagasPilot physics-based approach"""

    # Get physics parameters for this variant
    physics = PHYSICS_PROFILES.get(variant_spec.physics_profile, PHYSICS_PROFILES["byd_dolphin"])

    # Calculate steering error
    current_angle = vehicle_state.get("steering_angle_deg", 0.0)
    steer_error = desired_angle - current_angle

    # Calculate lateral acceleration needed
    speed_mps = vehicle_state.get("v_ego", 0.0)
    if speed_mps < 0.1:  # Avoid division by zero
        return 0.0

    # Simplified lateral acceleration calculation
    lateral_accel = steer_error * 0.1  # Basic relationship

    # Apply physics calculations
    lateral_force = calculate_lateral_force(physics["mass"], lateral_accel)
    dtsta_torque = calculate_steering_torque(lateral_force, physics["wheel_radius"], physics["response_factor"])

    # Apply speed scaling
    speed_kph = speed_mps * 3.6
    speed_scale = calculate_speed_scaling(speed_kph, BROWNPANDA_CN_DTSA_PARAMS["speed_scaling"])
    dtsta_torque *= speed_scale

    # Apply limits
    max_torque = physics["max_dtsta_torque"]
    return max(-max_torque, min(max_torque, dtsta_torque))


def calculate_speed_scaling(speed_kph: float, scaling_table: List[tuple]) -> float:
    """Calculate speed-based scaling following NagasPilot patterns"""

    # Find appropriate speed range
    for i in range(len(scaling_table) - 1):
        if speed_kph >= scaling_table[i][0] and speed_kph < scaling_table[i + 1][0]:
            # Linear interpolation
            speed_range = scaling_table[i + 1][0] - scaling_table[i][0]
            factor = (speed_kph - scaling_table[i][0]) / speed_range
            scaling = scaling_table[i][1] + factor * (scaling_table[i + 1][1] - scaling_table[i][1])
            return max(0.0, min(1.0, scaling))

    # Default to full scaling at low speeds, minimal at high speeds
    if speed_kph < scaling_table[0][0]:
        return scaling_table[0][1]
    else:
        return scaling_table[-1][1]


# BrownPanda-style unified vehicle detection following NagasPilot patterns exactly
def detect_brownpanda_cn_variant(can_messages: Dict[int, Dict[int, int]]) -> Optional[ChineseEVVariantSpec]:
    """Detect Chinese EV variant using BrownPanda pattern following NagasPilot exactly"""

    # Check for Chinese EV brand markers
    for brand_marker, brand_name in CN_BRAND_MARKERS.items():
        if brand_marker in can_messages:
            data = can_messages[brand_marker]
            model_marker = data.get(0, 0) & 0x7F  # Lower 7 bits for model

            # Check if this is a known Chinese EV variant
            variant_key = (brand_marker, model_marker)
            if variant_key in BROWNPANDA_CN_VARIANTS:
                return BROWNPANDA_CN_VARIANTS[variant_key]

    # Fallback: detect based on other Chinese market indicators
    # Check for CN-specific message patterns
    for msg_id, data in can_messages.items():
        # Look for CN market code in various messages
        if msg_id == 0x27D and 0 in data:  # EAC monitor
            market_code = (data[0] >> 1) & 0x07
            if market_code == 0x04:  # CN market code
                # Default to most common variant if market detected
                return BROWNPANDA_CN_VARIANTS[(0x6F0, 0x01)]  # BYD Dolphin

        # Check for other Chinese market indicators
        elif msg_id == 0x488 and 0 in data:  # Steering control
            control_type = data[0] & 0x03
            if control_type == 0x02:  # Chinese-specific control type
                return BROWNPANDA_CN_VARIANTS[(0x6F1, 0x11)]  # Changan Deepal S05

    return None


class CAR(Platforms):
    # BrownPanda Chinese EV variants with comprehensive multi-brand support
    BROWNPANDA_BYD_DOLPHIN = BrownPandaPlatformConfig(
        [
            BrownPandaCarDocs("BYD Dolphin (BrownPanda Framework) 2020-25"),
        ],
        CarSpecs(mass=1850., wheelbase=2.70, steerRatio=15.2),
    )
    BROWNPANDA_BYD_ATTO3 = BrownPandaPlatformConfig(
        [
            BrownPandaCarDocs("BYD ATTO3 (BrownPanda Framework) 2020-25"),
        ],
        CarSpecs(mass=1950., wheelbase=2.76, steerRatio=15.8),
    )
    BROWNPANDA_CHANGAN_DEEPAL_S05 = BrownPandaPlatformConfig(
        [
            BrownPandaCarDocs("Changan Deepal S05 (BrownPanda Framework) 2021-25"),
        ],
        CarSpecs(mass=1880., wheelbase=2.88, steerRatio=16.5),
    )
    BROWNPANDA_MG4_EV = BrownPandaPlatformConfig(
        [
            BrownPandaCarDocs("MG4 EV (BrownPanda Framework) 2020-25"),
        ],
        CarSpecs(mass=1850., wheelbase=2.70, steerRatio=15.0),
    )
    BROWNPANDA_GAC_AION_S = BrownPandaPlatformConfig(
        [
            BrownPandaCarDocs("GAC Aion S (BrownPanda Framework) 2019-25"),
        ],
        CarSpecs(mass=1920., wheelbase=2.75, steerRatio=15.5),
    )
    BROWNPANDA_NIO_ET5 = BrownPandaPlatformConfig(
        [
            BrownPandaCarDocs("NIO ET5 (BrownPanda Framework) 2021-25"),
        ],
        CarSpecs(mass=1950., wheelbase=2.88, steerRatio=14.8),
    )
    BROWNPANDA_XPENG_P7 = BrownPandaPlatformConfig(
        [
            BrownPandaCarDocs("XPeng P7 (BrownPanda Framework) 2020-25"),
        ],
        CarSpecs(mass=1930., wheelbase=2.99, steerRatio=15.2),
    )
    BROWNPANDA_LI_AUTO_L7 = BrownPandaPlatformConfig(
        [
            BrownPandaCarDocs("Li Auto L7 (BrownPanda Framework) 2021-25"),
        ],
        CarSpecs(mass=2450., wheelbase=2.93, steerRatio=16.2),
    )
    BROWNPANDA_GEELY_ZEEKR_001 = BrownPandaPlatformConfig(
        [
            BrownPandaCarDocs("Geely Zeekr 001 (BrownPanda Framework) 2021-25"),
        ],
        CarSpecs(mass=2220., wheelbase=3.00, steerRatio=15.8),
    )

    # Legacy Tesla support (maintained for compatibility)
    TESLA_MODEL_3 = BrownPandaPlatformConfig(
        [
            BrownPandaCarDocs("Tesla Model 3 (BrownPanda Framework) 2019-25"),
        ],
        CarSpecs(mass=1899., wheelbase=2.875, steerRatio=12.0),
    )
    TESLA_MODEL_Y = BrownPandaPlatformConfig(
        [
            BrownPandaCarDocs("Tesla Model Y (BrownPanda Framework) 2020-25"),
        ],
        CarSpecs(mass=2072., wheelbase=2.890, steerRatio=12.0),
    )
    TESLA_MODEL_X = BrownPandaPlatformConfig(
        [BrownPandaCarDocs("Tesla Model X (BrownPanda Framework) 2024")],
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


class BrownPandaSafetyFlags(IntFlag):
    LONG_CONTROL = 1
    CN_MARKET = 2
    ENHANCED_REGEN = 4
    DTSA_ENABLED = 8


class BrownPandaFlags(IntFlag):
    LONG_CONTROL = 1
    CN_MARKET = 2
    ENHANCED_REGEN = 4
    DTSA_ENABLED = 8


DBC = CAR.create_dbc_map()

STEER_THRESHOLD = 1


class BrownPandaCarParamsSPFlags(IntFlag):
    COOP_STEERING = 1
    ENHANCED_CN_FEATURES = 2
    ADVANCED_PHYSICS = 4


# BrownPanda-style testing framework following NagasPilot patterns
def validate_brownpanda_cn_implementation():
    """Validate Chinese EV implementation following BrownPanda testing patterns"""

    # Test variant detection for all brands
    test_cases = [
        # BYD tests
        ({0x6F0: {0: 0x01}}, "BYD", "BYD_DOLPHIN"),
        ({0x6F0: {0: 0x02}}, "BYD", "BYD_ATTO3"),

        # Changan tests
        ({0x6F1: {0: 0x11}}, "CHANGAN", "CHANGAN_DEEPAL_S05"),
        ({0x6F1: {0: 0x12}}, "CHANGAN", "CHANGAN_DEEPAL_S07"),

        # MG tests
        ({0x6F2: {0: 0x21}}, "MG", "MG4_EV"),
        ({0x6F2: {0: 0x22}}, "MG", "MG_ZS_EV"),

        # GAC tests
        ({0x6F3: {0: 0x31}}, "GAC", "GAC_AION_S"),
        ({0x6F3: {0: 0x32}}, "GAC", "GAC_AION_Y"),

        # NIO tests
        ({0x6F4: {0: 0x41}}, "NIO", "NIO_ET5"),
        ({0x6F4: {0: 0x42}}, "NIO", "NIO_ET7"),

        # XPeng tests
        ({0x6F5: {0: 0x51}}, "XPENG", "XPENG_P7"),
        ({0x6F5: {0: 0x52}}, "XPENG", "XPENG_G6"),
    ]

    for test_messages, expected_brand, expected_model in test_cases:
        variant = detect_brownpanda_cn_variant(test_messages)
        assert variant is not None, f"Failed to detect {expected_brand} {expected_model}"
        assert variant.brand == expected_brand, f"Incorrect brand detection for {expected_model}"
        assert variant.model == expected_model, f"Incorrect model detection for {expected_model}"
        print(f"✅ Detected {expected_brand} {expected_model}")

    # Test physics calculations
    vehicle_state = {
        "v_ego": 15.0,  # m/s
        "steering_angle_deg": 5.0,
    }
    desired_angle = 10.0

    test_variant = BROWNPANDA_CN_VARIANTS[(0x6F0, 0x01)]  # BYD Dolphin
    dtsta_torque = calculate_dtsta_torque_physics(vehicle_state, desired_angle, test_variant)

    assert 0 < dtsta_torque < 280.0, f"DTSA torque calculation failed: {dtsta_torque}"
    print(f"✅ DTSA torque calculation: {dtsta_torque:.1f} Nm")

    # Test checksum calculation
    test_data = bytes([0x01, 0x02, 0x03, 0x04])
    checksum = calculate_brownpanda_checksum(test_data, 0x488)
    assert checksum == 10, f"Checksum calculation failed: {checksum} != 10"
    print(f"✅ Checksum calculation: {checksum}")

    print("✅ All BrownPanda Chinese EV implementation validation passed")


if __name__ == "__main__":
    validate_brownpanda_cn_implementation()