# EP LQR Controller - Dragonpilot Upgrade Plan

**Status**: Planning
**Date**: 2025-11-09
**Goal**: Upgrade EP LQR to match dragonpilot's robustness while keeping angle-based architecture

---

## Current State: EP LQR vs Dragonpilot LQR

### EP LQR (Current)
- **Control space**: Steering angle
- **State estimation**: Direct error calculation (no observer)
- **Gains**: Scalar per brand (Toyota: -0.9, Honda: -0.85, GM: -0.75)
- **Anti-windup**: Simple clipping (-2.0 to +2.0)
- **Saturation**: Binary consecutive count
- **Code size**: 379 lines (with monitoring)

### Dragonpilot LQR (Reference)
- **Control space**: Steering torque
- **State estimation**: Kalman observer (x_hat = A·x_hat + B·torque + L·error)
- **Gains**: Matrix-based (K, L from CarParams)
- **Anti-windup**: Conditional integration (only when error/control aligned)
- **Saturation**: Gradual accumulation (0-1 smooth count)
- **Code size**: 97 lines (pure controller)

---

## What's INCOMPATIBLE with Angle-Based Control

These dragonpilot features rely on torque control and CANNOT be adopted:

### 1. Torque Scaling
```python
# Dragonpilot (/tmp/dragon_lqr.py:50)
torque_scale = (0.45 + CS.vEgo / 60.0)**2
```
**Why incompatible**: Models actuator dynamics in torque space
**EP alternative**: Speed-dependent authority scaling (already implemented)

### 2. Torque-Based Observer Input
```python
# Dragonpilot (/tmp/dragon_lqr.py:61)
self.x_hat = self.A.dot(self.x_hat) + self.B.dot(CS.steeringTorqueEps / torque_scale) + self.L.dot(e)
```
**Why incompatible**: B matrix maps torque→state, needs EPS torque sensor
**EP alternative**: Angle-only observer (if implementing observer)

### 3. Torque-Space Output
```python
# Dragonpilot (/tmp/dragon_lqr.py:71-72)
u_lqr = float(self.angle_steers_des / self.dc_gain - self.K.dot(self.x_hat))
lqr_output = torque_scale * u_lqr / self.scale
```
**Why incompatible**: Output is steering torque command
**EP keeps**: Angle output for angle-based lateral control

---

## What's WORTH ADOPTING

These dragonpilot features are angle-compatible and improve robustness:

### 1. ✅ Gradual Saturation Tracking

**Current EP** (`eop_lqr_controller.py:198-223`):
```python
# Binary consecutive count
if saturated and CS.vEgo > 5.0:
    self.consecutive_saturations += 1
else:
    self.consecutive_saturations = 0
```

**Dragonpilot** (`/tmp/dragon_lqr.py:34-44`):
```python
# Smooth accumulation/decay
if saturated and check_saturation:
    self.sat_count += self.sat_count_rate  # +DT_CTRL
else:
    self.sat_count -= self.sat_count_rate  # -DT_CTRL

self.sat_count = clip(self.sat_count, 0.0, 1.0)
return self.sat_count > self.sat_limit
```

**Why better**:
- Gradual decay prevents false alarms from single-frame saturation spikes
- Smooth 0-1 range easier to tune (sat_limit threshold)
- Less sensitive to noise

**Implementation plan**:
- Replace `consecutive_saturations` (int) with `sat_count` (float 0-1)
- Add `sat_count_rate = 1.0 * DT_CTRL` (0.01/frame)
- Use `sat_limit` from params (default 1.0 = 100 frames)

---

### 2. ✅ Proper Anti-Windup Integrator

**Current EP** (`eop_lqr_controller.py:149-151`):
```python
# Simple clipping
self.integral_error += self.lateral_error * DT_CTRL
self.integral_error = np.clip(self.integral_error, -self.max_integral, self.max_integral)
```

**Dragonpilot** (`/tmp/dragon_lqr.py:74-84`):
```python
# Conditional integration
if CS.steeringPressed:
    self.i_lqr -= self.i_unwind_rate * float(np.sign(self.i_lqr))
else:
    error = self.angle_steers_des - angle_steers_k
    i = self.i_lqr + self.ki * self.i_rate * error
    control = lqr_output + i

    # Only integrate if error and available authority are aligned
    if (error >= 0 and (control <= steers_max or i < 0.0)) or \
       (error <= 0 and (control >= -steers_max or i > 0.0)):
        self.i_lqr = i
```

**Why better**:
- **Unwind on override**: Actively decays integral when user steers
- **Conditional integration**: Only accumulates when control has headroom
- **Prevents windup**: Won't integrate if already saturated in error direction

**Implementation plan**:
- Add `i_unwind_rate = 0.3 * DT_CTRL`
- Add `i_rate = 1.0 * DT_CTRL`
- Check `CS.steeringPressed` for unwind
- Add saturation-aware integration logic

---

### 3. ⚠️ Angle-Based State Observer (OPTIONAL)

**Dragonpilot observer** (torque-based):
```python
# State: [lateral_position, heading_rate]
x_hat = A·x_hat + B·(torque_input) + L·(measured_angle - estimated_angle)
```

**Angle-based adaptation**:
```python
# No torque input, angle-only dynamics
x_hat = A·x_hat + L·(measured_angle - estimated_angle)

# Simpler A matrix (no torque influence)
A = [[1, DT_CTRL],     # position += heading_rate * dt
     [0, decay]]       # heading_rate *= decay
```

**Why optional**:
- Adds complexity (state estimation)
- Requires tuning A, L matrices
- Current direct errors work reasonably well

**Decision**: Defer observer to future work, focus on anti-windup + saturation first

---

### 4. ⚠️ Matrix-Based Gains (OPTIONAL)

**Current**: Scalar gains per brand
```python
Toyota:  Ky=-0.9,  Kψ=-0.45, Kint=-0.3
Honda:   Ky=-0.85, Kψ=-0.4,  Kint=-0.35
```

**Dragonpilot**: Matrix K from CarParams
```python
K = [-110.73572306, 451.22718255]  # RAV4 tuning
```

**Why optional**:
- Current scalar approach is simpler and works
- Matrix K only meaningful with state observer
- Would need per-vehicle tuning (lots of work)

**Decision**: Keep scalar gains, revisit if observer is added

---

## Implementation Plan

### Phase 1: Gradual Saturation Tracking ✅ COMPLETE
**File**: `selfdrive/controls/lib/eop_lqr_controller.py`
**Changes**:
1. ✅ Added `sat_count` (float 0-1) and `sat_count_rate = 1.0 * DT_CTRL`
2. ✅ Added `sat_limit` from CP.steerLimitTimer (default 1.0)
3. ✅ Updated `check_saturation()` with dragonpilot accumulation/decay logic
4. ✅ Updated `health_check()` to use `sat_count` instead of consecutive count
5. ✅ Kept legacy `consecutive_saturations` for compatibility

**Lines changed**: 43-50 (init), 202-262 (check_saturation), 264-269 (health_check)

---

### Phase 2: Proper Anti-Windup Integrator ✅ COMPLETE
**File**: `selfdrive/controls/lib/eop_lqr_controller.py`
**Changes**:
1. ✅ Added `i_unwind_rate = 0.3 * DT_CTRL` and `i_rate = 1.0 * DT_CTRL`
2. ✅ Implemented active unwind on `CS.steeringPressed`
3. ✅ Implemented conditional integration (only when headroom available)
4. ✅ Check saturation direction before integrating
5. ✅ Kept absolute limit clipping as safety backup

**Lines changed**: 48-50 (init), 157-179 (update_state anti-windup)

**Implementation details**:
- Unwinds integral at 0.003/frame when user steers
- Only integrates if control output has headroom in error direction
- Prevents windup when already saturated

---

### Phase 3: Testing ⏳ IN PROGRESS
**Tests**:
1. Unit test: Verify saturation tracking accumulates/decays smoothly
2. Unit test: Verify integrator unwinds on override
3. Unit test: Verify no integration when saturated
4. Integration test: Route replay with known saturation scenarios

**Files**:
- `selfdrive/controls/lib/tests/test_ep_lqr_controller.py` (create next)
- Use existing route logs for validation

---

## Success Criteria

### Gradual Saturation
- [ ] `sat_count` smoothly accumulates from 0 to 1.0 over 100 frames (1 second)
- [ ] `sat_count` smoothly decays back to 0 when saturation clears
- [ ] No false alarms from single-frame saturation spikes

### Anti-Windup
- [ ] Integral actively decays when `steeringPressed = True`
- [ ] No integration when control saturated in error direction
- [ ] Faster recovery from saturation vs current clipping approach

### Overall
- [ ] No regression in lane centering performance
- [ ] Reduced saturation warnings in normal driving
- [ ] Cleaner integral behavior during limit cycles

---

## References

- Dragonpilot LQR: `/tmp/dragon_lqr.py` (97 lines)
- Stock openpilot LQR: openpilot v0.7.2 `selfdrive/controls/lib/latcontrol_lqr.py`
- EP LQR current: `selfdrive/controls/lib/eop_lqr_controller.py:20-379`
- Dragonpilot commit: fc73a3b5 (2019-07-26)

---

## Decision Log

**2025-11-09**: Decided to adopt gradual saturation + anti-windup, defer observer
**Rationale**: Keep angle-based simplicity, improve robustness where it matters
**Deferred**: State observer (complex), matrix gains (needs observer first)
