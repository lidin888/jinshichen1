# BrownPanda Tesla Framework - Integration Guide

## Overview

This guide provides step-by-step instructions for integrating the BrownPanda Tesla framework into EnhancedOpenPilot to support Chinese Electric Vehicle (EV) models using Tesla-style protocol patterns.

## Prerequisites

- EnhancedOpenPilot development environment set up
- Basic understanding of openpilot car interfaces
- Familiarity with CAN message protocols
- Access to Chinese EV for testing (recommended)

## Integration Steps

### Step 1: Update Tesla Values Module

First, update the Tesla values module to include BrownPanda enhancements:

**File**: `/home/vcar/EnhancedOpenPilot/opendbc/car/tesla/values.py`

The BrownPanda enhancements should already be integrated. Verify these key components:

```python
# Verify Chinese EV variant definitions are present
TESLA_CN_VARIANTS = {
    TESLA_CN_MODEL_3: TeslaCNVariantSpec(...),
    TESLA_CN_MODEL_3_HW4: TeslaCNVariantSpec(...),
    TESLA_CN_MODEL_Y: TeslaCNVariantSpec(...),
    TESLA_CN_MODEL_Y_HW4: TeslaCNVariantSpec(...),
}

# Verify safety parameters
TESLA_CN_SAFETY_PARAMS = {
    "max_steer_angle": 110.0,
    "max_steer_rate": 450.0,
    "max_accel": 1.8,
    "max_speed_kph": 120.0,
}

# Verify detection function
def detect_tesla_cn_variant(can_messages):
    # Implementation should be present
    pass
```

### Step 2: Verify Car State Implementation

Check that the car state module includes BrownPanda enhancements:

**File**: `/home/vcar/EnhancedOpenPilot/opendbc/car/tesla/carstate.py`

Verify these key methods are implemented:

```python
# Verify variant detection method
def update_variant_detection(self, cp_party, cp_ap_party):
    # BrownPanda-style variant detection
    pass

# Verify DTSA state management
def update_dtsa_state(self, cp_party):
    # DTSA state tracking
    pass

# Verify regen state management
def update_regen_state(self, cp_party):
    # Regenerative braking state
    pass

# Verify enhanced validation
def validate_message(self, msg_name, msg_data, cp_party):
    # BrownPanda-style validation
    pass
```

### Step 3: Verify Car Controller Implementation

Ensure the car controller includes enhanced BrownPanda features:

**File**: `/home/vcar/EnhancedOpenPilot/opendbc/car/tesla/carcontroller.py`

Check for these key components:

```python
# Verify DTSA calculation method
def calculate_dtsa_torque(self, CS, actuators):
    # Physics-based DTSA calculation
    pass

# Verify regen control method
def calculate_regen_control(self, CS, actuators):
    # Enhanced regen control
    pass

# Verify safety validation
def validate_control_safety(self, CS, actuators):
    # Multi-layer safety validation
    pass

# Verify enhanced control creation
def create_enhanced_steering_control(self, CS, actuators, lat_active):
    # Enhanced steering with DTSA
    pass
```

### Step 4: Verify TeslaCAN Enhancements

Check that TeslaCAN includes BrownPanda message extensions:

**File**: `/home/vcar/EnhancedOpenPilot/opendbc/car/tesla/teslacan.py`

Verify these enhanced methods:

```python
# Verify enhanced steering control
def create_enhanced_steering_control(self, angle, control_type, enabled, counter, dtsa_enable=False):
    # Enhanced steering with BrownPanda extensions
    pass

# Verify enhanced longitudinal control
def create_enhanced_longitudinal_command(self, accel, speed_kph, counter, regen_enable=False, regen_strength=0, market_code=0):
    # Enhanced longitudinal with regen
    pass

# Verify enhanced EAC monitor
def create_enhanced_eac_monitor(self, eac_enable, counter, market_code=0):
    # Enhanced EAC with market code
    pass
```

### Step 5: Verify Interface Integration

Ensure the car interface properly integrates BrownPanda features:

**File**: `/home/vcar/EnhancedOpenPilot/opendbc/car/tesla/interface.py`

Check for these key integrations:

```python
# Verify Chinese EV detection in _get_params
@staticmethod
def _get_params(ret, candidate, fingerprint, car_fw, alpha_long, is_release, docs):
    # BrownPanda-style Chinese variant detection
    cn_variant = detect_tesla_cn_variant(fingerprint)
    if cn_variant:
        # Apply CN market parameters
        pass

# Verify variant detection method
def _detect_variant_from_can(self, can_messages):
    # Enhanced variant detection
    pass

# Verify safety validation
def _validate_control_safety(self):
    # BrownPanda-style safety validation
    pass
```

## Configuration

### 1. Enable Chinese EV Features

The framework automatically detects Chinese EVs, but you can explicitly enable features:

```python
# In your car configuration
if hasattr(CP, 'variant_spec') and CP.variant_spec:
    # Chinese EV detected - features automatically enabled
    features_enabled = True
    cn_safety_params = TESLA_CN_SAFETY_PARAMS
else:
    # International Tesla - standard parameters
    features_enabled = False
```

### 2. Configure Safety Parameters

Market-specific safety parameters are automatically applied:

```python
# Chinese market safety limits (automatically applied)
max_steer_angle = 110.0      # vs 120° international
max_steer_rate = 450.0       # vs 500°/s international
max_accel = 1.8              # vs 2.0 m/s² international
max_speed_kph = 120.0        # Chinese highway limit
```

### 3. DTSA Configuration

DTSA parameters are automatically configured based on detected variant:

```python
# BYD Dolphin specific
if variant_spec.model_marker == 1:
    max_torque = 280.0  # Nm
    response_factor = 0.95

# BYD ATTO3 specific
elif variant_spec.model_marker == 2:
    max_torque = 320.0  # Nm
    response_factor = 1.1
```

## Testing

### 1. Unit Testing

Test individual components:

```python
# Test variant detection
test_messages = {
    0x6F0: {0: 0x01},  # BYD Dolphin marker
    0x27D: {0: 0x09},  # CN market code
}

variant = detect_tesla_cn_variant(test_messages)
assert variant.model_marker == 1
assert "enhanced_regen" in variant.special_features
```

### 2. Integration Testing

Test framework integration:

```python
# Test enhanced interface
interface = CarInterface(CP, CarController, CarState)
assert interface.test_chinese_ev_implementation()
```

### 3. Safety Testing

Validate safety mechanisms:

```python
# Test safety validation
controller = CarController(dbc_name, CP)
assert controller.validate_cn_safety_limits(CS, actuators)
```

## Deployment

### 1. Development Deployment

For development and testing:

```bash
# Enable enhanced logging
export ENABLE_BROWNPANDA_LOGGING=1
export ENABLE_CN_VARIANT_DETECTION=1

# Run with enhanced safety monitoring
./launch_openpilot.sh --enable-cn-safety
```

### 2. Production Deployment

For production use:

```bash
# Standard deployment (detection happens automatically)
./launch_openpilot.sh

# Verify Chinese EV detection in logs
grep -i "chinese\|cn\|variant" /data/openpilot.log
```

## Monitoring

### 1. Real-Time Monitoring

Monitor framework operation:

```python
# Get vehicle information
info = interface.get_vehicle_info()
print(f"Market detected: {info['market_detected']}")
print(f"Variant spec: {info['variant_spec']}")
print(f"Safety violations: {info['validation_errors']}")
```

### 2. Enhanced Diagnostics

Use enhanced diagnostics for debugging:

```python
# Get comprehensive diagnostics
diagnostics = interface.get_enhanced_diagnostics()
print(f"Safety status: {diagnostics['safety_status']}")
print(f"DTSA state: {diagnostics['dtsta_state']}")
print(f"Regen state: {diagnostics['regen_state']}")
```

## Troubleshooting

### Common Issues

#### Issue 1: Chinese EV Not Detected
**Symptoms**: CN features not enabled, variant_spec is None
**Solutions**:
1. Check brand marker messages are present in CAN data
2. Verify market code detection in EAC monitor
3. Ensure detection timeout hasn't expired
4. Check CAN message filtering configuration

#### Issue 2: DTSA Not Working
**Symptoms**: No DTSA torque applied, dtsa_enabled is False
**Solutions**:
1. Verify vehicle speed is above minimum threshold (5 m/s)
2. Check steering angle is within valid range (<90°)
3. Ensure no steering faults are present
4. Verify DTSA availability conditions are met

#### Issue 3: Safety Violations
**Symptoms**: High validation_errors count, safety_violations > 0
**Solutions**:
1. Check if Chinese market limits are exceeded
2. Verify message counter validation is working
3. Ensure timing constraints are met
4. Check for communication errors

### Debug Mode

Enable debug mode for detailed logging:

```python
# Enable debug logging
import logging
logging.basicConfig(level=logging.DEBUG)

# Enable framework debug mode
interface.configure_enhanced_logging()
```

## Performance Optimization

### 1. Detection Optimization

Optimize detection performance:

```python
# Configure detection parameters
interface.max_detection_attempts = 50  # Reduce from 100
interface.detection_timeout = 0.5  # Reduce from 1.0 seconds
```

### 2. Message Processing

Optimize message processing:

```python
# Configure message validation
controller.validation_errors_threshold = 5  # Reduce sensitivity
controller.control_timeout_threshold = 100  # Reduce from 200ms
```

### 3. Memory Usage

Optimize memory usage:

```python
# Limit detection history size
detection_history_limit = 100  # Messages to keep
message_buffer_size = 50  # CAN message buffer
```

## Security Considerations

### 1. Message Integrity

Ensure message integrity:
- Tesla sum-of-bytes checksums are validated
- Message counters are verified
- Range checking prevents invalid values

### 2. Access Control

Control access to safety functions:
- Safety parameters are read-only after initialization
- Critical functions require proper validation
- Emergency stops have highest priority

### 3. Error Handling

Implement robust error handling:
- Graceful degradation on detection failure
- Safe fallback to international Tesla mode
- Comprehensive error logging and reporting

## Maintenance

### 1. Regular Updates

Keep framework updated:
- Monitor for new Chinese EV models
- Update safety parameters as needed
- Enhance detection algorithms
- Improve validation methods

### 2. Performance Monitoring

Monitor framework performance:
- Track detection accuracy metrics
- Monitor safety validation success rates
- Log performance timing data
- Analyze error patterns

### 3. Documentation Updates

Maintain documentation:
- Update for new features
- Revise troubleshooting guides
- Enhance testing procedures
- Improve integration examples

## Support

For technical support:

1. **Check Documentation**: Review relevant documentation sections
2. **Run Diagnostics**: Use built-in diagnostic functions
3. **Check Logs**: Review system logs for error messages
4. **Test Components**: Use testing framework for validation
5. **Contact Team**: Reach out to development team for complex issues

## Next Steps

After successful integration:

1. **Validate with Real Vehicle**: Test with actual Chinese EV
2. **Performance Benchmarking**: Measure key performance metrics
3. **Safety Validation**: Complete comprehensive safety testing
4. **Production Deployment**: Deploy to production environment
5. **Continuous Monitoring**: Monitor performance and gather feedback