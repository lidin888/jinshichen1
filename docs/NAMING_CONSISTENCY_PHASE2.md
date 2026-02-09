# EP → EOP Naming Consistency: Phase 2 Fixes

**Created**: 2026-02-09T07:30:00Z
**Status**: In Progress

This document tracks the Phase 2 naming consistency fixes discovered after the initial EP → EOP refactor (commit f3603a2).

## Phase 1 Fixes (Completed)

Committed: b0c10c0 (2026-02-09)

- ✅ Asset files: `enhancedpilot.svg` → `enhancedopenpilot.svg` (2 files)
- ✅ Parameters: `EPLatLCASpeed` → `EOPLatLCASpeed` (2 files)
- ✅ Test params: `EPTJAEnabled`, `EPTJAMaxHoldMinutes` → `EOPTJAEnabled`, `EOPTJAMaxHoldMinutes`
- ✅ Schema: `EPLQRState` → `EOPLQRState` in cereal/log.capnp

## Phase 2 Fixes (Pending)

Total: 69 inconsistencies across 28 files

### Priority 1: Critical Class Name (1 fix)

**File**: `selfdrive/monitoringd/eop_driver_monitor.py`
- Line 152: `class EPDriverMonitor` → `class EopDriverMonitor`
- Impact: Public API class used in monitoringd.py

### Priority 2: Log Messages (20 fixes)

All cloudlog messages should use "EOP " prefix instead of "EP "

#### selfdrive/controls/lib/eop_lqr_adjuster.py (10 instances)
- Line 62: `"EP LQR Adjuster: Initialized"` → `"EOP LQR Adjuster: Initialized"`
- Line 79: `"EP LQR Adjuster: Using Toyota/Lexus gains"` → `"EOP LQR Adjuster: Using Toyota/Lexus gains"`
- Line 81: `"EP LQR Adjuster: Using Honda gains"` → `"EOP LQR Adjuster: Using Honda gains"`
- Line 83: `"EP LQR Adjuster: Using Hyundai/Kia/Genesis gains"` → `"EOP LQR Adjuster: Using Hyundai/Kia/Genesis gains"`
- Line 85: `"EP LQR Adjuster: Using default gains"` → `"EOP LQR Adjuster: Using default gains"`
- Line 95: `"EP LQR Adjuster: Updating gains"` → `"EOP LQR Adjuster: Updating gains"`
- Line 120: `"EP LQR Adjuster: Override gains"` → `"EOP LQR Adjuster: Override gains"`
- Line 125: `"EP LQR Adjuster: Using v_ego scaled gains"` → `"EOP LQR Adjuster: Using v_ego scaled gains"`
- Line 132: `"EP LQR Adjuster: Speed {v_ego:.1f} m/s"` → `"EOP LQR Adjuster: Speed {v_ego:.1f} m/s"`
- Line 140: `"EP LQR Adjuster: Steer override detected"` → `"EOP LQR Adjuster: Steer override detected"`

#### selfdrive/controls/lib/eop_lqr_controller.py (5 instances)
- Line 89: `"EP LQR Controller initialized and enabled"` → `"EOP LQR Controller initialized and enabled"`
- Line 173: `"EP LQR: lat_error={lateral_error:.3f}"` → `"EOP LQR: lat_error={lateral_error:.3f}"`
- Line 188: `"EP LQR: Control failed, returning 0 torque"` → `"EOP LQR: Control failed, returning 0 torque"`
- Line 198: `"EP LQR: angle={desired_steer_angle:.1f}"` → `"EOP LQR: angle={desired_steer_angle:.1f}"`
- Line 212: `"EP LQR reset"` → `"EOP LQR reset"`

#### selfdrive/controls/lib/eop_tsc_controller.py (1 instance)
- Line 47: `"EP TSC Controller initialized: {bins} curvature bins"` → `"EOP TSC Controller initialized: {bins} curvature bins"`

#### selfdrive/controls/lib/eop_tja_controller.py (2 instances)
- Line 159: `"EP TJA reached hold limit"` → `"EOP TJA reached hold limit"`
- Line 164: `"EP TJA hold limit updated to {max_hold_min} min"` → `"EOP TJA hold limit updated to {max_hold_min} min"`

#### selfdrive/controls/lib/eop_tlsc_controller.py (1 instance)
- Line 37: `"EP TLSC Controller initialized"` → `"EOP TLSC Controller initialized"`

#### selfdrive/controls/lib/eop_trip_controller.py (1 instance)
- Line 35: `"EPTripController: Started - adding EP Trip A/B support"` → `"EopTripController: Started - adding EOP Trip A/B support"`

### Priority 3: Scene Properties (6 fixes)

**File**: `selfdrive/ui/ui.cc`
- Line 123: `s->scene.EPUIHideHudSpeedKph` → `s->scene.EOPUIHideHudSpeedKph`
- Line 124: `s->scene.EPUIRainbow` → `s->scene.EOPUIRainbow`
- Line 125: `s->scene.EPUIRadarTracks` → `s->scene.EOPUIRadarTracks`

**File**: `selfdrive/ui/ui.h`
- Struct members: `EPUIHideHudSpeedKph`, `EPUIRainbow`, `EPUIRadarTracks` → `EOPUI*`

**File**: `selfdrive/ui/qt/onroad/annotated_camera.cc`
- References to `s->scene.EPUIHideHudSpeedKph` → `s->scene.EOPUIHideHudSpeedKph`

**File**: `selfdrive/ui/qt/onroad/model.cc`
- References to `s->scene.EPUIRadarTracks`, `s->scene.EPUIRainbow` → `EOPUI*`

### Priority 4: Parameter Keys (47 fixes)

#### UI/Display Settings (6 fixes)

**File**: `selfdrive/ui/qt/offroad/settings.cc`
- 2 instances: `"EPScreenBrightness"` → `"EOPScreenBrightness"`
- 2 instances: `"EPAlertVolumePercent"` → `"EOPAlertVolumePercent"`

**File**: `system/ui/lib/application.py`
- 2 instances: `"EPScreenBrightness"` → `"EOPScreenBrightness"`

#### Device Parameters (9 fixes)

**File**: `selfdrive/ui/qt/offroad/developer_panel.cc`
- 1 instance: `"EPDeviceLastLog"` → `"EOPDeviceLastLog"`

**File**: `selfdrive/ui/qt/offroad/model_selector.cc`
- 3 instances: `"EPDeviceModelSelected"` → `"EOPDeviceModelSelected"`
- 1 instance: `"EPDeviceModelList"` → `"EOPDeviceModelList"`

**File**: `selfdrive/ui/qt/offroad/software_settings.cc`
- 3 instances: `"EPDeviceGoOffRoad"` → `"EOPDeviceGoOffRoad"`
- 1 instance: `"EPDeviceLastLog"` → `"EOPDeviceLastLog"`

**File**: `system/sentry.py`
- 1 instance: `"EPDeviceLastLog"` → `"EOPDeviceLastLog"`

#### Trip Statistics (14 fixes)

**File**: `selfdrive/ui/qt/widgets/drive_stats.cc`
- 6 instances: `"EPTripTotalDistance"` → `"EOPTripTotalDistance"`
- 6 instances: `"EPTripUptimeOnroad"` → `"EOPTripUptimeOnroad"`
- 1 instance: `"EPTripTotalDrives"` → `"EOPTripTotalDrives"`
- 1 instance: `"EPTripLifetimeEngagementRatio"` → `"EOPTripLifetimeEngagementRatio"`

#### Sound/Alert Settings (4 fixes)

**File**: `selfdrive/ui/soundd.py`
- Line 19: `PARAM_AUDIBLE_MODE = "EPDeviceAudibleAlertMode"` → `"EOPDeviceAudibleAlertMode"`
- 1 instance: `"EPDeviceBeep"` → `"EOPDeviceBeep"`
- 1 instance: `"EPAlertVolumePercent"` → `"EOPAlertVolumePercent"`
- 1 instance: `"EPDeviceAudibleAlertMode"` → `"EOPDeviceAudibleAlertMode"`

#### Hardware/System (8 fixes)

**File**: `system/hardware/capabilities.py`
- 1 instance: `"EPSideRadarEnabled"` → `"EOPSideRadarEnabled"`
- 1 instance: `"EPLeftCameraDevicePath"` → `"EOPLeftCameraDevicePath"`
- 1 instance: `"EPRightCameraDevicePath"` → `"EOPRightCameraDevicePath"`
- 1 instance: `"EPWebcamDevice"` → `"EOPWebcamDevice"`

**File**: `system/manager/manager.py`
- 1 instance: `'EPDevDelayLoggerd'` → `'EOPDevDelayLoggerd'`

**File**: `system/hardware/storage.py`
- 1 instance: `"EP_RECORD_ROOT"` → `"EOP_RECORD_ROOT"`
- 1 instance: Environment variable reference in path

**File**: `selfdrive/controls/lib/eop_trip_controller.py`
- Parameter key references

### Priority 5: Migration Script Update

**File**: `tools/migrate_ep_to_eop.py`
- Add new parameter mappings discovered in Phase 2:
  - `EPScreenBrightness` → `EOPScreenBrightness`
  - `EPAlertVolumePercent` → `EOPAlertVolumePercent`
  - `EPDeviceLastLog` → `EOPDeviceLastLog`
  - `EPDeviceModelSelected` → `EOPDeviceModelSelected`
  - `EPDeviceModelList` → `EOPDeviceModelList`
  - `EPDeviceGoOffRoad` → `EOPDeviceGoOffRoad`
  - `EPDeviceAudibleAlertMode` → `EOPDeviceAudibleAlertMode`
  - `EPDeviceBeep` → `EOPDeviceBeep`
  - `EPTripTotalDistance` → `EOPTripTotalDistance`
  - `EPTripUptimeOnroad` → `EOPTripUptimeOnroad`
  - `EPTripTotalDrives` → `EOPTripTotalDrives`
  - `EPTripLifetimeEngagementRatio` → `EOPTripLifetimeEngagementRatio`
  - `EPSideRadarEnabled` → `EOPSideRadarEnabled`
  - `EPLeftCameraDevicePath` → `EOPLeftCameraDevicePath`
  - `EPRightCameraDevicePath` → `EOPRightCameraDevicePath`
  - `EPWebcamDevice` → `EOPWebcamDevice`
  - `EPDevDelayLoggerd` → `EOPDevDelayLoggerd`
  - `EP_RECORD_ROOT` → `EOP_RECORD_ROOT`

## Naming Convention Standards

### ✅ Correct Patterns
- **Parameter keys**: `"EOP*"` (e.g., `"EOPTJAEnabled"`)
- **Class names**: `Eop*` (e.g., `EopLqrController`)
- **File names**: `eop_*` (e.g., `eop_lqr_controller.py`)
- **Log messages**: `"EOP "` (e.g., `"EOP LQR Controller initialized"`)
- **Constants**: `EOP_*` (e.g., `EOP_SIDE_RADAR_ENABLED`)
- **Environment vars**: `EOP_*` (e.g., `EOP_RECORD_ROOT`)

### ❌ Incorrect Patterns (Being Fixed)
- `"EP*"` parameter keys
- `EP*` class names
- `"EP "` log message prefixes
- `EP_*` constants/env vars

## Testing Requirements

After Phase 2 fixes:
1. Rebuild cereal bindings on RK3588: `scons -u -j$(nproc)`
2. Run parameter migration script: `python3 tools/migrate_ep_to_eop.py`
3. Test affected controllers:
   - LQR adjuster and controller
   - TJA controller
   - TSC controller
   - TLSC controller
   - Trip controller
4. Test UI components:
   - Settings panel (brightness, volume)
   - Developer panel (last log)
   - Model selector
   - Software settings
   - Drive stats
5. Verify sound/alert system
6. Check hardware capabilities detection

## Breaking Changes

⚠️ **All users must run migration script after update**:
```bash
python3 tools/migrate_ep_to_eop.py
```

This will preserve user settings by migrating all parameter keys from old EP* to new EOP* format.

## Files Modified in Phase 2

### Python Files (7)
1. selfdrive/monitoringd/eop_driver_monitor.py
2. selfdrive/controls/lib/eop_lqr_adjuster.py
3. selfdrive/controls/lib/eop_lqr_controller.py
4. selfdrive/controls/lib/eop_tsc_controller.py
5. selfdrive/controls/lib/eop_tja_controller.py
6. selfdrive/controls/lib/eop_tlsc_controller.py
7. selfdrive/controls/lib/eop_trip_controller.py
8. selfdrive/ui/soundd.py
9. system/hardware/capabilities.py
10. system/sentry.py
11. system/manager/manager.py
12. system/hardware/storage.py
13. system/ui/lib/application.py
14. tools/migrate_ep_to_eop.py

### C++ Files (6)
1. selfdrive/ui/ui.h
2. selfdrive/ui/ui.cc
3. selfdrive/ui/qt/offroad/settings.cc
4. selfdrive/ui/qt/offroad/developer_panel.cc
5. selfdrive/ui/qt/offroad/model_selector.cc
6. selfdrive/ui/qt/offroad/software_settings.cc
7. selfdrive/ui/qt/widgets/drive_stats.cc
8. selfdrive/ui/qt/onroad/annotated_camera.cc
9. selfdrive/ui/qt/onroad/model.cc

## Progress Tracking

- [x] Phase 1: Asset files, critical parameters, schema (6 files) - Committed b0c10c0
- [x] Phase 2: Class names, log messages, UI properties (25 files) - Committed 4889b32
- [ ] Phase 3: Update migration script with new parameters
- [ ] Phase 4: Testing and validation
- [ ] Phase 5: Documentation update

## Phase 2 Completion Summary

**Committed**: 4889b32 (2026-02-09)
**Files Modified**: 25 code files + 2 tracking docs
**Total Fixes**: 69 naming inconsistencies

### Breakdown by Priority
- Priority 1 (Critical): 1 class name fix
- Priority 2 (High): 21 log message fixes
- Priority 3 (High): 6 scene property fixes
- Priority 4 (High): 47 parameter key fixes

All EP → EOP naming inconsistencies have been resolved in the codebase.
Remaining work: Update migration script to preserve user settings for
newly discovered parameters.

## Related Documentation

- Original refactor plan: `docs/NAMING_CONVENTION_REFACTOR.md`
- Original manifest: `docs/NAMING_REFACTOR_MANIFEST.md`
- Migration script: `tools/migrate_ep_to_eop.py`
