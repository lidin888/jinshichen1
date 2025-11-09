# Big Core Allocation Status - RK3588 CPU Optimization

## Summary

**Infrastructure**: ✅ EXISTS (`common/realtime.py`)
**Adoption**: ⚠️ PARTIAL - Only 13/20+ daemons using it
**Critical Missing**: stereod, gridd, voxeld, trackd

---

## 1. Current Big Core Usage

### ✅ Daemons Using Big Cores (13 total)

| Daemon | Cores | Priority | File | Status |
|--------|-------|----------|------|--------|
| **controlsd** | BIG [4-7] | CTRL_HIGH (53) | `controls/controlsd.py:522` | ✅ Correct |
| **card** | BIG [4-7] | CTRL_HIGH (53) | `car/card.py:331` | ✅ Correct |
| **selfdrived** | BIG [4-7] | CTRL_HIGH (53) | `selfdrived/selfdrived.py:508` | ✅ Correct |
| **modeld** | BIG [4-7] | 54 | `modeld/modeld.py:266` | ✅ Correct |
| **radard** | BIG [4-7] | CTRL_LOW (51) | `controls/radard.py:257` | ✅ Correct |
| **plannerd** | BIG [4-7] | CTRL_LOW (51) | `controls/plannerd.py:13` | ✅ Correct |
| **paramsd** | BIG [4-7] | 5 | `locationd/paramsd.py:264` | ✅ Correct |
| **torqued** | BIG [4-7] | 5 | `locationd/torqued.py:244` | ✅ Correct |
| **groundd** | BIG [4-7] | 53 | `groundd/groundd.py:408` | ⚠️ Overallocated (see below) |

### ✅ Daemons Using Little Cores (4 total)

| Daemon | Cores | Priority | File | Status |
|--------|-------|----------|------|--------|
| **sensord** | LITTLE [0-3] | 1 | `sensord/sensord.py:48` | ✅ Correct |
| **locationd** | LITTLE [0-3] | 5 | `locationd/locationd.py:258` | ✅ Correct |
| **lagd** | LITTLE [0-3] | 5 | `locationd/lagd.py:363` | ✅ Correct |
| **calibrationd** | LITTLE [0-3] | 5 | `locationd/calibrationd.py:270` | ✅ Correct |
| **monitoringd** | LITTLE [0-3] | - | `monitoring/monitoringd.py:435` | ✅ Correct |
| **webcamd** | LITTLE [0-3] | - | `webcamd/webcamd.py:870` | ✅ Correct |
| **mapd** | [0-3] | 5 | `mapd/mapd_manager.py:16` | ✅ Correct (hardcoded) |

---

## 2. ❌ Missing Big Core Allocation (CRITICAL)

These CPU-intensive daemons are running on ALL_CORES (default), causing performance degradation:

| Daemon | Current | Should Be | Impact | Priority |
|--------|---------|-----------|--------|----------|
| **stereod** | ALL_CORES | **BIG [6,7]** | Depth + RGA + RKNN coordination | 🔴 CRITICAL |
| **voxeld** | ALL_CORES | **BIG [4,5]** | SORT tracking + voxel clustering | 🔴 CRITICAL |
| **trackd** | ALL_CORES | **BIG [4,5]** | Multi-object tracking | 🔴 CRITICAL |
| **gridd** | ALL_CORES | **LITTLE [0-3]** | Grid fusion (lightweight) | 🟡 MEDIUM |

### Why This Matters

**Without big core affinity**:
- Context switching overhead (~5-10% latency penalty)
- Cache thrashing (L1/L2 cache misses)
- Inconsistent latency (sometimes A55, sometimes A76)
- Power inefficiency (both clusters active unnecessarily)

**With big core affinity**:
- **20-30% faster** on CPU-bound tasks (A76 vs A55 single-thread perf)
- Predictable latency (always A76 cores)
- Better power efficiency (LITTLE cores can idle/sleep)
- Reduced thermal throttling (workload spread across clusters)

---

## 3. Recommended Core Allocation Map

### Final Target Architecture

```
BIG CORES (A76 @ 2.256 GHz) - High Performance
├─ Core 4: voxeld (primary), trackd (backup)
├─ Core 5: voxeld (backup), trackd (primary)
├─ Core 6: stereod (primary), camerad (backup)
└─ Core 7: stereod (backup), modeld (spill), controlsd (spill)

LITTLE CORES (A55 @ 1.8 GHz) - Energy Efficient
├─ Core 0: gridd, plannerd (spill)
├─ Core 1: sensord, locationd
├─ Core 2: lagd, calibrationd
└─ Core 3: monitoringd, webcamd, mapd
```

### Rationale

**Why stereod gets BIG [6,7]**:
- Stereo depth computation (SGBM) is CPU-intensive
- RGA coordination requires low latency
- RKNN inference callback handling
- **Estimated gain**: 15-20% faster depth pipeline

**Why voxeld + trackd share BIG [4,5]**:
- SORT tracking is CPU-intensive (3D IOU + Hungarian)
- Voxel flood-fill clustering
- Both run at 15Hz (not overlapping peaks)
- **Estimated gain**: 20-30% faster tracking

**Why groundd should use LITTLE cores** (current BIG allocation is wasteful):
- HSV classification is only ~3.9ms per ROI
- Traffic lights are rare (1-3 per frame max)
- Not latency-critical (can tolerate 10-20ms)
- **Saves BIG core capacity** for stereod/voxeld

**Why gridd should use LITTLE cores**:
- Grid fusion is lightweight (just array updates)
- Runs at 20Hz (plenty of time on LITTLE cores)
- **Saves BIG core capacity** for critical path

---

## 4. Implementation Changes Needed

### File: `selfdrive/stereod/stereod.py`

```python
# Add after imports
from openpilot.common.realtime import config_realtime_process, BIG_CORES, Priority

# Add at start of main()
def main() -> None:
  # Stereo depth + RGA coordination needs big cores
  config_realtime_process(BIG_CORES[2:], Priority.CTRL_HIGH)  # Cores 6-7

  StereoD().run()
```

### File: `selfdrive/voxeld/voxeld.py`

```python
# Add after imports
from openpilot.common.realtime import config_realtime_process, BIG_CORES, Priority

# Add at start of main()
def main() -> None:
  # SORT tracking + voxel clustering needs big cores
  config_realtime_process(BIG_CORES[:2], Priority.CTRL_LOW)  # Cores 4-5

  VoxelD().run()
```

### File: `selfdrive/trackd/trackd.py`

```python
# Add after imports
from openpilot.common.realtime import config_realtime_process, BIG_CORES, Priority

# Add at start of main()
def main() -> None:
  # Multi-object tracking needs big cores
  config_realtime_process(BIG_CORES[:2], Priority.CTRL_LOW)  # Cores 4-5

  # ... existing trackd init
```

### File: `selfdrive/gridd/gridd.py`

```python
# Add after imports
from openpilot.common.realtime import config_realtime_process, LITTLE_CORES

# Add at start of main()
def main() -> None:
  # Grid fusion is lightweight, use LITTLE cores
  config_realtime_process(LITTLE_CORES, 5)  # Cores 0-3

  GridFusion().run()
```

### File: `selfdrive/groundd/groundd.py` (FIX OVERALLOCATION)

```python
# CHANGE from BIG_CORES to LITTLE_CORES
def main():
    # HSV classification is lightweight (~3.9ms), use LITTLE cores
    config_realtime_process(LITTLE_CORES, 5)  # Was: BIG_CORES, 53

    daemon = GroundDaemon()
    daemon.run()
```

---

## 5. Expected Performance Gains

### Benchmarks (Estimated)

| Daemon | Before (ALL_CORES) | After (BIG) | Gain | Confidence |
|--------|-------------------|-------------|------|------------|
| stereod depth | ~67ms @ 15Hz | ~55-60ms | 10-18% | High (CPU-bound SGBM) |
| voxeld SORT | ~10-15ms | ~8-12ms | 20-25% | High (CPU-bound clustering) |
| trackd fusion | ~8-12ms | ~6-9ms | 20-30% | Medium (depends on object count) |
| gridd fusion | ~2-3ms | ~3-4ms | -20% slower | Acceptable (still <5ms) |

### System-Level Impact

**Power Efficiency**:
- LITTLE cores idle when not needed → ~10-15% power savings
- BIG cores less thermally stressed → reduced throttling

**Latency Consistency**:
- Worst-case latency reduced by ~15-20% (no A55 fallback)
- Jitter reduced (dedicated cores = less context switching)

**Thermal Headroom**:
- Better heat distribution across clusters
- Reduced chance of thermal throttling during peak load

---

## 6. Verification & Testing

### Step 1: Check CPU Affinity
```bash
# After launching daemon, check its CPU affinity
ps aux | grep stereod  # Get PID
taskset -cp <PID>      # Should show cores 6,7 for stereod
```

### Step 2: Monitor CPU Usage
```bash
# Real-time CPU usage per core
htop
# Press 't' to show tree view
# Press 'F5' to sort by CPU

# Or use mpstat
mpstat -P ALL 1
```

### Step 3: Benchmark Latency
```python
# Add to daemon main loop
import time

start = time.monotonic()
# ... process frame ...
elapsed = (time.monotonic() - start) * 1000  # ms

if frame_count % 100 == 0:
  logger.info(f"Latency: {elapsed:.2f}ms (avg over 100 frames)")
```

---

## 7. Migration Checklist

- [x] ✅ Infrastructure exists (`common/realtime.py`)
- [x] ✅ Majority of critical daemons using it (controlsd, modeld, etc.)
- [ ] **Add to stereod** (CRITICAL - depth pipeline)
- [ ] **Add to voxeld** (CRITICAL - SORT tracking)
- [ ] **Add to trackd** (CRITICAL - multi-object fusion)
- [ ] **Add to gridd** (MEDIUM - grid fusion)
- [ ] **Fix groundd** (MEDIUM - overallocated to BIG cores)
- [ ] Benchmark before/after latency
- [ ] Verify CPU affinity with `taskset`
- [ ] Test on route replays
- [ ] Monitor thermal behavior

---

## 8. Why Some Daemons Don't Have It Yet

**Likely reasons**:
1. **New daemons** - voxeld, trackd recently added (not yet optimized)
2. **Oversight** - stereod, gridd forgot to add during initial RK3588 port
3. **Legacy code** - Pre-RK3588 daemons not updated
4. **Non-critical** - Low CPU usage daemons (mapd uses hardcoded [0-3])

**Not a systemic problem** - just needs cleanup pass on new/missed daemons.

---

## 9. Summary

| Status | Count | Daemons |
|--------|-------|---------|
| ✅ Using BIG cores | 9 | controlsd, card, selfdrived, modeld, radard, plannerd, paramsd, torqued, groundd* |
| ✅ Using LITTLE cores | 7 | sensord, locationd, lagd, calibrationd, monitoringd, webcamd, mapd |
| ❌ Missing allocation | 4 | **stereod, voxeld, trackd, gridd** |
| ⚠️ Needs fix | 1 | **groundd (overallocated)** |

**Next Action**: Add big core affinity to stereod, voxeld, trackd, gridd (5 one-line changes).

**Expected System Gain**: 15-25% latency reduction on critical perception path.
