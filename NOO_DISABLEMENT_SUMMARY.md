# NOO (Navigation On Openpilot) Disablement Summary

## Overview
Navigation On Openpilot (NOO) functionality has been temporarily disabled for testing purposes while preserving all source code for future re-enablement. The system will continue to work standalone without navigation data.

## Disabled Components

### 1. Process Management
**File:** `system/manager/process_config.py`
- **navd daemon** - Navigation route planning and instruction generation
- **mapd daemon** - Map data management and OSM integration  
- **mapd_manager** - Map data daemon lifecycle management

### 2. Configuration Parameters
**File:** `common/params_keys.h`
- **EOPNOOEnabled** - Main NOO feature toggle parameter

### 3. User Interface
**File:** `selfdrive/ui/qt/offroad/eop_panel.cc`
- **NOO UI toggle** - Settings panel checkbox for enabling/disabling NOO

### 4. Path Planning Integration
**File:** `selfdrive/pathd/pathd.py`
- **Navigation message subscriptions** - navInstruction and navigationData
- **NOO controller instantiation** - EOPNOOController creation and usage
- **Navigation state management** - NOO state updates and processing
- **Navigation-aware speed reduction** - Maneuver-based braking logic
- **NOO lane change assistance** - Navigation-guided lane change hints
- **NOO trajectory fields** - Navigation metadata in enhancedTrajectory messages

## Preserved Functionality

All core EnhancedOpenpilot functionality remains fully operational:

### ✅ Active Features
- **Smart Offset Control (SOC)** - Lateral offset from large vehicles
- **Object-based speed control** - Collision avoidance using multi-camera fusion
- **Convoy mode** - Vehicle following and coordination
- **Turn signal lane change safety** - 360° awareness for lane changes
- **Multi-camera perception** - Stereo, left, right camera processing
- **Occupancy grid fusion** - Gridd environmental awareness
- **Core path planning** - Trajectory generation and enhancement

### ✅ Preserved Source Code
- **Complete navd.py** - All navigation calculation logic intact
- **Complete mapd.py** - OSM data download and management preserved
- **Complete noo.py** - NOO controller state management preserved
- **All navigation integration points** - Clearly commented for easy re-enablement

## Architecture Impact

### Before Disablement
```
navd → navInstruction → pathd → enhancedTrajectory → controlsd
  ↓
mapd → navigationData ↑
```

### After Disablement
```
pathd → enhancedTrajectory → controlsd
  ↑  
  ├── trackedObjects (multi-camera fusion)
  ├── predictedObjects (trajectory prediction)
  ├── modelV2 (stock OpenPilot model)
  └── occupancyGrid (environmental awareness)
```

## Re-enablement Instructions

To restore NOO functionality, uncomment the following components in order:

### 1. Configuration Parameters
```cpp
// In common/params_keys.h, uncomment:
{"EOPNOOEnabled", {PERSISTENT, BOOL, "0"}},
```

### 2. User Interface
```cpp
// In selfdrive/ui/qt/offroad/eop_panel.cc, uncomment:
{
  "EOPNOOEnabled",
  tr("Navigation On Openpilot (NOO)"),
  tr("Enable navigation-guided driving..."),
},
```

### 3. Process Management
```python
# In system/manager/process_config.py, uncomment:
PythonProcess("navd", "selfdrive.navd.navd", only_onroad),
PythonProcess("mapd", "selfdrive.mapd.mapd", only_onroad),
PythonProcess("mapd_manager", "selfdrive.mapd.mapd_manager", only_onroad),
```

### 4. Path Planning Integration
```python
# In selfdrive/pathd/pathd.py:
# 1. Uncomment navigation subscriptions:
'navInstruction',
'navigationData',

# 2. Uncomment NOO controller:
self.noo_controller = EOPNOOController(self.params)

# 3. Uncomment NOO state management:
self.noo_controller.refresh_params()
if self.sm.updated.get('navInstruction', False):
    self.noo_controller.update_from_nav_instruction(self.sm['navInstruction'])

# 4. Uncomment navigation data usage:
if self.sm.updated.get('navigationData', False):
    nav_data = self.sm['navigationData']

# 5. Uncomment NOO lane change logic (entire block)
# 6. Uncomment NOO trajectory fields
```

## Testing Verification

After disablement, verify the following:

### ✅ System Startup
- All processes start successfully
- No navigation-related error messages
- pathd runs standalone without navigation data

### ✅ Core Functionality
- Smart offset works with large vehicles
- Object-based speed control activates for new obstacles
- Turn signal lane changes use 360° awareness
- Convoy mode operates normally

### ✅ Fallback Behavior
- pathd gracefully handles missing navigation messages
- No crashes or error loops when nav data unavailable
- System continues operating with degraded functionality

## Safety Considerations

### ✅ Driver Override
- Brake pedal and cancel button still work immediately
- All safety-critical functions remain operational
- No interference with stock OpenPilot safety systems

### ✅ Graceful Degradation
- System works without navigation (standalone mode)
- No sudden behavior changes during disablement
- Clear documentation for maintenance and debugging

## Files Modified

1. `system/manager/process_config.py` - Process configuration
2. `common/params_keys.h` - Parameter definitions
3. `selfdrive/ui/qt/offroad/eop_panel.cc` - UI controls
4. `selfdrive/pathd/pathd.py` - Core path planning logic
5. `selfdrive/navd/navd.py` - Added disablement notice
6. `selfdrive/pathd/noo.py` - Added disablement notice
7. `selfdrive/mapd/mapd.py` - Added disablement notice

## Future Considerations

- **Map Data**: Consider maintaining mapd for MTSC (Map Turn Speed Control) if speed limit functionality is desired
- **Parameter Migration**: When re-enabling, consider parameter naming consistency
- **UI Updates**: May need UI refresh to match current design patterns
- **Testing**: Comprehensive testing required after re-enablement due to system complexity

---

*This disablement preserves all source code while ensuring the system continues to operate safely without navigation functionality. All changes are clearly documented and easily reversible.*