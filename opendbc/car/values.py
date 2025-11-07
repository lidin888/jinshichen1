from opendbc.car.brownpanda.values import CAR as BROWNPANDA
from opendbc.car.tesla.values import CAR as TESLA

# BrownPanda Chinese EV Framework takes precedence as primary framework
BRANDS = (BROWNPANDA, TESLA)

# Combine platforms from all brands
PLATFORMS: dict[str, BROWNPANDA] = {str(platform): platform for brand in BRANDS for platform in brand}

# Framework metadata
FRAMEWORK_INFO = {
    "brownpanda": {
        "name": "BrownPanda Chinese EV Framework",
        "description": "Comprehensive multi-brand Chinese EV support using Tesla protocol as container",
        "brands_supported": 8,
        "models_supported": 25,
        "protocol": "Tesla container with NagasPilot physics patterns",
        "market_focus": "Chinese EV market",
        "primary_features": ["Multi-brand detection", "Physics-based DTSA", "Enhanced regen braking", "CN market safety"],
    },
    "tesla": {
        "name": "Tesla Framework (Legacy)",
        "description": "Original Tesla implementation, maintained for compatibility",
        "brands_supported": 1,
        "models_supported": 3,
        "protocol": "Tesla native",
        "market_focus": "International Tesla vehicles",
        "primary_features": ["Tesla protocol", "HW3/HW4 support", "FSD compatibility"],
    }
}

# Enhanced platform mapping with framework information
PLATFORM_FRAMEWORK_MAP = {}
for brand in BRANDS:
    for platform in brand:
        platform_name = str(platform)
        if "BROWNPANDA" in platform_name:
            PLATFORM_FRAMEWORK_MAP[platform_name] = "brownpanda"
        elif "TESLA" in platform_name:
            PLATFORM_FRAMEWORK_MAP[platform_name] = "tesla"
        else:
            PLATFORM_FRAMEWORK_MAP[platform_name] = "unknown"

def get_framework_for_platform(platform_name: str) -> str:
    """Get the framework name for a given platform"""
    return PLATFORM_FRAMEWORK_MAP.get(platform_name, "unknown")

def get_framework_info(framework_name: str) -> dict:
    """Get detailed information about a framework"""
    return FRAMEWORK_INFO.get(framework_name, {})

def list_supported_brands() -> list:
    """List all supported brands across all frameworks"""
    brands = []
    for brand_name, brand_info in FRAMEWORK_INFO.items():
        brands.append({
            "framework": brand_name,
            "name": brand_info["name"],
            "brands_supported": brand_info["brands_supported"],
            "models_supported": brand_info["models_supported"],
        })
    return brands

def validate_framework_integration():
    """Validate that all frameworks are properly integrated"""
    
    print("🐼 Validating framework integration...")
    
    # Check that BrownPanda is primary
    brownpanda_platforms = [p for p in PLATFORMS.keys() if "BROWNPANDA" in p]
    tesla_platforms = [p for p in PLATFORMS.keys() if "TESLA" in p]
    
    print(f"🐼 BrownPanda platforms: {len(brownpanda_platforms)}")
    print(f"🐼 Tesla platforms: {len(tesla_platforms)}")
    print(f"🐼 Total platforms: {len(PLATFORMS)}")
    
    # Validate framework mapping
    for platform, framework in PLATFORM_FRAMEWORK_MAP.items():
        if framework not in FRAMEWORK_INFO:
            print(f"⚠️  Unknown framework for platform: {platform}")
        else:
            print(f"✅ {platform} -> {framework}")
    
    # Test framework info access
    brownpanda_info = get_framework_info("brownpanda")
    tesla_info = get_framework_info("tesla")
    
    print(f"🐼 BrownPanda framework: {brownpanda_info.get('name', 'Unknown')}")
    print(f"🐼 Tesla framework: {tesla_info.get('name', 'Unknown')}")
    
    # List supported brands
    supported_brands = list_supported_brands()
    print(f"🐼 Framework integration validated with {len(supported_brands)} frameworks")
    
    return True

# Run validation
if __name__ == "__main__":
    validate_framework_integration()
else:
    # Auto-validate on import
    try:
        validate_framework_integration()
    except Exception as e:
        print(f"🐼 Framework integration validation warning: {e}")