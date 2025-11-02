# NagasPilot DEC & RED Integration Guide

## Overview

This guide shows how to integrate `np_dec_controller` and `np_red_controller` into `controlsd.py` with support for all product variants.

## Product Lineup Support

All products use the same codebase with graceful degradation:

| Product | Hardware | DEC Behavior | RED Behavior |
|---------|----------|--------------|--------------|
| **EnhancedOpenpilot2 (EOP2) SE** | modeld only (RK3588) | Radar + modeld trajectory | modeld road edges only |
| **EnhancedOpenpilot2 (EOP2)** | modeld + stereod (RK3588) | Radar + stereo lead fusion | modeld road edges only |
| **EnhancedOpenpilot Pro** | modeld + stereod + leftd + rightd (RK3588) | Stereo lead priority | modeld road edges only |
| **EnhancedOpenpilot ProMax** | TBD (future product) | Full feature support | Full feature support |

**Key Design:** DEC and RED work with ANY product - they gracefully fall back to radar/modeld when stereo is unavailable.

---

## Integration Steps

### 1. Import Controllers

Add to `selfdrive/controls/controlsd.py`:

```python
# NagasPilot Controllers
from openpilot.nagaspilot.selfdrive.controls.lib.np_dec_controller import NpDECController
from openpilot.nagaspilot.selfdrive.controls.lib.np_red_controller import NpREDController
```

### 2. Initialize in Controls Class

```python
class Controls:
  def __init__(self, CI=None):
    # ... existing init code ...

    # Get car params and MPC
    self.CP = CI.CP if CI is not None else get_car(CI.logcan, CI.sendcan).CP
    self.mpc = self.LoC.mpc  # Assuming you have access to long controller's MPC

    # Initialize NagasPilot controllers
    self.np_dec = NpDECController(self.CP, self.mpc)
    self.np_red = NpREDController()

    # ... rest of init code ...
```

### 3. Update DEC in Main Loop

```python
def state_control(self, CS):
  # ... existing control code ...

  # Update DEC (works with all variants - auto-detects stereo availability)
  if self.np_dec.is_enabled():
    self.np_dec.update(self.sm)

    # Get DEC mode decision
    dec_mode = self.np_dec.mode()  # 'acc' or 'blended'

    # Use DEC mode to influence experimental mode activation
    # (This is where you'd integrate with your existing experimental mode logic)
    if dec_mode == 'blended':
      # Activate experimental/blended mode
      self.events.add(EventName.experimentalModeActive)
    else:
      # Use traditional ACC mode
      pass
```

### 4. Update RED for Lane Changes

```python
def update_desires(self, CS, CP):
  # ... existing desire update code ...

  # Update RED with model outputs
  if self.np_red.is_enabled():
    # Get model outputs
    md = self.sm['modelV2']
    road_edge_stds = md.roadEdgeStds  # [left, right]
    lane_line_probs = md.laneLineProbs  # [LL, L, R, RR]

    # Update RED
    self.np_red.update(road_edge_stds, lane_line_probs)

    # Get edge detection states
    left_edge = self.np_red.get_left_edge_detected()
    right_edge = self.np_red.get_right_edge_detected()

    # Block lane changes near road edges
    if left_edge and CS.leftBlinker:
      # Prevent left lane change - road edge detected
      self.events.add(EventName.roadEdgeLeft)
      # Cancel lane change desire

    if right_edge and CS.rightBlinker:
      # Prevent right lane change - road edge detected
      self.events.add(EventName.roadEdgeRight)
      # Cancel lane change desire
```

---

## Parameter Management

### Add Parameters to `common/params.py`

Add to params declarations:

```python
# NagasPilot DEC & RED Parameters
Params().put_bool("NpDECEnabled", False)  # Default: disabled
Params().put_bool("NpREDEnabled", False)  # Default: disabled
```

### Enable/Disable via UI or Params

```bash
# Enable DEC
params set NpDECEnabled 1

# Enable RED
params set NpREDEnabled 1

# Disable DEC
params set NpDECEnabled 0

# Disable RED
params set NpREDEnabled 0
```

---

## Graceful Degradation (Multi-Variant Support)

### DEC Stereo Detection Logic

DEC automatically detects stereo availability:

```python
# Inside NpDECController._update_stereo_lead()

stereo_objects = sm['stereoObjects']

if not stereo_objects.valid or len(stereo_objects.objects) == 0:
    # Variant 1: Single camera (no stereo)
    # Automatically falls back to radar-only lead detection
    self._stereo_lead_available = False
else:
    # Variant 2/3: Stereo available
    # Use stereo lead detection (higher priority)
    self._stereo_lead_available = True
```

**No code changes needed** - DEC automatically adapts to hardware!

### RED Model Output Compatibility

RED uses standard `modelV2` outputs available on ALL variants:

```python
# These outputs exist on ALL variants (single/stereo/multi-camera)
road_edge_stds = md.roadEdgeStds  # Always available from modeld
lane_line_probs = md.laneLineProbs  # Always available from modeld
```

**No variant-specific code needed** - RED works universally!

---

## Complete Integration Example

```python
# selfdrive/controls/controlsd.py

from openpilot.nagaspilot.selfdrive.controls.lib.np_dec_controller import NpDECController
from openpilot.nagaspilot.selfdrive.controls.lib.np_red_controller import NpREDController

class Controls:
  def __init__(self, CI=None):
    # ... existing init ...

    # Initialize NagasPilot controllers
    self.np_dec = NpDECController(self.CP, self.LoC.mpc)
    self.np_red = NpREDController()

  def state_control(self, CS):
    # ... existing control code ...

    # ============================================
    # NP-DEC: Dynamic Experimental Controller
    # ============================================
    if self.np_dec.is_enabled():
      self.np_dec.update(self.sm)
      dec_mode = self.np_dec.mode()
      dec_urgency = self.np_dec.get_urgency()

      # Use DEC decision for experimental mode
      # (Adapt this to your existing logic)
      experimental_mode_override = (dec_mode == 'blended')

    # ============================================
    # NP-RED: Road Edge Detection
    # ============================================
    if self.np_red.is_enabled():
      md = self.sm['modelV2']
      self.np_red.update(md.roadEdgeStds, md.laneLineProbs)

      # Block unsafe lane changes
      if self.np_red.get_left_edge_detected() and CS.leftBlinker:
        self.events.add(EventName.roadEdgeLeft)
      if self.np_red.get_right_edge_detected() and CS.rightBlinker:
        self.events.add(EventName.roadEdgeRight)

    # ... rest of control code ...
```

---

## Testing Across Products

### EOP2 SE: Single Camera (modeld only)

```bash
# Expected behavior:
# - DEC uses radar lead detection only
# - RED uses modeld road edges
# - Both work normally

# Test:
./test_controlsd.py --product eop2_se
```

### EOP2: Stereo (modeld + stereod)

```bash
# Expected behavior:
# - DEC uses stereo lead (priority) + radar fallback
# - RED uses modeld road edges
# - Improved lead detection accuracy

# Test:
./test_controlsd.py --product eop2
```

### EOP Pro: Multi-Camera (modeld + stereod + leftd + rightd)

```bash
# Expected behavior:
# - DEC uses stereo lead (priority) + radar fallback
# - RED uses modeld road edges
# - leftd/rightd don't affect DEC/RED (they're for SOC/other features)

# Test:
./test_controlsd.py --product eop_pro
```

### EOP ProMax: Future Product (TBD)

```bash
# Will be tested when product is defined
# Test:
./test_controlsd.py --product eop_promax
```

---

## Enable/Disable Pattern

### Runtime Enable/Disable

```python
# Enable DEC at runtime
controls.np_dec.set_enabled(True)

# Disable DEC at runtime
controls.np_dec.set_enabled(False)

# Enable RED at runtime
controls.np_red.set_enabled(True)

# Disable RED at runtime
controls.np_red.set_enabled(False)
```

### Check Enable State

```python
# Check if DEC is enabled
if controls.np_dec.is_enabled():
    print(f"DEC Mode: {controls.np_dec.mode()}")
    print(f"DEC Urgency: {controls.np_dec.get_urgency()}")

# Check if RED is enabled
if controls.np_red.is_enabled():
    print(f"Left Edge: {controls.np_red.get_left_edge_detected()}")
    print(f"Right Edge: {controls.np_red.get_right_edge_detected()}")
```

---

## Debug Logging

Add debug logging for development:

```python
# In controlsd.py
if self.np_dec.is_enabled():
    self.np_dec.update(self.sm)

    # Debug logging
    cloudlog.debug(f"DEC: mode={self.np_dec.mode()}, "
                   f"urgency={self.np_dec.get_urgency():.2f}, "
                   f"stereo_lead={self.np_dec._stereo_lead_available}")

if self.np_red.is_enabled():
    self.np_red.update(md.roadEdgeStds, md.laneLineProbs)

    # Debug logging
    cloudlog.debug(f"RED: left={self.np_red.get_left_edge_detected()}, "
                   f"right={self.np_red.get_right_edge_detected()}")
```

---

## Event Names for UI Alerts

Add to `selfdrive/controls/lib/events.py`:

```python
class EventName:
    # ... existing events ...

    # NagasPilot DEC events
    experimentalModeActive = "experimentalModeActive"

    # NagasPilot RED events
    roadEdgeLeft = "roadEdgeLeft"
    roadEdgeRight = "roadEdgeRight"
```

Add event definitions:

```python
ET.PERMANENT: Alert(
    "Road Edge Detected - Left",
    "Cannot change lanes left",
    AlertStatus.userPrompt, AlertSize.mid,
    Priority.HIGH, VisualAlert.steerRequired, AudibleAlert.warning, 2.),

ET.PERMANENT: Alert(
    "Road Edge Detected - Right",
    "Cannot change lanes right",
    AlertStatus.userPrompt, AlertSize.mid,
    Priority.HIGH, VisualAlert.steerRequired, AudibleAlert.warning, 2.),
```

---

## Summary

### Key Benefits:

✅ **Universal Compatibility**: Works across all 3 product variants without code changes
✅ **Graceful Degradation**: Auto-detects stereo availability and falls back to radar
✅ **Easy Enable/Disable**: Single parameter toggle for each controller
✅ **NagasPilot Pattern**: Follows `np_` prefix convention for easy identification
✅ **Safety First**: RED prevents dangerous lane changes near road edges
✅ **Better Mode Selection**: DEC provides superior ACC/Blended mode switching

### Files Modified:

- `selfdrive/controls/controlsd.py` - Main integration point
- `selfdrive/controls/lib/events.py` - Event definitions
- `common/params.py` - Parameter declarations (optional)

### Testing Checklist:

- [ ] Test on single camera variant (modeld only)
- [ ] Test on stereo variant (modeld + stereod)
- [ ] Test on multi-camera variant (modeld + stereod + leftd + rightd)
- [ ] Verify DEC mode switching works correctly
- [ ] Verify RED blocks unsafe lane changes
- [ ] Verify enable/disable works at runtime
- [ ] Verify parameters persist across restarts
