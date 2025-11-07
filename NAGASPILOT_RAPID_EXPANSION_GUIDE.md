# NagasPilot BrownPanda Rapid Expansion Implementation Guide

## Quick Start - Add New Chinese EV Brand in 30 Minutes

### Step 1: Add Brand Marker (5 minutes)

Edit `/home/vcar/EnhancedOpenpilot/opendbc/car/tesla/values.py`:

```python
# Add new brand marker constants (line 14-21 area)
TESLA_CN_BRAND_MARKER_MG = 0x6F2      # MG Motor support
TESLA_CN_BRAND_MARKER_GAC = 0x6F3     # GAC Aion support  
TESLA_CN_BRAND_MARKER_NIO = 0x6F5     # NIO support

# Add model markers (line 17-21 area)
TESLA_CN_MODEL_MG4 = 5                # MG4 EV
TESLA_CN_MODEL_GAC_AION_S = 6         # GAC Aion S
TESLA_CN_MODEL_NIO_ET5 = 7            # NIO ET5
```

### Step 2: Add Variant Specifications (10 minutes)

Add to `TESLA_CN_VARIANTS` dictionary (line 37+ area):

```python
# MG Motor variants
TESLA_CN_MODEL_MG4: TeslaCNVariantSpec(
    model_marker=TESLA_CN_MODEL_MG4,
    market="CN",
    safety_model="tesla_cn_mg",
    dt_enabled=True,
    regen_enabled=True,
    special_features=["mg_pilot", "enhanced_regen", "sport_mode", "cn_market_limits"]
),

# GAC Aion variants  
TESLA_CN_MODEL_GAC_AION_S: TeslaCNVariantSpec(
    model_marker=TESLA_CN_MODEL_GAC_AION_S,
    market="CN",
    safety_model="tesla_cn_gac",
    dt_enabled=True,
    regen_enabled=True,
    special_features=["gac_adigo", "battery_thermal", "enhanced_regen", "cn_market_limits"]
),

# NIO variants
TESLA_CN_MODEL_NIO_ET5: TeslaCNVariantSpec(
    model_marker=TESLA_CN_MODEL_NIO_ET5,
    market="CN", 
    safety_model="tesla_cn_nio",
    dt_enabled=True,
    regen_enabled=True,
    special_features=["nio_pilot", "battery_swap", "enhanced_regen", "cn_market_limits"]
),
```

### Step 3: Update Detection Function (10 minutes)

Modify `detect_tesla_cn_variant()` function (line 144+ area):

```python
def detect_tesla_cn_variant(can_messages: Dict[int, Dict[int, int]]) -> Optional[TeslaCNVariantSpec]:
    """Enhanced detection for multiple Chinese EV brands following BrownPanda pattern"""
    
    # Extended brand marker detection
    BRAND_MARKERS = {
        TESLA_CN_BRAND_MARKER: "TESLA_CN",     # 0x6F4
        0x6F0: "BYD",                          # BYD Dolphin, ATTO3
        0x6F1: "CHANGAN",                      # Deepal S05, Changan
        0x6F2: "MG",                           # MG4, MG ZS EV  
        0x6F3: "GAC",                          # GAC Aion S, Aion Y
        0x6F5: "NIO",                          # NIO ET5, ET7, ES6
    }
    
    # Check for Chinese brand markers
    for brand_marker, brand_name in BRAND_MARKERS.items():
        if brand_marker in can_messages:
            data = can_messages[brand_marker]
            model_marker = data.get(0, 0) & 0x0F  # Lower 4 bits for model
            
            if model_marker in TESLA_CN_VARIANTS:
                return TESLA_CN_VARIANTS[model_marker]
    
    # Enhanced fallback detection
    # ... existing fallback code ...
    
    return None
```

### Step 4: Add Platform Configurations (5 minutes)

Add to `CAR` class (line 168+ area):

```python
# Enhanced Chinese EV variants with BrownPanda support
TESLA_MODEL_MG4_CN = TeslaPlatformConfig(
    [
        TeslaCarDocsHW3("MG4 EV (Chinese Variant) 2022-24"),
        TeslaCarDocsHW4("MG4 EV (Chinese Variant HW4) 2024-25"),
    ],
    CarSpecs(mass=1650., wheelbase=2.705, steerRatio=14.8),
)

TESLA_MODEL_GAC_AION_S_CN = TeslaPlatformConfig(
    [
        TeslaCarDocsHW3("GAC Aion S (Chinese Variant) 2020-23"),
        TeslaCarDocsHW4("GAC Aion S (Chinese Variant HW4) 2024-25"),
    ],
    CarSpecs(mass=1625., wheelbase=2.750, steerRatio=15.2),
)

TESLA_MODEL_NIO_ET5_CN = TeslaPlatformConfig(
    [
        TeslaCarDocsHW3("NIO ET5 (Chinese Variant) 2022-24"),
        TeslaCarDocsHW4("NIO ET5 (Chinese Variant HW4) 2024-25"),
    ],
    CarSpecs(mass=2180., wheelbase=2.888, steerRatio=13.5),
)
```

## Enhanced Controller Implementation

### Step 5: Add Brand-Specific DTSA Parameters

Edit `/home/vcar/EnhancedOpenpilot/opendbc/car/tesla/carcontroller.py` (line 134+ area):

```python
# Enhanced DTSA parameters for new brands
if self.variant_spec:
    if self.variant_spec.model_marker == 1:  # Model 3 CN
        max_torque = 180.0
        response_factor = 0.9
    elif self.variant_spec.model_marker == 5:  # MG4
        max_torque = 220.0  # MG4 specific
        response_factor = 1.0
    elif self.variant_spec.model_marker == 6:  # GAC Aion S
        max_torque = 200.0  # GAC specific  
        response_factor = 0.95
    elif self.variant_spec.model_marker == 7:  # NIO ET5
        max_torque = 280.0  # NIO specific
        response_factor = 1.1
```

### Step 6: Add Brand-Specific Regen Parameters

Add to `calculate_regen_control()` (line 167+ area):

```python
# Apply variant-specific regen characteristics
if self.variant_spec.model_marker == 5:  # MG4
    regen_scaling = 1.9  # MG4 specific regen
    max_strength = 3
elif self.variant_spec.model_marker == 6:  # GAC Aion S
    regen_scaling = 2.1  # GAC specific regen
    max_strength = 3
elif self.variant_spec.model_marker == 7:  # NIO ET5
    regen_scaling = 1.7  # NIO specific regen
    max_strength = 3
```

## Advanced Features Implementation

### Battery Thermal Management (GAC Aion)

Add to `carstate.py`:

```python
def update_battery_thermal_state(self, cp_party):
    """Update battery thermal management state for GAC Aion"""
    if not self.variant_spec or self.variant_spec.model_marker != 6:  # GAC only
        return
    
    # Get battery thermal data
    if cp_party.vl.get("BATTERY_THERMAL") is not None:
        thermal_data = cp_party.vl["BATTERY_THERMAL"]
        self.battery_temp = thermal_data.get("battery_temp", 0)
        self.thermal_management_active = thermal_data.get("thermal_active", False)
```

### Battery Swap Detection (NIO)

Add to `carstate.py`:

```python
def update_battery_swap_state(self, cp_party):
    """Update battery swap state for NIO vehicles"""
    if not self.variant_spec or self.variant_spec.model_marker != 7:  # NIO only
        return
    
    # Get battery swap data
    if cp_party.vl.get("BATTERY_SWAP") is not None:
        swap_data = cp_party.vl["BATTERY_SWAP"]
        self.battery_swap_in_progress = swap_data.get("swap_active", False)
        self.battery_swap_completed = swap_data.get("swap_complete", False)
```

### Sport Mode Detection (MG)

Add to `carstate.py`:

```python
def update_sport_mode_state(self, cp_party):
    """Update sport mode state for MG vehicles"""
    if not self.variant_spec or self.variant_spec.model_marker != 5:  # MG only
        return
    
    # Get sport mode data
    if cp_party.vl.get("DRIVING_MODE") is not None:
        mode_data = cp_party.vl["DRIVING_MODE"]
        self.sport_mode_active = mode_data.get("sport_mode", False)
        if self.sport_mode_active:
            # Adjust DTSA and regen parameters for sport mode
            self.dtsa_response_factor = 1.2
            self.regen_scaling = 1.5
```

## Testing Framework

### Unit Test Template

Create `/home/vcar/EnhancedOpenpilot/opendbc/car/tesla/tests/test_chinese_ev_expansion.py`:

```python
import unittest
from opendbc.car.tesla.values import detect_tesla_cn_variant, TESLA_CN_VARIANTS

class TestChineseEVExpansion(unittest.TestCase):
    
    def test_mg4_detection(self):
        """Test MG4 EV detection"""
        test_messages = {
            0x6F2: {0: 0x05},  # MG brand marker with model 5
            0x27D: {0: 0x09},  # CN market code
        }
        
        variant = detect_tesla_cn_variant(test_messages)
        self.assertIsNotNone(variant)
        self.assertEqual(variant.model_marker, 5)
        self.assertIn("mg_pilot", variant.special_features)
    
    def test_gac_aion_detection(self):
        """Test GAC Aion S detection"""
        test_messages = {
            0x6F3: {0: 0x06},  # GAC brand marker with model 6
            0x27D: {0: 0x09},  # CN market code
        }
        
        variant = detect_tesla_cn_variant(test_messages)
        self.assertIsNotNone(variant)
        self.assertEqual(variant.model_marker, 6)
        self.assertIn("gac_adigo", variant.special_features)
    
    def test_nio_et5_detection(self):
        """Test NIO ET5 detection"""
        test_messages = {
            0x6F5: {0: 0x07},  # NIO brand marker with model 7
            0x27D: {0: 0x09},  # CN market code
        }
        
        variant = detect_tesla_cn_variant(test_messages)
        self.assertIsNotNone(variant)
        self.assertEqual(variant.model_marker, 7)
        self.assertIn("nio_pilot", variant.special_features)

if __name__ == "__main__":
    unittest.main()
```

### Integration Test Template

```python
def test_enhanced_controller_integration():
    """Test enhanced controller with new Chinese EV brands"""
    from opendbc.car.tesla.carcontroller import CarController
    from opendbc.car.tesla.values import TESLA_CN_VARIANTS
    
    # Test MG4 controller
    cp = CarParams()
    cp.variant_spec = TESLA_CN_VARIANTS[5]  # MG4
    controller = CarController(dbc_name, cp)
    
    assert controller.cn_features_enabled == True
    assert "mg_pilot" in controller.variant_spec.special_features
    
    # Test DTSA calculation for MG4
    dtsa_torque = controller.calculate_dtsa_torque(test_cs, test_actuators)
    assert dtsa_torque >= 0  # Should return valid torque value
```

## Performance Validation

### Detection Performance Test

```python
def test_detection_performance():
    """Validate detection speed and accuracy"""
    import time
    
    test_cases = [
        ({0x6F2: {0: 0x05}}, 5),  # MG4
        ({0x6F3: {0: 0x06}}, 6),  # GAC Aion S  
        ({0x6F5: {0: 0x07}}, 7),  # NIO ET5
    ]
    
    for test_messages, expected_model in test_cases:
        start_time = time.time()
        variant = detect_tesla_cn_variant(test_messages)
        detection_time = time.time() - start_time
        
        assert variant is not None, f"Failed to detect model {expected_model}"
        assert variant.model_marker == expected_model
        assert detection_time < 0.001, f"Detection too slow: {detection_time}s"
```

## Deployment Checklist

### Pre-Deployment Validation

- [ ] All brand markers added to detection function
- [ ] Variant specifications configured with correct parameters
- [ ] Platform configurations added to CAR class
- [ ] Controller enhancements implemented for DTSA/regen
- [ ] Unit tests pass for all new brands
- [ ] Integration tests validate controller behavior
- [ ] Performance tests meet timing requirements
- [ ] Safety validation passes for all variants

### Production Deployment

1. **Staged Rollout**: Deploy one brand at a time
2. **Monitoring**: Enhanced logging for new variants
3. **Fallback**: Automatic revert to base Tesla mode
4. **Validation**: Real-world testing with actual vehicles

## Troubleshooting Guide

### Common Issues

**Issue: New brand not detected**
- Check brand marker message ID in CAN data
- Verify model marker value in message data
- Ensure detection function includes new brand
- Check market code detection fallback

**Issue: DTSA not working for new brand**
- Verify variant_spec.model_marker matches configuration
- Check DTSA availability conditions (speed, angle, faults)
- Validate DTSA torque calculation parameters
- Ensure CN features are enabled

**Issue: Regen braking not activating**
- Check regen_enable flag in variant special_features
- Verify vehicle speed is above minimum threshold
- Validate acceleration request is negative enough
- Check for brake/gas pedal interference

## Next Steps

1. **Immediate**: Implement MG, GAC, NIO support using this guide
2. **Short-term**: Add XPeng, Li Auto, Leapmotor following same pattern
3. **Medium-term**: Advanced features (battery management, OTA updates)
4. **Long-term**: Certification and production deployment

This guide provides the complete framework for rapid Chinese EV expansion following the proven BrownPanda Tesla patterns. Each new brand can be added in approximately 30 minutes using the templates and validation procedures provided.