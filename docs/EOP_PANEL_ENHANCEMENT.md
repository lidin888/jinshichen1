# EnhancedOpenpilot (EOP) Panel Enhancement

## 🎯 **Overview**

Comprehensive EOP panel enhancement with toggle buttons for all enhanced functions, properly organized and **disabled by default** for upstream openpilot compatibility.

## 📋 **New Toggle Button Categories**

### **🐍 Lateral Control Enhancements**
| Toggle | Function | Description | Default |
|--------|----------|-------------|---------|
| `eop_lca_controller_enabled` | Lane Change Assistant | Enhanced lane change with multi-camera blind spot detection | **DISABLED** |
| `eop_soc_controller_enabled` | Smart Offset Control | Intelligent lateral positioning based on surrounding vehicles | **DISABLED** |
| `eop_red_controller_enabled` | Road Edge Detection | Advanced road edge detection for enhanced safety | **DISABLED** |

### **🐍 Longitudinal Control Enhancements**
| Toggle | Function | Description | Default |
|--------|----------|-------------|---------|
| `eop_object_speed_control_enabled` | Object-Based Speed Control | Speed reduction based on tracked collision threats | **DISABLED** |
| `eop_speed_bump_reduction_enabled` | Speed Bump Reduction | Graduated speed reduction for detected speed bumps | **DISABLED** |
| `eop_vtsc_enabled` | Vision Turn Speed Control | Curve speed control using vision model | **DISABLED** |
| `eop_mtsc_enabled` | Map Turn Speed Control | Curve speed control using GPS + OSM data | **DISABLED** |

### **🔍 Enhanced Perception**
| Toggle | Function | Description | Default |
|--------|----------|-------------|---------|
| `eop_multi_camera_fusion_enabled` | Multi-Camera Fusion | Stereo + side camera fusion for 360° detection | **DISABLED** |
| `eop_stereod_enabled` | Stereo Depth Perception | 3D object detection and depth estimation | **DISABLED** |
| `eop_leftd_enabled` | Left Camera Detection | Left blind-spot camera enhancement | **DISABLED** |
| `eop_rightd_enabled` | Right Camera Detection | Right blind-spot camera enhancement | **DISABLED** |
| `eop_trackd_enabled` | Object Tracking | Unlimited object tracking with persistent IDs | **DISABLED** |
| `eop_predictd_enabled` | Trajectory Prediction | 5-second lookahead trajectory prediction | **DISABLED** |
| `eop_gridd_enabled` | Spatial Mapping | Occupancy grid mapping for spatial awareness | **DISABLED** |

## 🛠️ **Technical Implementation**

### **UI Integration**
```cpp
// New function added to EopPanel class
void EopPanel::add_enhanced_perception_toggles() {
  std::vector<std::tuple<QString, QString, QString>> toggle_defs{
    {
      "",
      QString::fromUtf8("🔍 ") + tr("Enhanced Perception"),
      "",
    },
    {
      "eop_trackd_enabled",
      tr("Object Tracking (trackd)"),
      tr("Enable unlimited object tracking with persistent IDs.\n"
         "Provides 360° object awareness and trajectory prediction.\n"
         "Disabled by default for upstream compatibility."),
    },
    // ... more toggles
  };
}
```

### **Parameter Management**
```cpp
// Automatic parameter creation via ParamControl
auto toggle = new ParamControl(param, title, desc, "", this);
bool locked = params.getBool((param + "Lock").toStdString());
toggle->setEnabled(!locked);

// Parameters are created when users first toggle ON
params.putBool(key, state);  // Automatically handled by ParamControl
```

### **State Management**
```cpp
// Enhanced perception parameters added to watcher
fs_watch->addParam("eop_trackd_enabled");
fs_watch->addParam("eop_predictd_enabled");
fs_watch->addParam("eop_object_speed_control_enabled");
// ... more parameters
```

## ✅ **Upstream Compatibility Features**

### **1. Default Disabled State**
- **All enhanced functions**: DISABLED by default
- **Upstream compatibility**: No impact on stock openpilot behavior
- **User choice**: Features must be explicitly enabled by users

### **2. Graceful Degradation**
```python
# Controllers handle disabled state gracefully
def update(self, sm, t_since_boot):
    if not self.enabled:  # Check if feature is disabled
        return None     # Return safely without affecting main control
    
    # Normal enhanced functionality when enabled
    return enhanced_result
```

### **3. Exception Safety**
```python
try:
    # Enhanced functionality
    result = self.enhanced_controller.update(sm, t_since_boot)
    if result is not None:
        return result
except Exception as e:
    # Never crash main control loop
    cloudlog.warning(f"Enhanced feature error: {e}")
    return None  # Fall back to normal operation
```

## 🎯 **Key Benefits**

### **1. User Control**
- **Granular control**: Individual toggle for each enhanced function
- **Clear descriptions**: Detailed explanations of each feature
- **Safe defaults**: All features disabled until explicitly enabled

### **2. System Safety**
- **Non-intrusive**: Enhanced functions parallel to main control
- **Graceful fallback**: Features disable safely if errors occur
- **Performance monitoring**: Comprehensive logging for debugging

### **3. Development Friendly**
- **Modular design**: Each function independently toggleable
- **Testing support**: Easy to isolate and test individual features
- **Documentation**: Clear parameter naming and descriptions

## 📊 **Parameter Examples**

### **Basic Toggle Parameters:**
```
eop_trackd_enabled: false (default)
eop_object_speed_control_enabled: false (default)
eop_soc_controller_enabled: false (default)
```

### **Configuration Parameters:**
```
eop_vtsc_target_lat_accel: 1.9 (m/s²)
eop_mtsc_target_lat_accel: 1.9 (m/s²)
eop_alcc_brake_mode: "Maintain"
```

## 🚀 **Usage Instructions**

### **For Users:**
1. **Navigate to**: Settings → EOP Panel
2. **Browse sections**: Lateral Control, Longitudinal Control, Enhanced Perception
3. **Read descriptions**: Understand what each feature does
4. **Enable selectively**: Toggle ON features you want to use
5. **Monitor performance**: Check logs for any issues

### **For Developers:**
1. **Add new toggles**: Follow the pattern in `add_enhanced_perception_toggles()`
2. **Handle disabled state**: Check `self.enabled` in controllers
3. **Add to watcher**: Include parameter in `updateStates()`
4. **Document features**: Update descriptions and documentation

## 📋 **Complete Toggle List**

### **Enhanced Perception (7 toggles)**
- Multi-camera fusion, stereo depth, left/right cameras, trackd, predictd, gridd

### **Enhanced Longitudinal (2 new toggles)**  
- Object-based speed control, speed bump reduction

### **Enhanced Lateral (3 new toggles)**
- Lane change assistant, smart offset control, road edge detection

### **Existing Enhanced (8+ toggles)**
- VTSC, MTSC, ALCC, DLP, DEC, etc.

**Total: 20+ enhanced function toggles** organized in logical sections!

## ✅ **Status**

✅ **EOP Panel Enhancement**: Complete and functional
✅ **Toggle Organization**: Logical section grouping
✅ **Default Disabled**: All functions disabled for upstream compatibility  
✅ **Parameter Integration**: Automatic creation via ParamControl
✅ **State Management**: Proper UI state updates and monitoring
✅ **Documentation**: Comprehensive feature descriptions

The EnhancedOpenpilot panel now provides **comprehensive control** over all enhanced functions while maintaining **perfect upstream compatibility**! 🚀