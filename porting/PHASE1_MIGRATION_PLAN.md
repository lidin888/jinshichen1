# Phase 1: Legacy System Consolidation to Core 4
**RK3588 CPU Core 4 (A76) + NPU Core 0 Isolation**

**Goal:** Consolidate ALL legacy autonomous driving processes to single A76 core (Core 4) and dedicated NPU Core 0.

**Status:** 🔄 Ready for Implementation
**Risk Level:** 🟡 MEDIUM (90% core saturation)
**Estimated Time:** 2-3 hours
**Date:** 2025-09-30

---

## Executive Summary

Phase 1 consolidates the existing nagaspilot legacy system (modeld, controlsd, plannerd, radard) to:
- **NPU Core 0**: Vision + Policy RKNN models (isolated from future multi-camera NPU work)
- **CPU Core 4 (A76)**: ALL control processes on single big core

This keeps cores 5-7 (A76) completely free for future multi-camera fusion architecture (Phases 2-4).

**Trade-off:** Core 4 will run at ~90% load (high risk) but reserves 3 full A76 cores for future expansion.

---

## RK3588 Core Architecture

**8 Total Cores:**
- **Cores 0-3:** Cortex-A55 (LITTLE) @ 1.8GHz → Background services only
- **Cores 4-7:** Cortex-A76 (BIG) @ 2.4GHz → Autonomous driving workloads

**Phase 1 Strategy:** Use ONLY Core 4 for all legacy, keep 5-7 free.

---

## Current State Analysis

### CPU Core Allocation (from codebase inspection)

| Process | Current Core | Priority | File:Line |
|---------|--------------|----------|-----------|
| **controlsd** | 4 (A76) ✅ | CTRL_HIGH (53) | controlsd.py:232 |
| **plannerd** | 5 (A76) ❌ | CTRL_LOW (51) | plannerd.py:12 |
| **radard** | 5 (A76) ❌ | CTRL_LOW (51) | radard.py:256 |
| **modeld** | 7 (A76) ❌ | 54 | modeld.py:204 |

**Finding:** controlsd already on Core 4. Need to move plannerd (5→4), radard (5→4), modeld (7→4).

### NPU Core Allocation (from modeld.py:107-108)

```python
self.vision_rknn_runner = RKNNRunner(str(VISION_RKNN_PATH), use_npu_cores="all", ...)
self.policy_rknn_runner = RKNNRunner(str(POLICY_RKNN_PATH), use_npu_cores="all", ...)
```

**Problem:** `use_npu_cores="all"` means legacy models can run on ANY NPU core (0,1,2), conflicting with future multi-camera NPU work on cores 1-2.

---

## Target Architecture

```
┌─────────────────────────────────────────────────────────────┐
│        LEGACY SYSTEM (FULLY CONSOLIDATED)                   │
├─────────────────────────────────────────────────────────────┤
│                                                             │
│  NPU Core 0 (DEDICATED):                                   │
│  ═══════════════════════                                    │
│  • driving_vision.rknn (35ms, 1.5 TOPS)                   │
│  • driving_policy.rknn (10ms, 0.4 TOPS)                   │
│  • Total: 45ms/50ms (90% time, 95% TOPS)                  │
│                                                             │
│  CPU Core 4 (A76 - DEDICATED):                             │
│  ═══════════════════════════════                            │
│  • controlsd   → RT priority 53 (~25% CPU)                │
│  • plannerd    → RT priority 51 (~15% CPU)                │
│  • radard      → RT priority 51 (~10% CPU)                │
│  • modeld      → RT priority 54 (~40% CPU coordination)   │
│  • TOTAL LOAD: ~90% ⚠️ HIGH SATURATION                    │
│                                                             │
│  CPU Cores 5-7 (A76 - RESERVED):                           │
│  ═══════════════════════════════                            │
│  • Core 5: Future camera pipeline (Phase 2)               │
│  • Core 6: Future fusion system (Phase 3)                 │
│  • Core 7: Future GUI + navigation (Phase 4)              │
│                                                             │
└─────────────────────────────────────────────────────────────┘
```

---

## Implementation Changes

### Change 1: Pin NPU Models to Core 0

**File:** `/home/vcar/nagaspilot/selfdrive/modeld/modeld.py`

**Lines 107-108:**
```python
# BEFORE:
self.vision_rknn_runner = RKNNRunner(str(VISION_RKNN_PATH), use_npu_cores="all", ...)
self.policy_rknn_runner = RKNNRunner(str(POLICY_RKNN_PATH), use_npu_cores="all", ...)

# AFTER:
# PHASE 1: Pin legacy models to NPU Core 0 (reserve cores 1-2 for future multi-camera)
self.vision_rknn_runner = RKNNRunner(str(VISION_RKNN_PATH), use_npu_cores="0", ...)
self.policy_rknn_runner = RKNNRunner(str(POLICY_RKNN_PATH), use_npu_cores="0", ...)
```

---

### Change 2: Move modeld to Core 4

**File:** `/home/vcar/nagaspilot/selfdrive/modeld/modeld.py`

**Line 204:**
```python
# BEFORE:
config_realtime_process(7, 54)

# AFTER:
# PHASE 1: Consolidate to Core 4 with legacy control processes
config_realtime_process(4, 54)
```

---

### Change 3: Move plannerd to Core 4

**File:** `/home/vcar/nagaspilot/selfdrive/controls/plannerd.py`

**Line 12:**
```python
# BEFORE:
config_realtime_process(5, Priority.CTRL_LOW)

# AFTER:
# PHASE 1: Consolidate to Core 4 with controlsd/radard
config_realtime_process(4, Priority.CTRL_LOW)
```

---

### Change 4: Move radard to Core 4

**File:** `/home/vcar/nagaspilot/selfdrive/controls/radard.py`

**Line 256:**
```python
# BEFORE:
config_realtime_process(5, Priority.CTRL_LOW)

# AFTER:
# PHASE 1: Consolidate to Core 4 with controlsd/plannerd
config_realtime_process(4, Priority.CTRL_LOW)
```

---

### Change 5: Verify controlsd (NO CHANGE NEEDED)

**File:** `/home/vcar/nagaspilot/selfdrive/controls/controlsd.py`

**Line 232:**
```python
# Already correct - no change needed
config_realtime_process(4, Priority.CTRL_HIGH)
```

---

## Implementation Checklist

### Pre-Implementation

- [ ] Backup codebase: `git stash save "pre-phase1-core4-consolidation"`
- [ ] Create branch: `git checkout -b phase1-core4-consolidation`
- [ ] Verify test environment available

### Implementation (60 minutes)

- [ ] **Change 1** (10 min): modeld.py NPU pinning (lines 107-108)
- [ ] **Change 2** (10 min): modeld.py CPU Core 4 (line 204)
- [ ] **Change 3** (10 min): plannerd.py Core 4 (line 12)
- [ ] **Change 4** (10 min): radard.py Core 4 (line 256)
- [ ] **Change 5** (5 min): Verify controlsd.py (line 232) - no change
- [ ] **Build** (15 min): `scons -j8`

---

## Validation Tests

### Test 1: Verify NPU Core 0 Isolation
```bash
# After starting nagaspilot, monitor NPU usage
watch -n 1 'cat /sys/kernel/debug/rknpu/load'

# EXPECTED:
# NPU Core 0: 90-95% (vision + policy)
# NPU Core 1: 0%      (reserved for future)
# NPU Core 2: 0%      (reserved for future)
```

### Test 2: Verify CPU Core 4 Consolidation
```bash
# Check all legacy processes pinned to Core 4
ps aux | grep -E 'modeld|controlsd|plannerd|radard' | awk '{print $2}' | while read pid; do
    echo "$(ps -p $pid -o comm=): $(taskset -cp $pid | awk '{print $NF}')"
done

# EXPECTED OUTPUT:
# modeld: 4
# controlsd: 4
# plannerd: 4
# radard: 4
```

### Test 3: Monitor Core 4 Load
```bash
# Monitor Core 4 CPU usage (should be 85-95%)
mpstat -P 4 1

# WARNING: If sustained >95%, system may experience latency spikes
```

### Test 4: Verify RT Priorities
```bash
ps -eLo pid,class,rtprio,comm | grep -E 'modeld|controlsd|plannerd|radard'

# EXPECTED:
# xxxx FF 54 modeld       (highest priority)
# yyyy FF 53 controlsd    (CTRL_HIGH)
# zzzz FF 51 plannerd     (CTRL_LOW)
# aaaa FF 51 radard       (CTRL_LOW)
```

### Test 5: Functional Regression Test
```bash
# 10-minute test drive
# Compare metrics vs baseline:
# - modeld latency: ≤50ms (no regression)
# - controlsd latency: ≤10ms (no regression)
# - No frame drops
# - No control lag
```

---

## Risk Assessment

### Core 4 Saturation Risk (HIGH)

**Load Breakdown:**
- controlsd: ~25% CPU
- plannerd: ~15% CPU
- radard: ~10% CPU
- modeld coordination: ~40% CPU
- **TOTAL: ~90%** ⚠️

**Mitigation:**
- RT priorities ensure critical processes preempt others
- Priority 54 (modeld) > 53 (controlsd) > 51 (plannerd/radard)
- 10% margin for bursts

**Rollback Triggers:**
- Core 4 sustained >95% for >30 seconds
- controlsd latency >15ms (10ms + 50% margin)
- modeld frame drops >5%

---

## Rollback Plan

```bash
# Immediate rollback if issues occur
git stash  # Save changes if needed
git checkout C3L  # Return to main branch
systemctl restart nagaspilot
```

**When to Rollback:**
1. Core 4 overload (>95% sustained)
2. Control latency spike (>15ms)
3. NPU inference failures
4. System instability (crashes, hangs)

---

## Success Criteria

✅ NPU Core 0 isolated (cores 1-2 at 0%)
✅ All 4 legacy processes on Core 4
✅ Cores 5-7 completely free (<5% load)
✅ Core 4 load 85-90% (acceptable range)
✅ No functional regression (latency, stability)
✅ 30-minute stable test drive

---

## Files Modified

| File | Line(s) | Change |
|------|---------|--------|
| `selfdrive/modeld/modeld.py` | 107-108 | `use_npu_cores="all"` → `"0"` |
| `selfdrive/modeld/modeld.py` | 204 | `config_realtime_process(7, 54)` → `(4, 54)` |
| `selfdrive/controls/plannerd.py` | 12 | `config_realtime_process(5, ...)` → `(4, ...)` |
| `selfdrive/controls/radard.py` | 256 | `config_realtime_process(5, ...)` → `(4, ...)` |
| `selfdrive/controls/controlsd.py` | 232 | **NO CHANGE** (already Core 4) |

**Total:** 5 line changes across 3 files

---

## Next Steps After Phase 1

**Phase 2:** Implement camera pipeline (stereod + sided) on Core 5
**Phase 3:** Implement fusion system (fusiond) on Core 6
**Phase 4:** Implement PyQt5 UI + navigation on Core 7

---

**Document Status:** ✅ Ready for Implementation
**Risk Accepted:** Core 4 at 90% load for clean separation
**Next Action:** Execute implementation checklist