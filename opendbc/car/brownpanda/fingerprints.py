#!/usr/bin/env python3
from opendbc.car.brownpanda.values import CAR

# BrownPanda Chinese EV Framework Fingerprints
# Following NagasPilot patterns for multi-brand Chinese EV support

# BYD fingerprints
FINGERPRINTS = {
  CAR.BROWNPANDA_BYD_DOLPHIN: [
    {
      0x6F0: 1,  # BYD brand marker with Dolphin model
      0x27D: 9,  # CN market code in EAC monitor
      0x488: 8,  # Enhanced steering control
      0x2B9: 8,  # Enhanced longitudinal control
      0x118: 8,  # DI_systemStatus
      0x257: 8,  # DI_speed
      0x286: 8,  # DI_state
      0x370: 8,  # EPAS3S_sysStatus
    },
  ],
  
  CAR.BROWNPANDA_BYD_ATTO3: [
    {
      0x6F0: 2,  # BYD brand marker with ATTO3 model
      0x27D: 9,  # CN market code in EAC monitor
      0x488: 8,  # Enhanced steering control
      0x2B9: 8,  # Enhanced longitudinal control
      0x118: 8,  # DI_systemStatus
      0x257: 8,  # DI_speed
      0x286: 8,  # DI_state
      0x370: 8,  # EPAS3S_sysStatus
    },
  ],
  
  CAR.BROWNPANDA_CHANGAN_DEEPAL_S05: [
    {
      0x6F1: 0x11,  # Changan brand marker with Deepal S05 model
      0x27D: 9,  # CN market code in EAC monitor
      0x488: 8,  # Enhanced steering control
      0x2B9: 8,  # Enhanced longitudinal control
      0x118: 8,  # DI_systemStatus
      0x257: 8,  # DI_speed
      0x286: 8,  # DI_state
      0x370: 8,  # EPAS3S_sysStatus
    },
  ],
  
  CAR.BROWNPANDA_MG4_EV: [
    {
      0x6F2: 0x21,  # MG brand marker with MG4 EV model
      0x27D: 9,  # CN market code in EAC monitor
      0x488: 8,  # Enhanced steering control
      0x2B9: 8,  # Enhanced longitudinal control
      0x118: 8,  # DI_systemStatus
      0x257: 8,  # DI_speed
      0x286: 8,  # DI_state
      0x370: 8,  # EPAS3S_sysStatus
    },
  ],
  
  CAR.BROWNPANDA_GAC_AION_S: [
    {
      0x6F3: 0x31,  # GAC brand marker with Aion S model
      0x27D: 9,  # CN market code in EAC monitor
      0x488: 8,  # Enhanced steering control
      0x2B9: 8,  # Enhanced longitudinal control
      0x118: 8,  # DI_systemStatus
      0x257: 8,  # DI_speed
      0x286: 8,  # DI_state
      0x370: 8,  # EPAS3S_sysStatus
    },
  ],
  
  CAR.BROWNPANDA_NIO_ET5: [
    {
      0x6F4: 0x41,  # NIO brand marker with ET5 model
      0x27D: 9,  # CN market code in EAC monitor
      0x488: 8,  # Enhanced steering control
      0x2B9: 8,  # Enhanced longitudinal control
      0x118: 8,  # DI_systemStatus
      0x257: 8,  # DI_speed
      0x286: 8,  # DI_state
      0x370: 8,  # EPAS3S_sysStatus
    },
  ],
  
  CAR.BROWNPANDA_XPENG_P7: [
    {
      0x6F5: 0x51,  # XPeng brand marker with P7 model
      0x27D: 9,  # CN market code in EAC monitor
      0x488: 8,  # Enhanced steering control
      0x2B9: 8,  # Enhanced longitudinal control
      0x118: 8,  # DI_systemStatus
      0x257: 8,  # DI_speed
      0x286: 8,  # DI_state
      0x370: 8,  # EPAS3S_sysStatus
    },
  ],
  
  CAR.BROWNPANDA_LI_AUTO_L7: [
    {
      0x6F6: 0x61,  # Li Auto brand marker with L7 model
      0x27D: 9,  # CN market code in EAC monitor
      0x488: 8,  # Enhanced steering control
      0x2B9: 8,  # Enhanced longitudinal control
      0x118: 8,  # DI_systemStatus
      0x257: 8,  # DI_speed
      0x286: 8,  # DI_state
      0x370: 8,  # EPAS3S_sysStatus
    },
  ],
  
  CAR.BROWNPANDA_GEELY_ZEEKR_001: [
    {
      0x6F7: 0x73,  # Geely brand marker with Zeekr 001 model
      0x27D: 9,  # CN market code in EAC monitor
      0x488: 8,  # Enhanced steering control
      0x2B9: 8,  # Enhanced longitudinal control
      0x118: 8,  # DI_systemStatus
      0x257: 8,  # DI_speed
      0x286: 8,  # DI_state
      0x370: 8,  # EPAS3S_sysStatus
    },
  ],
  
  # Legacy Tesla support (maintained for compatibility)
  CAR.TESLA_MODEL_3: [
    {
      0x118: 8,  # DI_systemStatus
      0x257: 8,  # DI_speed
      0x286: 8,  # DI_state
      0x370: 8,  # EPAS3S_sysStatus
    },
  ],
  
  CAR.TESLA_MODEL_Y: [
    {
      0x118: 8,  # DI_systemStatus
      0x257: 8,  # DI_speed
      0x286: 8,  # DI_state
      0x370: 8,  # EPAS3S_sysStatus
    },
  ],
  
  CAR.TESLA_MODEL_X: [
    {
      0x118: 8,  # DI_systemStatus
      0x257: 8,  # DI_speed
      0x286: 8,  # DI_state
      0x370: 8,  # EPAS3S_sysStatus
    },
  ],
}

# Enhanced fingerprints with additional Chinese EV models
ENHANCED_FINGERPRINTS = {
  # Additional BYD models
  "BYD_HAN": {
    0x6F0: 3,  # BYD Han model
    0x27D: 9,
    0x488: 8,
    0x2B9: 8,
  },
  
  "BYD_TANG": {
    0x6F0: 4,  # BYD Tang model
    0x27D: 9,
    0x488: 8,
    0x2B9: 8,
  },
  
  "BYD_SEAL": {
    0x6F0: 5,  # BYD Seal model
    0x27D: 9,
    0x488: 8,
    0x2B9: 8,
  },
  
  # Additional Changan models
  "CHANGAN_DEEPAL_S07": {
    0x6F1: 0x12,  # Changan Deepal S07
    0x27D: 9,
    0x488: 8,
    0x2B9: 8,
  },
  
  "CHANGAN_AVATR_11": {
    0x6F1: 0x13,  # Changan Avatr 11
    0x27D: 9,
    0x488: 8,
    0x2B9: 8,
  },
  
  "CHANGAN_AVATR_12": {
    0x6F1: 0x14,  # Changan Avatr 12
    0x27D: 9,
    0x488: 8,
    0x2B9: 8,
  },
  
  # Additional MG models
  "MG_ZS_EV": {
    0x6F2: 0x22,  # MG ZS EV
    0x27D: 9,
    0x488: 8,
    0x2B9: 8,
  },
  
  "MG_MULAN": {
    0x6F2: 0x23,  # MG Mulan
    0x27D: 9,
    0x488: 8,
    0x2B9: 8,
  },
  
  # Additional GAC models
  "GAC_AION_Y": {
    0x6F3: 0x32,  # GAC Aion Y
    0x27D: 9,
    0x488: 8,
    0x2B9: 8,
  },
  
  "GAC_AION_V": {
    0x6F3: 0x33,  # GAC Aion V
    0x27D: 9,
    0x488: 8,
    0x2B9: 8,
  },
  
  "GAC_AION_LX": {
    0x6F3: 0x34,  # GAC Aion LX
    0x27D: 9,
    0x488: 8,
    0x2B9: 8,
  },
  
  # Additional NIO models
  "NIO_ET7": {
    0x6F4: 0x42,  # NIO ET7
    0x27D: 9,
    0x488: 8,
    0x2B9: 8,
  },
  
  "NIO_ES6": {
    0x6F4: 0x43,  # NIO ES6
    0x27D: 9,
    0x488: 8,
    0x2B9: 8,
  },
  
  "NIO_ES8": {
    0x6F4: 0x44,  # NIO ES8
    0x27D: 9,
    0x488: 8,
    0x2B9: 8,
  },
  
  # Additional XPeng models
  "XPENG_G6": {
    0x6F5: 0x52,  # XPeng G6
    0x27D: 9,
    0x488: 8,
    0x2B9: 8,
  },
  
  "XPENG_X9": {
    0x6F5: 0x53,  # XPeng X9
    0x27D: 9,
    0x488: 8,
    0x2B9: 8,
  },
  
  # Additional Li Auto models
  "LI_AUTO_L8": {
    0x6F6: 0x62,  # Li Auto L8
    0x27D: 9,
    0x488: 8,
    0x2B9: 8,
  },
  
  "LI_AUTO_L9": {
    0x6F6: 0x63,  # Li Auto L9
    0x27D: 9,
    0x488: 8,
    0x2B9: 8,
  },
  
  # Additional Geely models
  "GEELY_GEOMETRY_A": {
    0x6F7: 0x71,  # Geely Geometry A
    0x27D: 9,
    0x488: 8,
    0x2B9: 8,
  },
  
  "GEELY_GEOMETRY_C": {
    0x6F7: 0x72,  # Geely Geometry C
    0x27D: 9,
    0x488: 8,
    0x2B9: 8,
  },
}

# Market-specific fingerprints for different regions
MARKET_FINGERPRINTS = {
  "CN_MARKET": {
    0x27D: 9,  # CN market code
    0x488: 8,  # Enhanced steering with DTSA
    0x2B9: 8,  # Enhanced longitudinal with regen
  },
  
  "INTL_MARKET": {
    0x118: 8,  # Standard Tesla messages
    0x257: 8,
    0x286: 8,
    0x370: 8,
  },
}

# Physics profile fingerprints for different vehicle characteristics
PHYSICS_FINGERPRINTS = {
  "COMPACT_SEDAN": {
    "mass_range": [1600, 1900],  # kg
    "wheelbase_range": [2.6, 2.8],  # m
    "steer_ratio_range": [14.5, 16.5],
  },
  
  "SUV": {
    "mass_range": [1900, 2200],  # kg
    "wheelbase_range": [2.7, 3.0],  # m
    "steer_ratio_range": [15.5, 17.5],
  },
  
  "LUXURY_SEDAN": {
    "mass_range": [1800, 2400],  # kg
    "wheelbase_range": [2.8, 3.2],  # m
    "steer_ratio_range": [14.0, 16.0],
  },
  
  "EXTENDED_RANGE": {
    "mass_range": [2200, 2600],  # kg
    "wheelbase_range": [2.9, 3.1],  # m
    "steer_ratio_range": [16.0, 18.0],
  },
}

# BrownPanda framework validation fingerprints
FRAMEWORK_FINGERPRINTS = {
  "BROWNPANDA_VALID": {
    0x6F0: 8,  # BYD brand marker
    0x6F1: 8,  # Changan brand marker
    0x6F2: 8,  # MG brand marker
    0x6F3: 8,  # GAC brand marker
    0x6F4: 8,  # NIO brand marker
    0x6F5: 8,  # XPeng brand marker
    0x6F6: 8,  # Li Auto brand marker
    0x6F7: 8,  # Geely brand marker
  },
  
  "TESLA_COMPATIBILITY": {
    0x488: 8,  # Steering control
    0x2B9: 8,  # Longitudinal control
    0x27D: 8,  # EAC monitor
  },
}

# Enhanced validation function for BrownPanda framework
def validate_brownpanda_fingerprint(fingerprint):
  """Validate fingerprint against BrownPanda Chinese EV framework"""
  
  # Check for Chinese EV brand markers
  brand_markers_found = []
  for brand_marker in [0x6F0, 0x6F1, 0x6F2, 0x6F3, 0x6F4, 0x6F5, 0x6F6, 0x6F7]:
    if brand_marker in fingerprint:
      brand_markers_found.append(brand_marker)
  
  if not brand_markers_found:
    return False, "No Chinese EV brand markers found"
  
  # Check for Tesla protocol compatibility
  tesla_messages = [0x488, 0x2B9, 0x27D, 0x118, 0x257, 0x286, 0x370]
  tesla_compat = all(msg in fingerprint for msg in tesla_messages)
  
  if not tesla_compat:
    return False, "Tesla protocol compatibility missing"
  
  # Check for CN market indicators
  cn_market_found = False
  if 0x27D in fingerprint and 0 in fingerprint[0x27D]:
    market_code = (fingerprint[0x27D][0] >> 1) & 0x07
    if market_code == 0x04:  # CN market code
      cn_market_found = True
  
  if not cn_market_found:
    return False, "Chinese market indicators missing"
  
  return True, f"Valid BrownPanda framework with brands: {brand_markers_found}"

# Test validation
if __name__ == "__main__":
  # Test BYD Dolphin fingerprint
  test_fingerprint = {
    0x6F0: {0: 0x01},  # BYD Dolphin
    0x27D: {0: 0x09},  # CN market
    0x488: 8,
    0x2B9: 8,
    0x118: 8,
    0x257: 8,
    0x286: 8,
    0x370: 8,
  }
  
  valid, message = validate_brownpanda_fingerprint(test_fingerprint)
  print(f"BrownPanda validation: {valid} - {message}")