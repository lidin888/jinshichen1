# Safe Cleanup Checklist for RK3588 Fork

**Objective:** Remove dead code that is 100% safe (no risk of breaking RK3588 functionality)

---

## ✅ SAFE TO REMOVE (Zero Risk)

### 1. Comment/Documentation Updates
**Risk:** None - only text changes

- [ ] `selfdrive/debug/cpu_usage_stat.py:8-10` - Update example from "pandad" to "socketcan_pandad"
- [ ] `selfdrive/debug/car/fw_versions.py` - Update comment "Set up params for pandad" → "socketcan_pandad"
- [ ] `selfdrive/debug/car/ecu_addrs.py` - Same comment update
- [ ] `system/manager/process.py:21` - Remove TODO about tinygrad check (no longer relevant)

**Action:** Simple text replacements, no code changes

---

### 2. Compiled Python Artifacts
**Risk:** None - regenerated automatically

```bash
find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null
find . -name "*.pyc" -delete
find . -name "*.pyo" -delete
```

**Impact:** ~275 __pycache__ dirs, ~20 .pyc files
**Safety:** These are build artifacts, safe to delete

---

### 3. Update Debug Tool Comments
**Risk:** None - tools still work, just update warnings

Files that check for `pandad` running:
- `selfdrive/debug/car/hyundai_enable_radar_points.py:12-14`
- `selfdrive/debug/car/clear_dtc.py:18-20`
- `selfdrive/debug/read_dtc_status.py:18-20`

Change:
```python
# OLD:
check_output(["pidof", "pandad"])
print("pandad is running, please kill openpilot...")

# NEW:
check_output(["pidof", "socketcan_pandad"])
print("socketcan_pandad is running, please kill openpilot...")
```

**Safety:** These are standalone debug scripts, not part of runtime

---

## ⚠️ MEDIUM RISK (Review Needed)

### 4. Debug Tools Requiring Real Panda Hardware
**Risk:** Medium - tools become unusable, but only affect debugging

**Files:**
- `selfdrive/debug/car/vw_mqb_config.py` - Uses `from panda import Panda`
- `selfdrive/debug/car/clear_dtc.py` - Uses `from panda import Panda`
- `selfdrive/debug/read_dtc_status.py` - Uses `from panda import Panda`

**Options:**
1. **Add RK3588 compatibility check:**
```python
import sys
from openpilot.system.hardware import RK3588

if RK3588:
    print("❌ This tool requires real Panda hardware (TICI only)")
    print("RK3588 uses SocketCAN - this tool is not compatible")
    sys.exit(1)

from panda import Panda
```

2. **Mark as deprecated/TICI-only** - Add comment at top
3. **Remove entirely** - More aggressive

**Recommendation:** Option 1 (graceful error message)

---

### 5. TICI Test File
**Risk:** Low - test file for TICI-only hardware

**File:** `system/hardware/tici/tests/test_amplifier.py`
- Imports `from panda import Panda`
- Tests TICI-specific amplifier hardware

**Options:**
1. Skip test on RK3588: Add `@pytest.mark.skipif(RK3588, reason="TICI-only test")`
2. Leave as-is (won't run on RK3588 anyway)
3. Delete (more aggressive)

**Recommendation:** Option 2 (leave as-is, it's in tici/tests/)

---

## ❌ DO NOT REMOVE (Keep for Safety)

### 6. TICI Hardware Module
**Location:** `system/hardware/tici/*`
**Size:** 11MB
**Risk:** HIGH - might break imports/tests

**Reason to keep:**
- Conditionally imported only on TICI: `if TICI: from system.hardware.tici import Tici`
- Zero runtime cost on RK3588
- Maintains ability to run tests/CI on PC
- OpenPilot design pattern for multi-platform support

**Action:** KEEP

---

### 7. QCOM GPS Module
**Location:** `system/qcomgpsd/*`
**Size:** 56KB
**Risk:** MEDIUM - process config still references it

**Reason to keep:**
- Still in `process_config.py`: `enabled=TICI`
- May break manager if removed
- Small footprint (56KB)

**Action:** KEEP (or modify process_config first)

---

### 8. QCOM Camera Drivers
**Location:** `system/camerad/cameras/camera_qcom2.cc`
**Size:** Part of 164KB cameras/ dir
**Risk:** MEDIUM - build system may reference it

**Reason to keep:**
- Inside `#ifdef QCOM2` guards
- Doesn't compile on RK3588
- Part of camerad build

**Action:** KEEP

---

## 📋 RECOMMENDED SAFE CLEANUP ACTIONS

**Priority 1 (Immediate, Zero Risk):**
```bash
# 1. Clean compiled artifacts
find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null
find . -name "*.pyc" -delete
find . -name "*.pyo" -delete

# 2. Update comments (manual edits in files listed above)
```

**Priority 2 (Low Risk, Good Practice):**
- Add RK3588 checks to debug tools that use real Panda
- Update pandad → socketcan_pandad in comments/examples

**Priority 3 (Skip for Now):**
- Removing TICI/QCOM modules (too risky, no benefit)

---

## Summary

**Safe to remove immediately:**
- ✅ __pycache__ and .pyc files (~295 files)
- ✅ Comment updates (~5 files)

**Safe with minor changes:**
- ⚠️ Debug tool compatibility checks (~3 files)

**DO NOT REMOVE:**
- ❌ TICI hardware module (11MB, but isolated)
- ❌ QCOM GPS module (56KB, process config dependency)
- ❌ QCOM camera drivers (build system dependency)

**Total safe cleanup:** ~295 compiled files + documentation updates
**Risk level:** MINIMAL
**Benefit:** Cleaner repository, updated documentation