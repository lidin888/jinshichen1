# Phase 1: Legacy System Consolidation to Core 4
**RK3588 CPU Core 4 (A76) + NPU Core 0 Isolation**

**Goal:** Consolidate ALL legacy autonomous driving processes to single A76 core (Core 4) and dedicated NPU Core 0.

**Status:** 🔄 Ready for Implementation
**Risk Level:** 🟡 MEDIUM-HIGH (90% core saturation, 5 RT processes)
**Estimated Time:** 2-3 hours
**Date:** 2025-09-30

---

## Executive Summary

Phase 1 consolidates the existing nagaspilot legacy system (modeld, controlsd, plannerd) to:
- **NPU Core 0**: Vision + Policy RKNN models (isolated from future multi-camera NPU work)
- **CPU Core 4 (A76)**: ALL control processes on single big core

This keeps cores 5-7 (A76) completely free for future multi-camera fusion architecture (Phases 2-4).

**Note:** radard excluded (no radar hardware in this system).

**Trade-off:** Core 4 will run at ~90% load with **5 RT processes** (high risk) but reserves 3 full A76 cores for future expansion.

**Critical Decision:** Disable dmonitoringmodeld to free NPU cores 1-2 for future fusion system.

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
| **selfdrived** | 4 (A76) ✅ | CTRL_HIGH (53) | selfdrived.py:538 |
| **card** | 4 (A76) ✅ | CTRL_HIGH (53) | card.py:310 |
| **plannerd** | 5 (A76) ❌ | CTRL_LOW (51) | plannerd.py:12 |
| **modeld** | 7 (A76) ❌ | 54 | modeld.py:204 |

**Finding:** Core 4 already has **3 processes** (controlsd, selfdrived, card). Adding plannerd + modeld = **5 total RT processes** on single core.

**Notes:**
- radard excluded (camera-only system, no radar hardware)
- dmonitoringmodeld will be disabled (driver monitoring not needed, NPU cores reserved for fusion)

### NPU Core Allocation (from modeld.py:107-108)

```python
self.vision_rknn_runner = RKNNRunner(str(VISION_RKNN_PATH), use_npu_cores="all", ...)
self.policy_rknn_runner = RKNNRunner(str(POLICY_RKNN_PATH), use_npu_cores="all", ...)
```

**Problem:** `use_npu_cores="all"` means legacy models can run on ANY NPU core (0,1,2), conflicting with future multi-camera NPU work on cores 1-2.

### Driver Monitoring (dmonitoringmodeld)

**Current:** Line 89 in process_config.py - enabled by default
**Location:** dmonitoringmodeld.py:167 uses `config_realtime_process(7, 5)`
**NPU Usage:** dmonitoringmodeld.py:78 uses `use_npu_cores="all"` - **CONFLICTS WITH PHASE 1 GOAL**

**Decision:** DISABLE dmonitoringmodeld completely
- Not needed for autonomous operation (driver monitoring optional)
- NPU cores 1-2 reserved for future multi-camera fusion system
- Cannot afford NPU contention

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
│  • modeld      → RT priority 54 (~40% CPU) [highest]      │
│  • controlsd   → RT priority 53 (~25% CPU)                │
│  • selfdrived  → RT priority 53 (~5% CPU)                 │
│  • card        → RT priority 53 (~5% CPU)                 │
│  • plannerd    → RT priority 51 (~15% CPU) [lowest]      │
│  • TOTAL LOAD: ~90% ⚠️ HIGH (5 RT processes)              │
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

### Change 4: Disable dmonitoringmodeld

**File:** `/home/vcar/nagaspilot/system/manager/process_config.py`

**Line 89:**
```python
# BEFORE:
PythonProcess("dmonitoringmodeld", "selfdrive.modeld.dmonitoringmodeld", driverview, enabled=(WEBCAM or not PC) and not os.getenv("LITE")),

# AFTER:
# PHASE 1: Disable driver monitoring - NPU cores 1-2 reserved for fusion system
PythonProcess("dmonitoringmodeld", "selfdrive.modeld.dmonitoringmodeld", driverview, enabled=False),
```

**Reason:** dmonitoringmodeld uses `use_npu_cores="all"`, which conflicts with reserving NPU cores 1-2 for future multi-camera work. Driver monitoring not essential for autonomous operation.

---

### Change 5: Verify controlsd/selfdrived/card (NO CHANGES NEEDED)

**Files:**
- `selfdrive/controls/controlsd.py:232` → Core 4 ✅
- `selfdrive/selfdrived/selfdrived.py:538` → Core 4 ✅
- `selfdrive/car/card.py:310` → Core 4 ✅

All already correctly pinned to Core 4. No changes required.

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
- [ ] **Change 4** (5 min): Disable dmonitoringmodeld (process_config.py:89)
- [ ] **Change 5** (5 min): Verify controlsd/selfdrived/card already on Core 4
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
# Check all 5 processes pinned to Core 4
ps aux | grep -E 'modeld|controlsd|plannerd|selfdrived|card' | awk '{print $2}' | while read pid; do
    echo "$(ps -p $pid -o comm=): $(taskset -cp $pid | awk '{print $NF}')"
done

# EXPECTED OUTPUT (5 processes):
# modeld: 4
# controlsd: 4
# plannerd: 4
# selfdrived: 4
# card: 4
```

### Test 3: Monitor Core 4 Load
```bash
# Monitor Core 4 CPU usage (should be 85-95%)
mpstat -P 4 1

# WARNING: 90% average with 5 RT processes - monitor for latency spikes
```

### Test 4: Verify RT Priorities
```bash
ps -eLo pid,class,rtprio,comm | grep -E 'modeld|controlsd|plannerd|selfdrived|card'

# EXPECTED (5 processes, priority order):
# xxxx FF 54 modeld       (highest priority - must never be blocked)
# yyyy FF 53 controlsd    (CTRL_HIGH)
# zzzz FF 53 selfdrived   (CTRL_HIGH)
# aaaa FF 53 card         (CTRL_HIGH)
# bbbb FF 51 plannerd     (CTRL_LOW - lowest priority)
```

### Test 5: Verify dmonitoringmodeld Disabled
```bash
# Check that dmonitoringmodeld is NOT running
ps aux | grep dmonitoringmodeld

# EXPECTED: No process found (should only see the grep itself)

# Verify NPU cores 1-2 are idle
watch -n 1 'cat /sys/kernel/debug/rknpu/load'
# EXPECTED:
# NPU Core 0: 90-95% (legacy vision + policy)
# NPU Core 1: 0%      (reserved for future)
# NPU Core 2: 0%      (reserved for future)
```

### Test 6: Functional Regression Test
```bash
# 10-minute test drive
# Compare metrics vs baseline:
# - modeld latency: ≤50ms (CRITICAL - may degrade on single NPU core)
# - controlsd latency: ≤10ms (watch for spikes due to 5 RT processes)
# - No frame drops
# - No control lag
```

---

## Risk Assessment

### Core 4 Saturation Risk (MEDIUM-HIGH)

**Load Breakdown (5 RT processes):**
- modeld: ~40% CPU (highest priority 54)
- controlsd: ~25% CPU (priority 53)
- selfdrived: ~5% CPU (priority 53)
- card: ~5% CPU (priority 53)
- plannerd: ~15% CPU (priority 51)
- **TOTAL: ~90%** ⚠️

**Additional Risk - Context Switching:**
- 5 RT processes on single core adds scheduling overhead
- Even if total CPU <90%, worst-case latency may spike
- SCHED_FIFO guarantees priority order but not zero overhead

**Mitigation:**
- RT priorities ensure critical processes preempt others
- Priority hierarchy: 54 (modeld) > 53 (controlsd/selfdrived/card) > 51 (plannerd)
- ~10% margin for bursts (tight but acceptable)

**Rollback Triggers:**
- Core 4 sustained >95% for >30 seconds
- controlsd latency >15ms (10ms + 50% margin)
- modeld frame drops >5%
- Any priority inversion detected

---

## Rollback Plan

```bash
# Immediate rollback if issues occur
git stash  # Save changes if needed
git checkout C3L  # Return to main branch
systemctl restart nagaspilot
```

**When to Rollback:**
1. Core 4 overload (>95% sustained for >30s)
2. Control latency spike (controlsd >15ms)
3. NPU inference failures or timeout
4. modeld latency >50ms (NPU single-core degradation)
5. System instability (crashes, hangs, watchdog resets)

---

## Success Criteria

✅ NPU Core 0 isolated (cores 1-2 at 0%)
✅ dmonitoringmodeld disabled and not running
✅ All 5 legacy processes on Core 4 (modeld, controlsd, selfdrived, card, plannerd)
✅ Cores 5-7 completely free (<5% load)
✅ Core 4 load 85-95% (acceptable with 5-10% margin)
✅ modeld latency ≤50ms (NPU single-core performance verified)
✅ controlsd latency ≤10ms (no priority inversion)
✅ 30-minute stable test drive with no crashes

---

## Files Modified

| File | Line(s) | Change |
|------|---------|--------|
| `selfdrive/modeld/modeld.py` | 107-108 | `use_npu_cores="all"` → `"0"` |
| `selfdrive/modeld/modeld.py` | 204 | `config_realtime_process(7, 54)` → `(4, 54)` |
| `selfdrive/controls/plannerd.py` | 12 | `config_realtime_process(5, ...)` → `(4, ...)` |
| `system/manager/process_config.py` | 89 | `enabled=(WEBCAM...)` → `enabled=False` |
| `selfdrive/controls/controlsd.py` | 232 | **NO CHANGE** (already Core 4) |
| `selfdrive/selfdrived/selfdrived.py` | 538 | **NO CHANGE** (already Core 4) |
| `selfdrive/car/card.py` | 310 | **NO CHANGE** (already Core 4) |

**Total:** 5 line changes across 3 files
- 4 changes (NPU pinning, CPU consolidation, dmonitor disable)
- 3 verifications (controlsd, selfdrived, card already correct)

---

## Next Steps After Phase 1

**Phase 2:** Implement camera pipeline (stereod + sided) on Core 5
**Phase 3:** Implement fusion system (fusiond) on Core 6
**Phase 4:** Implement PyQt5 UI + navigation on Core 7

---

**Document Status:** ⚠️ VALIDATION REQUIRED BEFORE IMPLEMENTATION
**Risk Accepted:** Core 4 at 90% load with 5 RT processes (10% margin)
**Camera-Only System:** No radar/driver monitoring (radard, dmonitoringmodeld excluded)

## ⚠️ CRITICAL PRE-IMPLEMENTATION VALIDATION

**MUST COMPLETE BEFORE MAKING ANY CODE CHANGES:**

### Validation 1: NPU Single-Core Performance (BLOCKER)
```bash
# Test if NPU Core 0 alone can maintain <50ms inference
# Modify modeld.py temporarily to use_npu_cores="0"
# Run for 5 minutes and measure:
# - Average inference time
# - P95 inference time
# - P99 inference time
# Expected: All values <50ms
# If >50ms: PHASE 1 BLOCKED - need alternative approach
```

### Validation 2: Current Core 4 Load Baseline
```bash
# Before making ANY changes, profile current Core 4 load
mpstat -P 4 1 300  # Monitor for 5 minutes during driving

# Record baseline:
# - Average load with 3 processes (controlsd, selfdrived, card)
# - Peak load during heavy traffic
# - If already >60%, adding 2 more processes = HIGH RISK
```

### Validation 3: RT Process Scheduling Overhead
```bash
# Measure controlsd latency with current 3 RT processes
# Compare to latency with 5 RT processes (after Phase 1)
# If latency increases >20%, context switching overhead too high
```

**Next Action:** Execute validation tests. DO NOT proceed to implementation until:
1. NPU single-core <50ms confirmed
2. Core 4 baseline measured and has >30% headroom
3. RT scheduling overhead quantified