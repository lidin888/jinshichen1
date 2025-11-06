# EnhancedOpenpilot Monitoring Parameter Keys

## **FrogPilot-Style Parameter Convention**

Following FrogPilot's proven parameter naming patterns with `EOP` prefix for EnhancedOpenpilot-specific features.

## **Core Monitoring Parameters**

```python
# Main monitoring control
EOPMonitoringEnabled        # bool - Enable/disable entire monitoring system
EOPMonitoringMode          # str - "normal", "conservative", "aggressive"
EOPMonitoringThermalMode   # str - "auto", "reduced", "minimal"

# Attention thresholds by mode
EOPAttentionThresholdNormal      # float - 0.4 for normal mode
EOPAttentionThresholdConservative # float - 0.5 for conservative mode  
EOPAttentionThresholdAggressive   # float - 0.3 for aggressive mode

# Timing configuration (FrogPilot intervals)
EOPAttentionInterval       # int - 45 seconds (early warning)
EOPWarningInterval         # int - 90 seconds (1.5 minutes)
EOPCriticalInterval        # int - 120 seconds (2 minutes)
EOPEscalationCount         # int - 3 warnings before escalation
```

## **Driver Monitoring Specific**

```python
# Driver monitoring features
EOPDriverMonitoringEnabled     # bool - Enable driver monitoring
EOPDMModelSize                # str - "ultralight", "light", "full"
EOPDMWarningInterval          # int - 90 seconds default
EOPDMCriticalTimeout          # int - 120 seconds default
EOPDMThermalProtection        # bool - Enable thermal protection
EOPDMSteeringFallback         # bool - Enable steering fallback
```

## **Alert System Parameters**

```python
# Alert configuration (FrogPilot style)
EOPAlertSoundEnabled         # bool - Enable sound alerts
EOPAlertUIEnabled           # bool - Enable UI notifications
EOPAlertHapticEnabled       # bool - Enable haptic feedback

# Alert timing intervals
EOPAlertAttentionInterval   # int - 45 seconds
EOPAlertWarningInterval     # int - 90 seconds
EOPAlertCriticalInterval    # int - 120 seconds
```

## **Thermal Management Parameters**

```python
# Thermal protection thresholds
EOPMonitoringNPUTempThreshold    # float - 80.0°C
EOPMonitoringGPUTempThreshold    # float - 85.0°C
EOPMonitoringCPUTempThreshold    # float - 80.0°C

# Thermal adjustment modes
EOPMonitoringThermalReduction    # float - Intensity reduction (0.0-1.0)
EOPMonitoringThermalMode        # str - "full", "moderate", "reduced", "critical"
```

## **Comparison with Original Parameters**

### **Before (Scattered/Inconsistent)**
```python
# Mixed naming, scattered across files
DriverMonitoringEnabled     # No EOP prefix
STEREO_YOLO_MODEL          # Hardware-specific, not EOP
warning_interval           # Too generic
thermal_throttle           # Not descriptive
```

### **After (FrogPilot Convention)**
```python
# Consistent EOP_* prefix, organized by function
EOPDriverMonitoringEnabled     # Clear EOP attribution
EOPDMModelSize               # Specific to driver monitoring
EOPWarningInterval           # Clear scope and purpose
EOPMonitoringThermalMode     # Descriptive thermal management
```

## **Parameter Usage Examples**

### **In Code (FrogPilot Pattern)**
```python
from openpilot.common.params import Params

params = Params()

# Get monitoring parameters
enabled = params.get_bool("EOPDriverMonitoringEnabled")
model_size = params.get("EOPDMModelSize", "ultralight")
warning_interval = int(params.get("EOPDMWarningInterval", "90"))
thermal_protection = params.get_bool("EOPDMThermalProtection")

# Get alert parameters
attention_interval = int(params.get("EOPAlertAttentionInterval", "45"))
sound_enabled = params.get_bool("EOPAlertSoundEnabled")
```

### **Environment Variables (Development)**
```bash
# Development/testing environment variables
export EOPDriverMonitoringEnabled=1
export EOPDMModelSize=ultralight
export EOPDMWarningInterval=90
export EOPDMThermalProtection=1
export EOPAlertSoundEnabled=1
```

## **Parameter Validation**

### **Range Validation (FrogPilot Pattern)**
```python
def validate_monitoring_params(params: Params) -> bool:
    """Validate monitoring parameters with proper ranges"""
    
    # Attention thresholds
    threshold = float(params.get("EOPAttentionThresholdNormal", "0.4"))
    if not 0.1 <= threshold <= 0.9:
        return False
    
    # Timing intervals
    warning = int(params.get("EOPWarningInterval", "90"))
    if not 60 <= warning <= 180:  # 1-3 minutes
        return False
    
    # Thermal thresholds
    thermal = float(params.get("EOPMonitoringNPUTempThreshold", "80.0"))
    if not 70.0 <= thermal <= 95.0:  # Reasonable range
        return False
    
    return True
```

## **Migration from Old Parameters**

### **Automatic Migration (Backward Compatible)**
```python
def migrate_old_params(params: Params):
    """Migrate old parameter names to new EOP convention"""
    
    # Old → New mapping
    migration_map = {
        "DriverMonitoringEnabled": "EOPDriverMonitoringEnabled",
        "warning_interval": "EOPDMWarningInterval",
        "thermal_throttle": "EOPDMThermalProtection",
    }
    
    for old_key, new_key in migration_map.items():
        old_value = params.get(old_key)
        if old_value is not None:
            params.put(new_key, old_value)
            cloudlog.info(f"Migrated parameter: {old_key} → {new_key}")
```

## **Configuration UI Integration**

### **FrogPilot-Style Settings Panel**
```python
# Settings categories following FrogPilot conventions
categories = {
    "Driver Monitoring": [
        "EOPDriverMonitoringEnabled",
        "EOPDMModelSize", 
        "EOPMonitoringMode",
    ],
    "Alert System": [
        "EOPAlertSoundEnabled",
        "EOPAlertUIEnabled",
        "EOPAlertAttentionInterval",
    ],
    "Thermal Management": [
        "EOPMonitoringThermalMode",
        "EOPMonitoringNPUTempThreshold",
    ]
}
```

## **Benefits of FrogPilot Convention**

### **✅ Consistency**
- Same naming pattern across all EOP features
- Clear attribution to EnhancedOpenpilot
- Follows proven fork patterns

### **✅ Organization**
- Logical grouping by function
- Clear scope and purpose
- Easy to understand and modify

### **✅ Compatibility**
- Works with existing parameter system
- Maintains backward compatibility
- Supports migration from old parameters

### **✅ Extensibility**
- Easy to add new EOP features
- Consistent validation patterns
- Scalable architecture

This parameter convention ensures EnhancedOpenpilot monitoring follows the same proven patterns as FrogPilot while maintaining clear separation and attribution for EnhancedOpenpilot-specific features.