# Naming Convention Refactor: EP → EOP

**Date**: 2026-02-09T06:40:43Z
**Status**: In Progress
**Breaking Change**: Yes - Requires parameter migration

## Overview

Complete refactoring to standardize naming from `EP` (EnhancedPilot) to `EOP` (EnhancedOpenPilot) across the entire codebase.

## Naming Standards

| Context | Pattern | Example |
|---------|---------|---------|
| File names | `eop_*` (snake_case) | `eop_dec_controller.py` |
| Class names | `Eop*` (PascalCase) | `EopDecController` |
| Constants | `EOP_*` (SCREAMING_SNAKE_CASE) | `EOP_DEBRIS_ENABLED` |
| Param keys | `"EOP*"` (PascalCase string) | `"EOPDebrisEnabled"` |
| Service names | `"eop*"` (camelCase) | `"eopPlateDebug"` |

## Changes Required

### 1. Python Constants (166 instances, 17 files)

#### selfdrive/debrisd/debrisd.py (4 instances)
```python
# Line 37-38
EP_DEBRIS_ENABLED → EOP_DEBRIS_ENABLED
EP_DEBRIS_AVAILABLE → EOP_DEBRIS_AVAILABLE
"EPDebrisEnabled" → "EOPDebrisEnabled"
"EPDebrisAvailable" → "EOPDebrisAvailable"
```

#### selfdrive/car/side_radar_config.py (6 instances)
```python
EP_* constants → EOP_* constants
"EP*" param strings → "EOP*" param strings
```

#### selfdrive/groundd/groundd.py (7 instances)
```python
EP_* constants → EOP_* constants
"EP*" param strings → "EOP*" param strings
```

#### selfdrive/trackd/trackd.py (4 instances)
```python
EP_* constants → EOP_* constants
"EP*" param strings → "EOP*" param strings
```

#### selfdrive/gridd/gridd.py (4 instances)
```python
EP_* constants → EOP_* constants
"EP*" param strings → "EOP*" param strings
```

#### selfdrive/stereod/stereod.py (4 instances)
```python
EP_* constants → EOP_* constants
"EP*" param strings → "EOP*" param strings
```

#### selfdrive/predictd/predictd.py (4 instances)
```python
EP_* constants → EOP_* constants
"EP*" param strings → "EOP*" param strings
```

#### selfdrive/monitoringd/monitoringd.py (33 instances)
```python
EP_* constants → EOP_* constants
"EP*" param strings → "EOP*" param strings
```

#### selfdrive/sided/sided.py (10 instances)
```python
EP_* constants → EOP_* constants
"EP*" param strings → "EOP*" param strings
```

#### selfdrive/monitoringd/eop_driver_monitor.py (30 instances)
```python
EP_* constants → EOP_* constants
"EP*" param strings → "EOP*" param strings
```

#### Additional files (remaining instances)
- selfdrive/ui/qt/onroad/onroad_home.h (8 instances)
- selfdrive/ui/qt/onroad/onroad_home.cc (7 instances)
- cereal/log.capnp.h (33 instances)
- system/hardware/storage.py (1 instance)
- system/hardware/hw.py (2 instances)
- system/hardware/hardwared.py (5 instances)
- tools/lqr_migration.py (4 instances)

### 2. Parameter Keys in common/params_keys.h (~40 instances)

```cpp
// Lines 143-192 (approximate)
{"EPDeviceLastLog", ...} → {"EOPDeviceLastLog", ...}
{"EPDeviceResetConf", ...} → {"EOPDeviceResetConf", ...}
{"EPDeviceIsRhd", ...} → {"EOPDeviceIsRhd", ...}
{"EPDeviceMonitoringDisabled", ...} → {"EOPDeviceMonitoringDisabled", ...}
{"EPDeviceBeep", ...} → {"EOPDeviceBeep", ...}
{"EPLatALCC", ...} → {"EOPLatALCC", ...}
{"EPALCCEnabled", ...} → {"EOPALCCEnabled", ...}
{"EPALCCAllowAlways", ...} → {"EOPALCCAllowAlways", ...}
{"EPALCCHoldAtStandstill", ...} → {"EOPALCCHoldAtStandstill", ...}
{"EPALCCBrakeMode", ...} → {"EOPALCCBrakeMode", ...}
{"EPALCCPersonalityProfile", ...} → {"EOPALCCPersonalityProfile", ...}
{"EPALCCCustomAggressiveness", ...} → {"EOPALCCCustomAggressiveness", ...}
{"EPALCCCustomSmoothFactor", ...} → {"EOPALCCCustomSmoothFactor", ...}
{"EPRainSensitivity", ...} → {"EOPRainSensitivity", ...}
{"EPAutoLaneChange", ...} → {"EOPAutoLaneChange", ...}
{"EPLaneChangeDelay", ...} → {"EOPLaneChangeDelay", ...}
{"EPMinimumLaneWidth", ...} → {"EOPMinimumLaneWidth", ...}
{"EPOneLaneChange", ...} → {"EOPOneLaneChange", ...}
{"EPUIDisplayMode", ...} → {"EOPUIDisplayMode", ...}
{"EPDeviceModelSelected", ...} → {"EOPDeviceModelSelected", ...}
{"EPDeviceModelList", ...} → {"EOPDeviceModelList", ...}
{"EPLatLCASpeed", ...} → {"EOPLatLCASpeed", ...}
{"EPDecEnabled", ...} → {"EOPDecEnabled", ...}
{"EPDeviceGoOffRoad", ...} → {"EOPDeviceGoOffRoad", ...}
{"EPUIHideHudSpeedKph", ...} → {"EOPUIHideHudSpeedKph", ...}
{"EPLonExtRadar", ...} → {"EOPLonExtRadar", ...}
{"EPDLPMode", ...} → {"EOPDLPMode", ...}
{"EPDLPCurvesEnabled", ...} → {"EOPDLPCurvesEnabled", ...}
{"EPTSCEnabled", ...} → {"EOPTSCEnabled", ...}
{"EPTSCUseMap", ...} → {"EOPTSCUseMap", ...}
{"EPDeviceAutoShutdownIn", ...} → {"EOPDeviceAutoShutdownIn", ...}
... (and more)
```

### 3. Class Name Exception

#### selfdrive/controls/lib/eop_lqr_controller.py
```python
# Line 20
class EPLQRController(LatControl): → class EopLqrController(LatControl):

# Line 385
return EPLQRController(CP, CI) → return EopLqrController(CP, CI)

# Line 400
controller = EPLQRController(CP, None) → controller = EopLqrController(CP, None)
```

### 4. Documentation

#### third_party/rga/README.md
```markdown
Line 27: "Used by EnhancedPilot" → "Used by EnhancedOpenPilot"
Line 53: "EnhancedPilot Implementation" → "EnhancedOpenPilot Implementation"
```

#### teleoprtc/README.md
```markdown
Line 3: "EnhancedPilot's remote driving" → "EnhancedOpenPilot's remote driving"
```

#### Translation files
- selfdrive/ui/translations/main_zh-CHT.ts: Multiple "EnhancedPilot" → "EnhancedOpenPilot"
- selfdrive/ui/translations/main_th.ts: Multiple "EnhancedPilot" → "EnhancedOpenPilot"

## Parameter Migration Strategy

**CRITICAL**: Users will lose all settings if we don't migrate parameters!

### Migration Script Required

Create `tools/migrate_ep_to_eop.py`:

```python
#!/usr/bin/env python3
"""Migrate EP* parameters to EOP* parameters"""

from openpilot.common.params import Params

OLD_TO_NEW = {
    "EPDebrisEnabled": "EOPDebrisEnabled",
    "EPDebrisAvailable": "EOPDebrisAvailable",
    "EPDeviceLastLog": "EOPDeviceLastLog",
    "EPDeviceResetConf": "EOPDeviceResetConf",
    "EPDeviceIsRhd": "EOPDeviceIsRhd",
    # ... (all ~40+ parameters)
}

def migrate_params():
    params = Params()
    migrated = 0

    for old_key, new_key in OLD_TO_NEW.items():
        try:
            value = params.get(old_key)
            if value is not None:
                params.put(new_key, value)
                params.delete(old_key)
                migrated += 1
                print(f"Migrated: {old_key} → {new_key}")
        except Exception as e:
            print(f"Error migrating {old_key}: {e}")

    print(f"\nTotal migrated: {migrated} parameters")

if __name__ == "__main__":
    migrate_params()
```

### Migration Execution

1. Run migration script before first boot with new code
2. Script should be called from `launch_openpilot.sh` automatically
3. Keep migration script for at least 3 releases

## Testing Strategy

### Unit Tests
- All controller tests must pass
- All daemon tests must pass
- Parameter access tests must pass

### Integration Tests
- Route replay tests
- UI settings verification
- All toggles work correctly

### Manual Testing
- Verify all EOP settings in UI
- Verify controller enable/disable
- Verify parameter persistence across reboots

## Rollout Plan

1. ✅ Create tracking documentation (this file)
2. ⏳ Create parameter migration script
3. ⏳ Update all code references (constants, params, classes)
4. ⏳ Update documentation
5. ⏳ Run all tests
6. ⏳ Update translations
7. ⏳ Update launch script to call migration
8. ⏳ Test migration on clean install
9. ⏳ Test migration on existing install with settings
10. ⏳ Create PR with all changes

## Verification Checklist

- [ ] No `EP_` constants remain in code (except in migration script)
- [ ] No `"EP*"` param strings remain (except in migration script)
- [ ] No `EPLQRController` class references remain
- [ ] All tests pass
- [ ] Migration script tested on real device
- [ ] Documentation updated
- [ ] Translations updated
- [ ] No references to "EnhancedPilot" (only "EnhancedOpenPilot")

## Files Modified

### Python Files (29 files)
- selfdrive/debrisd/debrisd.py
- selfdrive/car/side_radar_config.py
- selfdrive/groundd/groundd.py
- selfdrive/trackd/trackd.py
- selfdrive/gridd/gridd.py
- selfdrive/stereod/stereod.py
- selfdrive/predictd/predictd.py
- selfdrive/monitoringd/monitoringd.py
- selfdrive/sided/sided.py
- selfdrive/monitoringd/eop_driver_monitor.py
- selfdrive/controls/lib/eop_lqr_controller.py
- selfdrive/controls/lib/eop_tsc_controller.py
- selfdrive/controls/lib/eop_soc_controller.py
- selfdrive/controls/lib/eop_tja_controller.py
- selfdrive/controls/lib/eop_tlsc_controller.py
- selfdrive/controls/lib/eop_lqr_adjuster.py
- selfdrive/controls/lib/eop_dec_controller.py
- selfdrive/controls/lib/eop_dlp_controller.py
- selfdrive/controls/lib/eop_dtsa_controller.py
- selfdrive/controls/lib/eop_lca_controller.py
- selfdrive/controls/controlsd.py
- selfdrive/car/card.py
- selfdrive/pathd/pathd.py
- selfdrive/plated/controller.py
- system/hardware/storage.py
- system/hardware/hw.py
- system/hardware/hardwared.py
- system/hardware/power_monitoring.py
- system/manager/process_config.py

### C++ Files (4 files)
- common/params_keys.h
- selfdrive/ui/qt/onroad/onroad_home.h
- selfdrive/ui/qt/onroad/onroad_home.cc
- selfdrive/ui/qt/offroad/eop_panel.cc

### Documentation (5 files)
- third_party/rga/README.md
- teleoprtc/README.md
- selfdrive/ui/translations/main_zh-CHT.ts
- selfdrive/ui/translations/main_th.ts
- pyproject.toml

### Test Files (2 files)
- selfdrive/controls/tests/test_eop_tja_controller.py
- selfdrive/controls/lib/tests/test_eop_lqr_adjuster.py

### New Files
- tools/migrate_ep_to_eop.py (migration script)

## Risk Assessment

**High Risk Areas:**
1. Parameter keys change - requires migration
2. Class name change affects imports
3. C++ header changes require rebuild

**Mitigation:**
1. Comprehensive testing before deployment
2. Migration script with rollback capability
3. Keep old params for 1 week before deletion
4. Test on multiple devices before release

## Notes

- This is a breaking change that requires coordination
- All active development branches must be updated
- Users must run migration or lose settings
- Consider announcing in release notes
