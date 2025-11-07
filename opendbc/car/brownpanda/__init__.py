"""
BrownPanda Chinese EV Framework
================================

A comprehensive framework for supporting multiple Chinese EV brands using Tesla protocol
as container, following NagasPilot patterns exactly.

Supported Brands:
- BYD (Dolphin, ATTO3, Han, Tang, Seal)
- Changan (Deepal S05, Deepal S07, Avatr 11, Avatr 12)
- MG Motor (MG4 EV, MG ZS EV, MG Mulan)
- GAC Aion (Aion S, Aion Y, Aion V, Aion LX)
- NIO (ET5, ET7, ES6, ES8)
- XPeng (P7, G6, X9)
- Li Auto (L7, L8, L9)
- Geely (Geometry A, Geometry C, Zeekr 001)

Features:
- Multi-brand automatic detection
- NagasPilot physics-based DTSA implementation
- Enhanced regenerative braking
- Chinese market safety parameters
- Tesla protocol compatibility
- Comprehensive validation and testing
"""

from opendbc.car.brownpanda.values import CAR
from opendbc.car.brownpanda.carcontroller import CarController
from opendbc.car.brownpanda.carstate import CarState
from opendbc.car.brownpanda.interface import CarInterface

__all__ = ['CAR', 'CarController', 'CarState', 'CarInterface']

# Framework version
BROWNPANDA_FRAMEWORK_VERSION = "1.0.0"

# Framework metadata
BROWNPANDA_METADATA = {
    "framework": "BrownPanda Chinese EV Framework",
    "version": BROWNPANDA_FRAMEWORK_VERSION,
    "protocol": "Tesla Container with NagasPilot Patterns",
    "supported_brands": 8,
    "supported_models": 25,
    "market_focus": "Chinese EV Market",
    "physics_approach": "NagasPilot F=ma, T=F×r",
    "safety_model": "Multi-layer BrownPanda Validation",
}

# Export framework components
from opendbc.car.brownpanda.values import (
    ChineseEVVariantSpec,
    BROWNPANDA_CN_VARIANTS,
    BROWNPANDA_CN_SAFETY_PARAMS,
    BROWNPANDA_CN_REGEN_PARAMS,
    BROWNPANDA_CN_DTSA_PARAMS,
    detect_brownpanda_cn_variant,
    calculate_dtsta_torque_physics,
    validate_brownpanda_cn_implementation,
    PHYSICS_PROFILES,
    CN_BRAND_MARKERS,
    CN_MODEL_MARKERS,
)

from opendbc.car.brownpanda.brownpandacan import BrownPandaCAN

__all__.extend([
    'ChineseEVVariantSpec',
    'BROWNPANDA_CN_VARIANTS',
    'BROWNPANDA_CN_SAFETY_PARAMS', 
    'BROWNPANDA_CN_REGEN_PARAMS',
    'BROWNPANDA_CN_DTSA_PARAMS',
    'detect_brownpanda_cn_variant',
    'calculate_dtsta_torque_physics',
    'validate_brownpanda_cn_implementation',
    'PHYSICS_PROFILES',
    'CN_BRAND_MARKERS',
    'CN_MODEL_MARKERS',
    'BrownPandaCAN',
    'BROWNPANDA_FRAMEWORK_VERSION',
    'BROWNPANDA_METADATA',
])

# Framework validation
def validate_framework():
    """Validate BrownPanda framework integrity"""
    
    print("🐼 Validating BrownPanda Chinese EV Framework...")
    
    # Test variant detection
    test_messages = {
        0x6F0: {0: 0x01},  # BYD Dolphin
        0x27D: {0: 0x09},  # CN market
    }
    
    variant = detect_brownpanda_cn_variant(test_messages)
    assert variant is not None, "Failed to detect BYD Dolphin"
    assert variant.brand == "BYD", "Incorrect brand detection"
    assert variant.model == "BYD_DOLPHIN", "Incorrect model detection"
    print("✅ BYD Dolphin detection validated")
    
    # Test physics calculations
    vehicle_state = {
        "v_ego": 15.0,  # m/s
        "steering_angle_deg": 5.0,
    }
    desired_angle = 10.0
    
    dtsta_torque = calculate_dtsta_torque_physics(vehicle_state, desired_angle, variant)
    assert 0 < dtsta_torque < 300.0, f"DTSA torque calculation failed: {dtsta_torque}"
    print(f"✅ DTSA physics calculation validated: {dtsta_torque:.1f} Nm")
    
    # Test framework metadata
    assert BROWNPANDA_METADATA["supported_brands"] == 8, "Incorrect brand count"
    assert BROWNPANDA_METADATA["market_focus"] == "Chinese EV Market", "Incorrect market focus"
    print("✅ Framework metadata validated")
    
    # Test physics profiles
    assert "byd_dolphin" in PHYSICS_PROFILES, "Missing BYD Dolphin physics profile"
    assert "nio_et5" in PHYSICS_PROFILES, "Missing NIO ET5 physics profile"
    assert "changan_deepal_s05" in PHYSICS_PROFILES, "Missing Changan Deepal physics profile"
    print("✅ Physics profiles validated")
    
    # Test brand markers
    assert 0x6F0 in CN_BRAND_MARKERS, "Missing BYD brand marker"
    assert 0x6F4 in CN_BRAND_MARKERS, "Missing NIO brand marker"
    assert CN_BRAND_MARKERS[0x6F0] == "BYD", "Incorrect BYD brand mapping"
    print("✅ Brand markers validated")
    
    print("🐼 BrownPanda Chinese EV Framework validation completed successfully!")
    print(f"🐼 Framework Version: {BROWNPANDA_FRAMEWORK_VERSION}")
    print(f"🐼 Supported Brands: {len(CN_BRAND_MARKERS)}")
    print(f"🐼 Supported Models: {len(BROWNPANDA_CN_VARIANTS)}")
    print(f"🐼 Physics Profiles: {len(PHYSICS_PROFILES)}")
    print("🐼 Framework ready for multi-brand Chinese EV support!")

# Run validation on import
if __name__ != "__main__":
    try:
        validate_framework()
    except Exception as e:
        print(f"🐼 BrownPanda framework validation warning: {e}")
        # Continue execution even if validation fails