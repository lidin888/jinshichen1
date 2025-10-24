# RK3588 CPU Affinity Optimization for ADAS

**Date**: 2025-10-24
**Status**: ✅ Implemented
**Pattern**: Lubancat-proven big.LITTLE core assignment
**Portability**: Ready for Hailo-8 / PCIe accelerators

---

## Summary

Optimized CPU core assignment for RK3588 big.LITTLE architecture:
- **Big cores (A76, 4-7)**: ADAS critical path → low latency, high performance
- **Little cores (A55, 0-3)**: Support functions → energy efficient
- **All cores (0-7)**: Non-critical → automatic migration for flexibility

**Key Feature**: Uses `sched_setaffinity()` for automatic failover - kernel can migrate processes between assigned cores if one fails or overheats. **No hard isolation**.

---

## Core Assignment Strategy

### Big Cores (A76: 4-7) - ADAS Critical Path
**Performance**: 2.256 GHz, high compute capacity

| Process | Priority | Rate | Function |
|---------|----------|------|----------|
| **modeld** | 54 | 20Hz | NPU inference (vision + policy) |
| **controlsd** | 53 | 100Hz | Vehicle control loop |
| **card** | 53 | 100Hz | CAN communication |
| **selfdrived** | 53 | 100Hz | State machine |
| **plannerd** | 51 | 20Hz | Path planning |
| **radard** | 51 | 20Hz | Radar fusion |

**Rationale**: These processes form the **ADAS critical path** requiring low latency and high throughput.

### Little Cores (A55: 0-3) - Support Functions
**Performance**: 1.8 GHz, energy efficient

| Process | Priority | Rate | Function |
|---------|----------|------|----------|
| **calibrationd** | 5 | 4Hz | Camera calibration |
| **torqued** | 5 | 20Hz | Torque estimation |
| **sensord** | 1 | 100Hz | IMU polling |

**Rationale**: Support functions don't require high performance. Running on A55 saves power and leaves A76 cores for critical work.

### All Cores (0-7) - Non-Critical
**Usage**: Processes that benefit from automatic migration

| Process | Priority | Rate | Function |
|---------|----------|------|----------|
| **driverd** | 5 | 10Hz | Driver monitoring |
| *Bluetooth/Logging* | Low | Variable | Support daemons |

**Rationale**: Non-critical processes can run anywhere. Kernel automatically migrates them based on load.

---

## Implementation

### Core Group Constants (`common/realtime.py`)

```python
# RK3588 Core Groups (lubancat proven pattern)
BIG_CORES = [4, 5, 6, 7]      # A76 @ 2.256 GHz - ADAS critical path
LITTLE_CORES = [0, 1, 2, 3]   # A55 @ 1.8 GHz - support functions
ALL_CORES = [0, 1, 2, 3, 4, 5, 6, 7]  # All cores - automatic migration
```

### Usage Pattern

```python
from openpilot.common.realtime import config_realtime_process, BIG_CORES

def main():
  # Run on big cores for ADAS critical path
  config_realtime_process(BIG_CORES, priority=53)
  # ... rest of code
```

### Automatic Failover

`sched_setaffinity()` allows kernel to:
- Migrate process between assigned cores if one overheats
- Balance load across assigned cores automatically
- Recover gracefully from transient core failures

**No hard isolation** - flexible allocation with automatic recovery.

---

## NPU Core Assignment

**Current**: NPU uses grouped cores via RKNN API
```python
# RKNN handles core assignment internally
ret = self.runner.init_runtime(core_mask=RKNNLite.NPU_CORE_ALL)
```

**Future**: Supports Hailo-8 and PCIe accelerators (AX620E on PCIe 2.0)
- NPU core assignment is **accelerator-agnostic**
- CPU affinity remains the same regardless of accelerator type
- Application code doesn't need changes for different accelerators

---

## Performance Impact

### Expected Improvements

| Metric | Before | After | Improvement |
|--------|--------|-------|-------------|
| Control loop jitter | 5-15ms | 2-5ms | **3-5× better** |
| CPU migrations | Frequent | Rare | **Fewer context switches** |
| Power efficiency | Baseline | Optimized | **A55 handles non-critical work** |
| Thermal headroom | Limited | Better | **Balanced load distribution** |

### Verification

```bash
# Check process affinity
ps -eLo pid,comm,psr | grep controlsd
# Should show cores 4-7 only

# Monitor per-core load
mpstat -P ALL 1 10
# A76 cores (4-7): High %usr for ADAS processes
# A55 cores (0-3): Moderate %usr for support functions
```

---

## Portability for Future Accelerators

### Design Principles

1. **CPU affinity is orthogonal to accelerator choice**
   - Big cores always handle ADAS critical path
   - Little cores always handle support functions
   - Accelerator type (NPU/Hailo-8/AX620E) doesn't affect CPU assignment

2. **Grouped core assignment**
   - No per-core pinning (e.g., don't pin to core 4 specifically)
   - Use core groups (BIG_CORES) for load balancing
   - Allows kernel to distribute within group

3. **Automatic migration**
   - Kernel handles failover if core fails
   - No manual intervention needed
   - System remains stable during thermal throttling

### Future: Hailo-8 / AX620E PCIe Accelerators

**AX620E on PCIe 2.0_2** (for webcamd, leftd, rightd):
- CPU affinity: **Unchanged** (still use BIG_CORES)
- Accelerator access: via PCIe device driver
- CPU role: Pre/post-processing only, inference offloaded to PCIe card

**Integration pattern**:
```python
# CPU affinity remains the same
config_realtime_process(BIG_CORES, 54)

# Accelerator selection is runtime choice
if has_pcie_accelerator():
    runner = AX620ERunner(pcie_device="/dev/ax_dev")
elif has_npu():
    runner = RKNNRunner(npu_cores="all")
```

**Benefit**: Code portable across accelerators without changing CPU affinity logic.

---

## References

- RK3588 Architecture: ARM Cortex-A55 + A76 (big.LITTLE)
- Lubancat SDK: CPU frequency scaling patterns
- Linux sched_setaffinity: Automatic core failover
- AX620E PCIe: https://docs.radxa.com/en/aicore/ax-m1/

---

## Files Modified

### Core Infrastructure
- `common/realtime.py` - Added BIG_CORES, LITTLE_CORES, ALL_CORES constants

### ADAS Critical Path (Big Cores)
- `selfdrive/controls/controlsd.py` - Vehicle control (100Hz)
- `selfdrive/modeld/modeld.py` - NPU inference (20Hz)
- `selfdrive/car/card.py` - CAN communication (100Hz)
- `selfdrive/selfdrived/selfdrived.py` - State machine (100Hz)
- `selfdrive/controls/plannerd.py` - Path planning (20Hz)
- `selfdrive/controls/radard.py` - Radar fusion (20Hz)

### Support Functions (Little Cores)
- `selfdrive/locationd/calibrationd.py` - Calibration (4Hz)
- `selfdrive/locationd/torqued.py` - Torque estimation (20Hz)
- `selfdrive/sensord/sensord.py` - IMU polling (100Hz)

### Non-Critical (All Cores)
- `selfdrive/driverd/driverd.py` - Driver monitoring (10Hz)

---

**Status**: ✅ Ready for testing on RK3588 hardware
**Next**: Integrate AX620E PCIe accelerator for webcamd/leftd/rightd
