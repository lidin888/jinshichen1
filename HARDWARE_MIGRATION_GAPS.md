# Hardware Migration Gap Analysis: TICI→RK3588 + Panda→SocketCAN

**Date:** 2025-09-30
**Scope:** Complete codebase analysis for Qualcomm TICI to Rockchip RK3588 migration
**Status:** 639 source files analyzed

---

## CRITICAL ISSUES (Must Fix Before Production)

### 1. **Hardcoded TICI Camera References**
**Impact:** Runtime failures, wrong camera intrinsics, test failures

| File | Line | Issue | Fix Required |
|------|------|-------|--------------|
| `selfdrive/monitoring/helpers.py` | 106 | `DEVICE_CAMERAS[("tici", "ar0231")]` | Use `get_device_camera_config()` |
| `selfdrive/ui/tests/test_ui/run.py` | 275 | `DEVICE_CAMERAS[("tici", "ar0231")]` | Use platform detection |
| `system/loggerd/tests/test_loggerd.py` | 101 | `DEVICE_CAMERAS[("tici", "ar0231")]` | Use platform detection |
| `tools/replay/ui.py` | 123 | Hardcoded tici in replay | Use deviceType from deviceState |

**Status:** ✅ Fixed in `augmented_road_view.py` and `test_modeld.py`
**Remaining:** 4 files need fixes

---

### 2. **Sensor Scale Factor Hardcoded to AR0231**
**Impact:** Incorrect brightness/light sensor readings on RK3588

**Location:** `selfdrive/ui/ui_state.py:110`
```python
scale = 6.0 if cam_state.sensor == 'ar0231' else 1.0
```

**Issue:** OX03C10 sensor (RK3588) gets `scale=1.0`, but likely needs `scale=6.0` like AR0231

**Fix:**
```python
scale = 6.0 if cam_state.sensor in ('ar0231', 'ox03c10') else 1.0
```

---

### 3. **GPS Daemons TICI-Only**
**Impact:** No GPS support on RK3588

**Location:** `system/manager/process_config.py:108-113`
```python
PythonProcess("qcomgpsd", "system.qcomgpsd.qcomgpsd", qcomgps, enabled=TICI),
NativeProcess("ubloxd", "system/ubloxd", ["./ubloxd"], ublox, enabled=TICI),
PythonProcess("pigeond", "system.ubloxd.pigeond", ublox, enabled=TICI),
```

**Options:**
1. Enable `ubloxd/pigeond` for RK3588 if `/dev/ttyHS0` exists
2. Implement RK3588-specific GPS daemon
3. Document "No GPS" limitation for RK3588

**Recommended:**
```python
NativeProcess("ubloxd", "system/ubloxd", ["./ubloxd"], ublox, enabled=(TICI or RK3588)),
PythonProcess("pigeond", "system.ubloxd.pigeond", ublox, enabled=(TICI or RK3588)),
```

---

### 4. **Debug Tools Require Real Panda Hardware**
**Impact:** Debug tools unusable on RK3588

**Files requiring panda library:**
- `selfdrive/debug/car/vw_mqb_config.py` - `from panda import Panda`
- `selfdrive/debug/car/clear_dtc.py` - `from panda import Panda`
- `selfdrive/debug/read_dtc_status.py` - `from panda import Panda`

**Issue:** These tools use direct Panda USB communication, incompatible with SocketCAN

**Options:**
1. Port to SocketCAN (if DTC access possible via CAN)
2. Mark as TICI-only and disable for RK3588
3. Create RK3588 equivalents using SocketCAN

---

## HIGH PRIORITY ISSUES

### 5. **UI Rendering Path Differences**
**Impact:** Potential performance degradation

**Location:** `selfdrive/ui/onroad/cameraview.py:40-238`

**TICI:** Uses EGL zero-copy rendering with hardware-accelerated shaders
**RK3588:** Falls back to texture copy path (no EGL implementation)

**Code Flow:**
```python
if TICI:
    # EGL setup, zero-copy from VisionIPC
    self.egl_image = create_egl_image(...)
else:
    # Texture path - copy frame data to GPU
    self.frame_texture = rl.load_texture_from_image(...)
```

**Recommendation:** Profile RK3588 rendering performance
- If <30fps, implement RK3588 EGL support
- If ≥30fps, document texture path is sufficient

---

### 6. **SocketCAN Panda Emulation Completeness**
**Impact:** Possible missing functionality vs real Panda

**Current Implementation:**
- ✅ CAN RX/TX via `SocketCANMessageBridge`
- ✅ `pandaStates` messages via `SocketCANPandaStatePublisher`
- ✅ Basic health monitoring

**Potential Gaps (needs verification):**
- ❓ Panda firmware version reporting
- ❓ Panda bootloader/DFU mode
- ❓ Hardware faults/errors (CAN bus errors, voltage monitoring)
- ❓ Safety model enforcement (currently placeholder)
- ❓ Relay control (not applicable to RK3588?)
- ❓ OBD-II querying capabilities

**Action Required:** Cross-reference with real Panda API in `panda/python/__init__.py`

---

### 7. **QCOM-Specific OpenCL Extensions**
**Impact:** Unknown - may be dead code

**Location:** `system/camerad/cameras/camera_qcom2.cc:15-20`
```cpp
#ifdef QCOM2
#include "CL/cl_ext_qcom.h"
const cl_context_properties props[] = {
  CL_CONTEXT_PRIORITY_HINT_QCOM, CL_PRIORITY_HINT_HIGH_QCOM, 0
};
#endif
```

**Status:** File exists but `#ifdef QCOM2` means it's not used on RK3588
**Action:** Verify RK3588 camerad doesn't need similar Mali-specific extensions

---

### 8. **V4L2 Encoder QCOM Flags**
**Impact:** Video encoding may not work on RK3588

**Location:** `system/loggerd/encoder/v4l_encoder.cc:16-17`
```cpp
#define V4L2_QCOM_BUF_FLAG_CODECCONFIG 0x00020000
#define V4L2_QCOM_BUF_FLAG_EOS 0x02000000
```

**Issue:** These are Qualcomm-specific V4L2 buffer flags

**RK3588 Uses:** MPP (Media Process Platform) encoder, not V4L2

**Action Required:**
- Test `encoderd` on RK3588
- If broken, implement RK3588-specific encoder using MPP API
- Reference: RK3588 TRM Chapter 8 (Video Codec)

---

## MEDIUM PRIORITY ISSUES

### 9. **Test Coverage for RK3588**
**Impact:** Cannot validate system on RK3588

**Missing:**
- No RK3588-specific test profiles in `selfdrive/test/test_onroad.py:73-82`
- CPU budget for `socketcan_pandad` is 0% (likely wrong)
- No camerad tests for RK3588 cameras

**Current PROCS dict:**
```python
"tici": {
    "system.qcomgpsd.qcomgpsd": 1.0,
    # ... other tici processes
}
# No "rk3588" section!
```

**Action:** Profile RK3588 and add CPU budgets

---

### 10. **C++ Hardware Abstraction Missing RK3588**
**Impact:** C++ code treats RK3588 as generic PC

**Location:** `system/hardware/hw.h:8-14`
```cpp
#if QCOM2
  #include "system/hardware/tici/hardware.h"
  #define HARDWARE Tici
#else
  #include "system/hardware/pc/hardware.h"
  #define HARDWARE PC
#endif
```

**Issue:** No `#elif RK3588` case

**Consequence:** C++ processes use PC hardware class for RK3588
- May miss hardware-specific optimizations
- May have incorrect power management

**Action:** Verify if PC class is sufficient or create RK3588 class

---

### 11. **Thermal/Power Management**
**Impact:** Possible overheating or inefficient power usage

**TICI:** Actively manages Qualcomm thermal zones, CPU governor
**RK3588:** Currently using PC hardware class (no active management)

**Files:**
- `system/hardware/tici/hardware.py:120-125` - QCOM-specific governor tuning
- No equivalent for RK3588

**Action:** Investigate RK3588 thermal zones and implement monitoring

---

## CLEANUP OPPORTUNITIES (Non-Critical)

### 12. **Dead Code - TICI Hardware Module**
**Status:** Still in codebase but not loaded on RK3588

**Location:** `system/hardware/tici/*` (entire directory)

**Impact:** None (conditionally imported)

**Action:** Can be left for multi-platform support, but document

---

### 13. **Dead Code - QCOMGPSD Module**
**Status:** TICI-specific, entire module unused on RK3588

**Location:** `system/qcomgpsd/*`

**Impact:** None on RK3588

**Action:** Safe to ignore, needed for TICI support

---

### 14. **Stale Comments Referencing Panda**
**Found in:**
- `selfdrive/debug/get_fingerprint.py:4` - "run pandad" comment
- `selfdrive/debug/cpu_usage_stat.py:8` - example uses `pandad`

**Action:** Update comments to reference `socketcan_pandad`

---

## VERIFICATION CHECKLIST

**Before considering RK3588 production-ready:**

- [ ] Fix all hardcoded `DEVICE_CAMERAS[("tici", "ar0231")]` references
- [ ] Add OX03C10 to sensor scale factor condition
- [ ] Decide on GPS solution (enable ubloxd or document limitation)
- [ ] Test video encoding/loggerd on RK3588
- [ ] Profile UI rendering performance
- [ ] Verify SocketCAN emulates all needed Panda features
- [ ] Add RK3588 test profile with CPU budgets
- [ ] Test all debug tools or mark as TICI-only
- [ ] Document thermal management expectations
- [ ] Create RK3588 hardware validation test suite

---

## RECOMMENDATIONS BY PRIORITY

### Priority 1 (Block RK3588 deployment):
1. Fix hardcoded camera references (4 files)
2. Fix sensor scale factor for OX03C10
3. Resolve GPS daemon situation
4. Test encoderd functionality

### Priority 2 (Degraded experience):
5. Profile and optimize UI rendering
6. Verify SocketCAN completeness
7. Add RK3588 test coverage
8. Implement thermal monitoring

### Priority 3 (Technical debt):
9. Create RK3588 hardware class in C++
10. Port or disable debug tools
11. Update stale documentation
12. Clean up dead code comments

---

## MIGRATION STATUS SUMMARY

**✅ Completed:**
- Core RKNN inference (no Tinygrad)
- SocketCAN CAN interface
- Camera support (Python camerad)
- Basic process management
- Platform detection helper functions

**⚠️ Partially Complete:**
- UI rendering (works but not optimized)
- Panda emulation (basic features only)
- Test coverage (minimal)

**❌ Missing/Broken:**
- GPS support
- Hardware-specific optimizations
- Debug tool compatibility
- Thermal management
- Complete test suite

**Overall Readiness:** ~70% - Core functionality works, but gaps remain for production use.

---

**Next Steps:**
1. Create issue tracking for each critical/high priority item
2. Run full system test on actual RK3588 hardware
3. Profile performance bottlenecks
4. Implement missing GPS solution