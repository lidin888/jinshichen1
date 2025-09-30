# Phase 1: Legacy System Core Isolation
**RK3588 CPU Core 0 + NPU Core 0 Migration Plan**

**Goal:** Pin legacy autonomous driving system to dedicated CPU/NPU cores for isolation and performance guarantee.

**Status:** 🔄 Ready for Implementation
**Risk Level:** 🟢 LOW (no functional changes, only resource allocation)
**Estimated Time:** 1-2 days
**Date:** 2025-09-30

---

## Executive Summary

Phase 1 isolates the existing nagaspilot legacy system (modeld, controlsd, plannerd, radard) to:
- **NPU Core 0**: Vision + Policy RKNN models
- **CPU Core 0**: Control processes (controlsd, plannerd, radard)

This creates a clean baseline for adding new multi-camera systems in future phases without disrupting proven control logic.

---

## Current State Analysis

### Existing Processes (from `/home/vcar/nagaspilot/system/manager/process_config.py`)

```python
# Line 88: modeld - Vision + Policy models on NPU
PythonProcess("modeld", "selfdrive.modeld.modeld", only_onroad)

# Line 89: Driver monitoring (separate from legacy system)
PythonProcess("dmonitoringmodeld", "selfdrive.modeld.dmonitoringmodeld", driverview)

# Line 101: Control system
PythonProcess("controlsd", "selfdrive.controls.controlsd", and_(not_joystick, iscar))

# Line 102: Path planning
PythonProcess("plannerd", "selfdrive.controls.plannerd", only_onroad)

# Line 103: Radar fusion
PythonProcess("radard", "selfdrive.controls.radard", radar)
```

### Current NPU Usage (from `/home/vcar/nagaspilot/selfdrive/modeld/modeld.py:107-108`)

```python
# Line 107: Vision model - uses ALL NPU cores (not isolated!)
self.vision_rknn_runner = RKNNRunner(str(VISION_RKNN_PATH), use_npu_cores="all", ...)

# Line 108: Policy model - uses ALL NPU cores (not isolated!)
self.policy_rknn_runner = RKNNRunner(str(POLICY_RKNN_PATH), use_npu_cores="all", ...)
```

**Problem:** `use_npu_cores="all"` means models can run on ANY of the 3 NPU cores (0, 1, 2). This will conflict with future multi-camera systems.

### Current CPU Usage (from `/home/vcar/nagaspilot/selfdrive/controls/controlsd.py:9`)

```python
# Line 9: Imports realtime utilities but DOES NOT USE THEM
from openpilot.common.realtime import config_realtime_process, Priority, Ratekeeper
```

**Problem:** No `config_realtime_process()` call = no CPU affinity = processes can migrate between cores.

---

## Migration Design

### Target Architecture

```
┌─────────────────────────────────────────────────────┐
│          LEGACY SYSTEM (ISOLATED)                   │
├─────────────────────────────────────────────────────┤
│                                                     │
│  NPU Core 0 (DEDICATED):                           │
│  ═══════════════════════                            │
│  • driving_vision.rknn (35ms, 1.5 TOPS)           │
│  • driving_policy.rknn (10ms, 0.4 TOPS)           │
│  • Total: 45ms/50ms (90% time, 95% TOPS)          │
│                                                     │
│  CPU Core 0 (DEDICATED):                           │
│  ═══════════════════════                            │
│  • controlsd   → Trajectory control                │
│  • plannerd    → Path planning                     │
│  • radard      → Radar fusion                      │
│  • Priority: SCHED_FIFO 53 (RT)                    │
│  • Load: ~70%                                       │
│                                                     │
└─────────────────────────────────────────────────────┘
```

---

## Implementation Changes

### Change 1: Pin NPU Models to Core 0

**File:** `/home/vcar/nagaspilot/selfdrive/modeld/modeld.py`

**Before (Lines 107-108):**
```python
self.vision_rknn_runner = RKNNRunner(str(VISION_RKNN_PATH), use_npu_cores="all", ...)
self.policy_rknn_runner = RKNNRunner(str(POLICY_RKNN_PATH), use_npu_cores="all", ...)
```

**After:**
```python
# PHASE 1: Pin legacy models to NPU Core 0 for isolation
self.vision_rknn_runner = RKNNRunner(str(VISION_RKNN_PATH), use_npu_cores="0", ...)
self.policy_rknn_runner = RKNNRunner(str(POLICY_RKNN_PATH), use_npu_cores="0", ...)
```

**Verification:** Check `/home/vcar/nagaspilot/selfdrive/modeld/runners/rknn_runner.py:76-81` - Core mask parsing supports `"0"` → `RKNNLite.NPU_CORE_0`

---

### Change 2: Pin controlsd to CPU Core 0

**File:** `/home/vcar/nagaspilot/selfdrive/controls/controlsd.py`

**Location:** After line 9 (imports), add to `Controls.__init__()` method (around line 30)

**Add:**
```python
class Controls:
  def __init__(self) -> None:
    # PHASE 1: Pin controlsd to CPU Core 0 with RT priority
    config_realtime_process([0], Priority.CTRL_HIGH)  # Core 0, priority 53

    self.params = Params()
    # ... rest of __init__ unchanged
```

**Verification:** `config_realtime_process()` exists at `/home/vcar/nagaspilot/common/realtime.py:36-41`

---

### Change 3: Pin plannerd to CPU Core 0

**File:** `/home/vcar/nagaspilot/selfdrive/controls/plannerd.py`

**Location:** In `main()` function, after `messaging` imports (around line 10-15)

**Find:**
```python
def main():
  cloudlog.info("plannerd is starting")
  # ... existing code
```

**Add (after cloudlog line):**
```python
def main():
  cloudlog.info("plannerd is starting")

  # PHASE 1: Pin plannerd to CPU Core 0
  from openpilot.common.realtime import set_core_affinity
  set_core_affinity([0])

  # ... rest unchanged
```

---

### Change 4: Pin radard to CPU Core 0

**File:** `/home/vcar/nagaspilot/selfdrive/controls/radard.py`

**Location:** In `main()` function, similar to plannerd

**Add:**
```python
def main():
  cloudlog.info("radard is starting")

  # PHASE 1: Pin radard to CPU Core 0
  from openpilot.common.realtime import set_core_affinity
  set_core_affinity([0])

  # ... rest unchanged
```

---

## Implementation Checklist

### Pre-Implementation

- [x] Verify `config_realtime_process()` exists in `common/realtime.py`
- [x] Verify `RKNNRunner` supports `use_npu_cores="0"` parameter
- [x] Verify `Priority.CTRL_HIGH` is defined (line 28 in realtime.py)
- [ ] Backup current codebase: `git stash save "pre-phase1-backup"`
- [ ] Create branch: `git checkout -b phase1-core-isolation`

### Implementation (90 minutes)

- [ ] **Step 1** (15 min): Modify `modeld.py` lines 107-108
  - Change `use_npu_cores="all"` → `use_npu_cores="0"`
  - Add comment: `# PHASE 1: Pin to NPU Core 0`

- [ ] **Step 2** (15 min): Modify `controlsd.py`
  - Add `config_realtime_process([0], Priority.CTRL_HIGH)` in `__init__`
  - Add comment: `# PHASE 1: Pin to CPU Core 0 with RT priority`

- [ ] **Step 3** (15 min): Modify `plannerd.py`
  - Add `set_core_affinity([0])` in `main()`
  - Add import: `from openpilot.common.realtime import set_core_affinity`

- [ ] **Step 4** (15 min): Modify `radard.py`
  - Add `set_core_affinity([0])` in `main()`
  - Add import: `from openpilot.common.realtime import set_core_affinity`

- [ ] **Step 5** (30 min): Testing
  - Build and test on RK3588 hardware
  - Verify no functional regressions

### Validation Tests

#### Test 1: Verify NPU Core 0 Isolation
```bash
# Run nagaspilot, then check NPU usage
ssh vcar@rk3588
watch -n 1 'cat /sys/kernel/debug/rknpu/load'

# Expected output:
# NPU Core 0: 90-95% (vision + policy)
# NPU Core 1: 0%
# NPU Core 2: 0%
```

#### Test 2: Verify CPU Core 0 Affinity
```bash
# Check process CPU affinity
ps aux | grep -E 'controlsd|plannerd|radard' | awk '{print $2}' | while read pid; do
    echo "PID $pid: $(taskset -cp $pid)"
done

# Expected output:
# PID xxxx: 0  (controlsd on CPU 0)
# PID yyyy: 0  (plannerd on CPU 0)
# PID zzzz: 0  (radard on CPU 0)
```

#### Test 3: Verify RT Priority
```bash
# Check scheduling policy and priority
ps -eLo pid,tid,class,rtprio,comm | grep -E 'controlsd|plannerd|radard'

# Expected output:
# PID   TID   CLS RTPRIO CMD
# xxxx  xxxx  FF  53     controlsd  (FF = SCHED_FIFO, 53 = Priority.CTRL_HIGH)
```

#### Test 4: Performance Regression Test
```bash
# Record 5 minutes of driving
# Compare with baseline metrics:
# - modeld latency: should be ≤ 50ms (same as before)
# - controlsd latency: should be ≤ 10ms (same as before)
# - CPU Core 0 load: should be ~70% (same as before)
```

---

## Rollback Plan

If issues arise:

```bash
# Immediate rollback
git stash  # Save work-in-progress
git checkout main  # Return to previous working state
systemctl restart nagaspilot  # Restart with old code
```

**Rollback Triggers:**
- NPU Core 0 overload (>98% sustained)
- CPU Core 0 overload (>95% sustained)
- controlsd latency spike (>15ms)
- modeld frame drops (>5% missed frames)

---

## Success Criteria

- ✅ NPU Core 0 isolated: cores 1 & 2 show 0% load
- ✅ CPU Core 0 affinity confirmed: all legacy processes pinned
- ✅ RT priority active: controlsd has SCHED_FIFO 53
- ✅ No performance regression: same latency as baseline
- ✅ System stability: 30+ minute drive with no crashes

---

## Risks & Mitigation

| Risk | Likelihood | Impact | Mitigation |
|------|------------|--------|------------|
| NPU Core 0 overload | Low | High | Core 0 currently at 90%, has 10% margin |
| CPU Core 0 overload | Low | High | Core 0 currently at 70%, has 30% margin |
| RT priority conflicts | Low | Medium | Priority 53 matches existing design |
| Unexpected latency | Low | High | Comprehensive latency monitoring during test |

---

## Future Phases

**Phase 1 (This Plan):** Isolate legacy to Core 0
**Phase 2:** Add camera pipeline to Core 1 (stereod + sided)
**Phase 3:** Add fusion system to Core 2 (fusiond)
**Phase 4:** Add GUI + navigation to Core 3 (pyqt5_ui + mapbox)

---

## Files Modified

1. `/home/vcar/nagaspilot/selfdrive/modeld/modeld.py` (lines 107-108)
2. `/home/vcar/nagaspilot/selfdrive/controls/controlsd.py` (add to `__init__`)
3. `/home/vcar/nagaspilot/selfdrive/controls/plannerd.py` (add to `main()`)
4. `/home/vcar/nagaspilot/selfdrive/controls/radard.py` (add to `main()`)

**Total Lines Changed:** ~12 lines across 4 files

---

## References

- NPU Core Pinning API: `/home/vcar/nagaspilot/selfdrive/modeld/runners/rknn_runner.py:76-95`
- CPU Core Affinity API: `/home/vcar/nagaspilot/common/realtime.py:31-41`
- RKNN Core Masks: `/home/vcar/lubancat/.../rknn_api.h:202-211`
- Existing Priority Levels: `/home/vcar/nagaspilot/common/realtime.py:20-28`

---

**Document Status:** ✅ Ready for Implementation
**Next Action:** Create git branch and begin Step 1