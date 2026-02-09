# EnhancedOpenPilot Monitoring Parameter Keys

## **FrogPilot-Style Parameter Convention**

Following FrogPilot's proven parameter naming patterns with `EP` prefix for EnhancedOpenPilot-specific features.

## **Core Monitoring Parameters**

```python
# Main monitoring control
EPMonitoringEnabled        # bool - Enable/disable entire monitoring system
EPMonitoringMode          # str - "normal", "conservative", "aggressive"
EPMonitoringThermalMode   # str - "auto", "reduced", "minimal"

# Attention thresholds by mode
EPAttentionThresholdNormal      # float - 0.4 for normal mode
EPAttentionThresholdConservative # float - 0.5 for conservative mode  
EPAttentionThresholdAggressive   # float - 0.3 for aggressive mode

# Timing configuration (FrogPilot intervals)
EPAttentionInterval       # int - 45 seconds (early warning)
EPWarningInterval         # int - 90 seconds (1.5 minutes)
EPCriticalInterval        # int - 120 seconds (2 minutes)
EPEscalationCount         # int - 3 warnings before escalation
```

## **Driver Monitoring Specific**

```python
# Driver monitoring features
EPDriverMonitoringEnabled     # bool - Enable driver monitoring
EPDMModelSize                # str - "ultralight", "light", "full"
EPDMWarningInterval          # int - 90 seconds default
EPDMCriticalTimeout          # int - 120 seconds default
EPDMThermalProtection        # bool - Enable thermal protection
EPDMSteeringFallback         # bool - Enable steering fallback
```

## **Alert System Parameters**

```python
# Alert configuration (FrogPilot style)
EPAlertSoundEnabled         # bool - Enable sound alerts
EPAlertUIEnabled           # bool - Enable UI notifications
EPAlertHapticEnabled       # bool - Enable haptic feedback

# Alert timing intervals
EPAlertAttentionInterval   # int - 45 seconds
EPAlertWarningInterval     # int - 90 seconds
EPAlertCriticalInterval    # int - 120 seconds
```

## **Thermal Management Parameters**

```python
# Thermal protection thresholds
EPMonitoringNPUTempThreshold    # float - 80.0°C
EPMonitoringGPUTempThreshold    # float - 85.0°C
EPMonitoringCPUTempThreshold    # float - 80.0°C

# Thermal adjustment modes
EPMonitoringThermalReduction    # float - Intensity reduction (0.0-1.0)
EPMonitoringThermalMode        # str - "full", "moderate", "reduced", "critical"
```

## **Comparison with Original Parameters**

### **Before (Scattered/Inconsistent)**
```python
# Mixed naming, scattered across files
DriverMonitoringEnabled     # No EP prefix
STEREO_YOLO_MODEL          # Hardware-specific, not EP
warning_interval           # Too generic
thermal_throttle           # Not descriptive
```

### **After (FrogPilot Convention)**
```python
# Consistent EP_* prefix, organized by function
EPDriverMonitoringEnabled     # Clear EP attribution
EPDMModelSize               # Specific to driver monitoring
EPWarningInterval           # Clear scope and purpose
EPMonitoringThermalMode     # Descriptive thermal management
```

## **Parameter Usage Examples**

### **In Code (FrogPilot Pattern)**
```python
from openpilot.common.params import Params

params = Params()

# Get monitoring parameters
enabled = params.get_bool("EPDriverMonitoringEnabled")
model_size = params.get("EPDMModelSize", "ultralight")
warning_interval = int(params.get("EPDMWarningInterval", "90"))
thermal_protection = params.get_bool("EPDMThermalProtection")

# Get alert parameters
attention_interval = int(params.get("EPAlertAttentionInterval", "45"))
sound_enabled = params.get_bool("EPAlertSoundEnabled")
```

### **Environment Variables (Development)**
```bash
# Development/testing environment variables
export EPDriverMonitoringEnabled=1
export EPDMModelSize=ultralight
export EPDMWarningInterval=90
export EPDMThermalProtection=1
export EPAlertSoundEnabled=1
```

## **Parameter Validation**

### **Range Validation (FrogPilot Pattern)**
```python
def validate_monitoring_params(params: Params) -> bool:
    """Validate monitoring parameters with proper ranges"""
    
    # Attention thresholds
    threshold = float(params.get("EPAttentionThresholdNormal", "0.4"))
    if not 0.1 <= threshold <= 0.9:
        return False
    
    # Timing intervals
    warning = int(params.get("EPWarningInterval", "90"))
    if not 60 <= warning <= 180:  # 1-3 minutes
        return False
    
    # Thermal thresholds
    thermal = float(params.get("EPMonitoringNPUTempThreshold", "80.0"))
    if not 70.0 <= thermal <= 95.0:  # Reasonable range
        return False
    
    return True
```

## **Migration from Old Parameters**

### **Automatic Migration (Backward Compatible)**
```python
def migrate_old_params(params: Params):
    """Migrate old parameter names to new EP convention"""
    
    # Old → New mapping
    migration_map = {
        "DriverMonitoringEnabled": "EPDriverMonitoringEnabled",
        "warning_interval": "EPDMWarningInterval",
        "thermal_throttle": "EPDMThermalProtection",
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
        "EPDriverMonitoringEnabled",
        "EPDMModelSize", 
        "EPMonitoringMode",
    ],
    "Alert System": [
        "EPAlertSoundEnabled",
        "EPAlertUIEnabled",
        "EPAlertAttentionInterval",
    ],
    "Thermal Management": [
        "EPMonitoringThermalMode",
        "EPMonitoringNPUTempThreshold",
    ]
}
```

## **Benefits of FrogPilot Convention**

### **✅ Consistency**
- Same naming pattern across all EP features
- Clear attribution to EnhancedOpenPilot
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
- Easy to add new EP features
- Consistent validation patterns
- Scalable architecture

This parameter convention ensures EnhancedOpenPilot monitoring follows the same proven patterns as FrogPilot while maintaining clear separation and attribution for EnhancedOpenPilot-specific features.