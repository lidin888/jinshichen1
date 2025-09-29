# TICI Code Cleanup Plan - RK3588 Dedicated Fork

**Rationale:** This is now a dedicated RK3588 fork with no TICI support planned.
**Impact:** Removes ~11MB of dead code, simplifies codebase
**Risk:** Low - all identified code is TICI-specific and never runs on RK3588

---

## Phase 1: Remove TICI Hardware Modules (Safe)

### 1.1 Delete TICI Hardware Directory
**Path:** `system/hardware/tici/` (11MB, 16 files)
**Contents:**
- `hardware.py` - TICI hardware class
- `agnos.py` - AGNOS update system
- `pins.py` - GPIO pin definitions
- `amplifier.py` - Audio amplifier control
- `iwlist.py` - WiFi scanning
- `esim.py` - eSIM management
- `power_monitor.py` - Power monitoring
- `tests/` - TICI hardware tests

**Action:**
```bash
git rm -r system/hardware/tici/
```

**Update Required:** `system/hardware/__init__.py`
```python
# Remove:
from openpilot.system.hardware.tici.hardware import Tici
if TICI:
  HARDWARE = Tici()
```

---

### 1.2 Delete QCOM GPS Daemon
**Path:** `system/qcomgpsd/` (56KB, 5 files)
**Contents:**
- `qcomgpsd.py` - Qualcomm modem GPS daemon
- `nmeaport.py` - NMEA parsing for QCOM modem
- `tests/test_qcomgpsd.py`

**Action:**
```bash
git rm -r system/qcomgpsd/
```

**Update Required:** `system/manager/process_config.py`
```python
# Remove line 108:
PythonProcess("qcomgpsd", "system.qcomgpsd.qcomgpsd", qcomgps, enabled=TICI),

# Remove function (no longer needed):
def qcomgps(started: bool, params: Params, CP: car.CarParams) -> bool:
  return started and not ublox_available()
```

---

### 1.3 Handle ubloxd/pigeond GPS Daemons
**Current:** `enabled=TICI` (lines 112-113)

**Option A - Enable for RK3588 (if hardware exists):**
```python
NativeProcess("ubloxd", "system/ubloxd", ["./ubloxd"], ublox, enabled=not PC),
PythonProcess("pigeond", "system.ubloxd.pigeond", ublox, enabled=not PC),
```

**Option B - Remove entirely (if no GPS hardware):**
```bash
git rm -r system/ubloxd/
# Remove from process_config.py
```

**Recommendation:** Option A - keep ubloxd, may have u-blox GPS hardware

---

## Phase 2: Remove TICI-Specific Camera Code

### 2.1 Remove Qualcomm Camera Driver
**Path:** `system/camerad/cameras/camera_qcom2.cc` + `.h`
**Size:** ~5KB
**Contents:** Qualcomm Spectra ISP camera interface

**Action:**
```bash
git rm system/camerad/cameras/camera_qcom2.cc
git rm system/camerad/cameras/camera_qcom2.h
```

**Update Required:** `system/camerad/SConscript`
- Remove camera_qcom2 from build
- Ensure RK3588 doesn't try to compile it

---

### 2.2 Remove Spectra ISP Code
**Path:** `system/camerad/cameras/spectra.cc` + `.h`
**Size:** ~10KB
**Contents:** Qualcomm Spectra ISP control

**Action:**
```bash
git rm system/camerad/cameras/spectra.cc
git rm system/camerad/cameras/spectra.h
```

---

### 2.3 Clean Up QCOM2 Conditionals
**Files with `#ifdef QCOM2`:**
- `system/camerad/SConscript`
- `selfdrive/ui/qt/qt_window.cc`
- `selfdrive/ui/qt/widgets/cameraview.cc`
- `system/loggerd/encoderd.cc`

**Action:** Remove `#ifdef QCOM2` blocks, keep only `#else` path

---

## Phase 3: Remove TICI Constants and Checks

### 3.1 Remove TICI Hardware Constant
**File:** `system/hardware/__init__.py`

**Current:**
```python
TICI = os.path.isfile('/TICI')
RK3588 = os.path.isfile('/RK3588')
PC = not TICI and not RK3588
```

**After:**
```python
RK3588 = os.path.isfile('/RK3588')
PC = not RK3588
# TICI is legacy, not supported
```

**Impact:** Breaks `if TICI:` checks throughout codebase
**Fix:** Replace `enabled=TICI` with `enabled=False` or remove

---

### 3.2 Remove TICI Device Camera Entries
**File:** `common/transformations/camera.py`

**Remove:**
```python
("tici", "unknown"): _ar_ox_config,
("tici", "ar0231"): _ar_ox_config,
("tici", "ox03c10"): _ar_ox_config,
("tici", "os04c10"): _os_config,
# Also tizi, mici
```

**Keep:**
```python
("rk3588", "ox03c10"): _ar_ox_config,
("rk3588", "unknown"): _ar_ox_config,
("pc", "unknown"): _ar_ox_config,  # for simulator
("unknown", "ar0231"): _ar_ox_config,  # legacy fallback
```

---

### 3.3 Clean Up Test Markers
**Files:** Multiple test files with `@pytest.mark.tici`

**Action:** Remove `@pytest.mark.tici` decorators
- `selfdrive/test/test_onroad.py`
- `selfdrive/test/test_updated.py`
- `system/camerad/test/test_camerad.py`
- `system/loggerd/tests/test_encoder.py`
- etc.

---

## Phase 4: Remove Debug Tools Requiring Panda Hardware

### 4.1 Mark Panda-Dependent Debug Tools
**Files requiring `from panda import Panda`:**
- `selfdrive/debug/car/vw_mqb_config.py`
- `selfdrive/debug/car/clear_dtc.py`
- `selfdrive/debug/read_dtc_status.py`
- `system/hardware/tici/tests/test_amplifier.py` (will be deleted)

**Option A:** Remove entirely
**Option B:** Add header comment: "# TICI-only - requires Panda USB hardware"

**Recommendation:** Option B - keep for reference, mark as non-functional

---

## Phase 5: Update Documentation

### 5.1 Update README/CLAUDE.md
- Remove references to TICI support
- Document RK3588-only nature
- Update hardware requirements

### 5.2 Update Process Config Comments
- Remove TICI-specific comments
- Document RK3588 process layout

### 5.3 Update Test Documentation
- Remove TICI test profiles
- Add RK3588 test profile with CPU budgets

---

## Implementation Order

### Step 1: Safe Deletions (No code changes needed)
```bash
git rm -r system/hardware/tici/
git rm -r system/qcomgpsd/
git rm system/camerad/cameras/camera_qcom2.*
git rm system/camerad/cameras/spectra.*
```

### Step 2: Process Config Updates
- Remove qcomgpsd process
- Update ubloxd/pigeond to `enabled=not PC`
- Remove qcomgps() function

### Step 3: Hardware Init Updates
- Remove TICI import and class
- Update TICI constant to False/removed
- Clean up PC detection logic

### Step 4: Camera Config Cleanup
- Remove TICI device camera entries
- Keep only RK3588, PC, and legacy fallbacks

### Step 5: Conditional Compilation Cleanup
- Remove `#ifdef QCOM2` blocks
- Remove `if TICI:` runtime checks

### Step 6: Test Cleanup
- Remove `@pytest.mark.tici` decorators
- Remove TICI test profiles
- Add RK3588 test profile

### Step 7: Documentation
- Update all docs to reflect RK3588-only
- Add migration notes for reference

---

## Validation Checklist

After cleanup:
- [ ] `grep -r "TICI" --include="*.py"` returns minimal results
- [ ] `grep -r "tici" --include="*.py"` only in camera configs
- [ ] `grep -r "QCOM" --include="*.py"` only in comments
- [ ] All processes start successfully on RK3588
- [ ] Tests pass on RK3588 hardware
- [ ] No import errors from deleted modules
- [ ] Build system compiles without QCOM2 flags

---

## Estimated Impact

**Code Removed:** ~11MB + scattered references
**Files Deleted:** ~30 files
**Lines Changed:** ~200 lines (imports, conditionals, config)
**Risk Level:** Low (all code is TICI-specific)
**Time Required:** 1-2 hours for careful cleanup

**Benefits:**
- Simpler codebase (no platform conditionals)
- Faster grep/search
- Clearer code paths
- No confusion about supported platforms
- Easier onboarding for new developers

---

**Ready to proceed?** I can execute this cleanup in phases, with commits at each step for easy rollback if needed.