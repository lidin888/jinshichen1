# Phase 5 - Parallel Testing Guide

**Status:** Ready to test
**Duration:** 2 days
**Date:** 2025-09-30

---

## 🎯 GOAL

Run C++ UI and PyQt5 UI side-by-side to validate:
- Feature parity
- Performance comparison
- Stability
- Resource usage

---

## ⚙️ SETUP

### Both UIs Enabled

**File:** `system/manager/process_config.py`

```python
# C++ UI (keep running)
NativeProcess("ui", "selfdrive/ui", ["./ui"], always_run, watchdog_max_dt=5)

# PyQt5 UI (parallel testing)
PythonProcess("pyqt5_ui", "selfdrive.ui.pyqt5.main", always_run,
              enabled=True,  # ← Enabled for Phase 5
              watchdog_max_dt=5)
```

### Start Both UIs

```bash
# Restart manager to pick up config changes
sudo systemctl restart comma

# Wait for startup
sleep 10

# Verify both running
ps aux | grep "selfdrive/ui/ui"  # C++ UI
ps aux | grep "pyqt5_ui"         # PyQt5 UI
```

---

## 📊 PERFORMANCE MONITORING

### Automated Monitor

```bash
cd /home/vcar/nagaspilot
./selfdrive/ui/pyqt5/monitor_performance.sh
```

**Monitors:**
- CPU usage (both UIs)
- Memory usage (both UIs)
- Thermal temperature
- Updates every 5 seconds
- Logs to `/tmp/pyqt5_performance_*.log`

### Manual Checks

```bash
# CPU usage
top -p $(pgrep -f "pyqt5_ui") -p $(pgrep -f "selfdrive/ui/ui")

# Memory usage
ps aux | grep -E "pyqt5_ui|selfdrive/ui/ui" | awk '{print $4, $6, $11}'

# Thermal
watch -n 1 'cat /sys/class/thermal/thermal_zone0/temp'
```

---

## ✅ ACCEPTANCE CRITERIA

### Performance Targets

| Metric | PyQt5 Target | PyQt5 Acceptable | C++ Baseline |
|--------|--------------|------------------|--------------|
| **CPU** | <20% | <25% | ~12% |
| **Memory** | <110 MB | <130 MB | ~70 MB |
| **Thermal** | <70°C | <75°C | ~60°C |
| **FPS** | 30 Hz | 20 Hz | 20 Hz |

### Feature Parity Checklist

**Camera Display:**
- [ ] Road camera displays at 15+ FPS
- [ ] No tearing or artifacts
- [ ] Frame latency <50ms

**Model Overlay:**
- [ ] Lane lines visible
- [ ] Path displays correctly
- [ ] Lead car indicator shows when present
- [ ] Visual accuracy matches C++ UI roughly

**Corner Cameras (NEW FEATURE):**
- [ ] Left blinker → rear-left camera in top-left
- [ ] Right blinker → rear-right camera in top-right
- [ ] Overlays hide when blinker off
- [ ] 10-15 FPS acceptable for rear cameras

**HUD Elements:**
- [ ] Speed displays correctly (matches C++ UI)
- [ ] Cruise control status shows
- [ ] Alerts display (if triggered)
- [ ] Text readable

**Stability:**
- [ ] No crashes after 30 minutes
- [ ] No memory leaks (RSS stable)
- [ ] Handles camera disconnect gracefully
- [ ] Handles rapid state changes (engage/disengage)

---

## 🧪 TEST PROCEDURES

### Test 1: Startup Test (5 minutes)

```bash
# 1. Restart manager
sudo systemctl restart comma

# 2. Check both UIs start
sleep 10
ps aux | grep -E "ui|pyqt5"

# 3. Check for errors
journalctl -u comma --since "5 minutes ago" | grep -i error

# Expected: Both UIs running, no errors
```

### Test 2: Performance Test (30 minutes)

```bash
# 1. Start monitoring
./selfdrive/ui/pyqt5/monitor_performance.sh

# 2. Let run for 30 minutes
# 3. Check log file for trends

# Expected:
# - CPU stable (not climbing)
# - Memory stable (no leaks)
# - Thermal <75°C
```

### Test 3: Feature Test (15 minutes)

**Visual Comparison:**
1. Compare C++ UI and PyQt5 UI displays
2. Check lane lines match
3. Verify speed matches
4. Test blinkers trigger rear cameras

**Expected:**
- PyQt5 shows all features
- Rear cameras work (new feature)
- Visual accuracy acceptable

### Test 4: Stress Test (1 hour)

```bash
# 1. Start monitoring
./selfdrive/ui/pyqt5/monitor_performance.sh

# 2. Drive for 1 hour (or simulate)
# 3. Trigger various scenarios:
#    - Lane changes (blinkers)
#    - Speed changes
#    - Engage/disengage cruise
#    - Hard braking (alerts)

# Expected:
# - No crashes
# - No memory leaks
# - Performance stable
```

---

## 🚨 KNOWN ISSUES & MITIGATIONS

| Issue | Likelihood | Impact | Mitigation |
|-------|------------|--------|------------|
| High CPU usage | Medium | Medium | Reduce update rate to 20 Hz |
| Memory leak | Low | High | Check EGL cleanup |
| Frame drops | Medium | Low | Acceptable for Phase 5 |
| Thermal throttle | Low | Medium | Monitor temps, reduce FPS if needed |
| PyQt5 crash | Low | High | C++ UI still runs (fallback) |

---

## 📈 RESULTS TRACKING

### Performance Log Analysis

```bash
# Analyze log file
LOG_FILE="/tmp/pyqt5_performance_*.log"

# Average CPU
awk -F',' '{sum+=$2; count++} END {print "Avg CPU:", sum/count "%"}' $LOG_FILE

# Max memory
awk -F',' '{if($3>max) max=$3} END {print "Max Mem:", max "MB"}' $LOG_FILE

# Max thermal
awk -F',' '{if($6>max) max=$6} END {print "Max Temp:", max "°C"}' $LOG_FILE
```

### Document Results

**File:** `porting/PHASE5_RESULTS.md`

```markdown
# Phase 5 Test Results

**Date:** YYYY-MM-DD
**Duration:** X hours
**Environment:** RK3588, 1024x600 display

## Performance Metrics

| Metric | PyQt5 | C++ UI | Target | Pass? |
|--------|-------|--------|--------|-------|
| CPU Avg | X% | Y% | <20% | ✅/❌ |
| CPU Peak | X% | Y% | <25% | ✅/❌ |
| Memory | XMB | YMB | <110MB | ✅/❌ |
| Thermal | X°C | Y°C | <70°C | ✅/❌ |

## Feature Parity

- [x] Camera displays
- [x] Model overlay
- [x] Corner cameras (new)
- [x] HUD elements
- [x] Stability (1hr)

## Issues Found

1. Issue description
   - Severity: High/Medium/Low
   - Workaround: ...

## Decision

- [ ] Ready for Phase 6 (cutover to PyQt5)
- [ ] Needs optimization (Phase 7 first)
- [ ] Not ready (needs fixes)
```

---

## 🔄 ROLLBACK PROCEDURE

If PyQt5 UI has critical issues:

```bash
# Disable PyQt5 UI in process config
# Edit system/manager/process_config.py:
#   enabled=False  # for pyqt5_ui

# Restart
sudo systemctl restart comma

# Verify only C++ UI running
ps aux | grep ui
```

---

## ✅ PHASE 5 COMPLETE WHEN:

- [ ] Both UIs run for 1+ hour without crashes
- [ ] Performance within acceptable range
- [ ] Feature parity validated
- [ ] Results documented
- [ ] Decision made: proceed to Phase 6 or optimize first

---

**Next Phase:**
- **If Pass:** Phase 6 - Cutover (disable C++ UI, enable PyQt5)
- **If Needs Work:** Phase 7 - Optimization (then Phase 6)
