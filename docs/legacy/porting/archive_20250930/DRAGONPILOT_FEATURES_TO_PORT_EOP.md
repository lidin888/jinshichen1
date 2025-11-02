# DragonPilot Features to Port to EnhancedOpenpilot

## Overview

This document lists all DragonPilot features suitable for porting to EnhancedOpenpilot, categorized by camera dependency and priority.

**Key Principle:** All features that work with **single forward camera** (modeld) should be ported to support all product variants.

---

## Product Lineup (All Use Same Codebase)

| Product | Cameras | Features Supported |
|---------|---------|-------------------|
| **EnhancedOpenpilot2 (EOP2) SE** | Forward road/wide camera only | ALL non-stereo features |
| **EnhancedOpenpilot2 (EOP2)** | Forward + stereo cameras | ALL features + stereo enhancements |
| **EnhancedOpenpilot Pro** | Forward + stereo + left + right | ALL features + full surround |
| **EnhancedOpenpilot ProMax** | TBD (future product) | ALL features + TBD enhancements |

**Important:** DEC, RED, ALKA, ACM, and other core features must work on **ALL products** including the entry-level EOP2 SE.

---

## Priority 1: Core Control Features (Camera-Independent)

These features work with ANY camera configuration and should be ported immediately.

### ✅ DEC (Dynamic Experimental Controller)
**Status:** ✅ **COMPLETED** - `eop_dec_controller.py`
- **Purpose:** Intelligent mode switching (ACC vs Blended)
- **Camera Dependency:** None (uses modelV2 trajectory, works with any camera)
- **Variants:** ALL (single/stereo/multi)
- **Integration:** `controlsd.py`

### ✅ RED (Road Edge Detection)
**Status:** ✅ **COMPLETED** - `eop_red_controller.py` (enhanced with Kalman)
- **Purpose:** Prevent unsafe lane changes near road edges
- **Camera Dependency:** None (uses modelV2 road edges, works with any camera)
- **Variants:** ALL (single/stereo/multi)
- **Integration:** `controlsd.py` + `desire_helper.py`

### 🔲 ACM (Adaptive Coasting Mode)
**Status:** ⏳ **PENDING**
- **Purpose:** Fuel efficiency through intelligent coasting
- **Camera Dependency:** None (uses radar/stereo lead detection)
- **Variants:** ALL (single/stereo/multi)
- **Complexity:** Low (47 lines)
- ~~Source: `dragonpilot/selfdrive/controls/lib/acm.py`~~ (feature removed)
- **Integration:** `controlsd.py` longitudinal control
- **Removed:** ACM controller (`eop_acm_controller.py`) no longer planned

### 🔲 ALKA (Always-On Lateral Keep Assist)
**Status:** ⏳ **PENDING**
- **Purpose:** Lateral control remains active during gas/brake
- **Camera Dependency:** None (lateral control feature)
- **Variants:** ALL (single/stereo/multi)
- **Complexity:** Medium (requires opendbc changes)
- **Changes Required:**
  - `opendbc/car/structs.py` - Add `DPFlags.LateralALKA`
  - `cereal/custom.capnp` - Add `alkaActive` flag
  - Car interface files - Enable lateral on gas/brake
- **Integration:** Car-level (opendbc interfaces)

---

## Priority 2: Longitudinal Features (Camera-Independent)

### 🔲 Max Speed Limiter
**Status:** ⏳ **PENDING**
- **Branch:** `origin/min-feat/lon/max-speed`
- **Purpose:** User-configurable maximum speed limit
- **Camera Dependency:** None
- **Variants:** ALL
- **Complexity:** Low
- **Integration:** `controlsd.py` cruise control

### 🔲 External Radar Integration
**Status:** ⏳ **PENDING** (but might conflict with STARD)
- **Branch:** `origin/min-feat/lon/ext-radar`
- **Purpose:** Support for external radar devices
- **Camera Dependency:** None (radar-only)
- **Variants:** ALL (but check STARD conflict)
- **Complexity:** Medium
- **Note:** Review for STARD compatibility

---

## Priority 3: Device/System Features (Camera-Independent)

### 🔲 Auto Shutdown
**Status:** ⏳ **PENDING**
- **Branch:** `origin/min-feat/dev/auto-shutdown`
- **Purpose:** Automatic device shutdown on low power/inactivity
- **Camera Dependency:** None
- **Variants:** ALL
- **Complexity:** Low
- **Integration:** `system/manager/` or `thermald.py`

### 🔲 Alert Mode
**Status:** ⏳ **PENDING**
- **Branch:** `origin/min-feat/dev/alert-mode`
- **Purpose:** Customizable alert behavior
- **Camera Dependency:** None
- **Variants:** ALL
- **Complexity:** Low
- **Integration:** `selfdrive/controls/lib/alertmanager.py`

### 🔲 Model Selector
**Status:** ⏳ **PENDING**
- **Branch:** `origin/min-feat/dev/model-selector`
- **Purpose:** Runtime model selection (supercombo models)
- **Camera Dependency:** None (selects modeld model)
- **Variants:** ALL
- **Complexity:** Medium
- **Integration:** `selfdrive/modeld/modeld.py`

### 🔲 On/Off Road Detection Enhancement
**Status:** ⏳ **PENDING**
- **Branch:** `origin/min-feat/dev/on-off-road`
- **Purpose:** Improved onroad/offroad state detection
- **Camera Dependency:** None
- **Variants:** ALL
- **Complexity:** Low
- **Integration:** `selfdrive/manager/`

---

## Priority 4: UI Features (Camera-Independent Display)

### 🔲 Lead Stats Display
**Status:** ⏳ **PENDING**
- **Branch:** `origin/min-feat/ui/lead-stats`
- **Purpose:** Display lead vehicle distance/speed
- **Camera Dependency:** None (displays radar/stereo lead)
- **Variants:** ALL
- **Complexity:** Low
- **Integration:** Custom UI

### 🔲 Border Indicator
**Status:** ⏳ **PENDING**
- **Branch:** `origin/min-feat/ui/border-indicator`
- **Purpose:** Visual border indicators for lateral limits
- **Camera Dependency:** None
- **Variants:** ALL
- **Complexity:** Low
- **Integration:** Custom UI

### 🔲 Display Mode
**Status:** ⏳ **PENDING**
- **Branch:** `origin/min-feat/ui/display-mode`
- **Purpose:** Customizable display layouts
- **Camera Dependency:** None
- **Variants:** ALL
- **Complexity:** Low
- **Integration:** Custom UI

### 🔲 Hide HUD
**Status:** ⏳ **PENDING**
- **Branch:** `origin/min-feat/ui/hide-hud`
- **Purpose:** Hide/show UI elements
- **Camera Dependency:** None
- **Variants:** ALL
- **Complexity:** Low
- **Integration:** Custom UI

### 🔲 Radar Tracks Visualization
**Status:** ⏳ **PENDING**
- **Branch:** `origin/min-feat/ui/radar-tracks`
- **Purpose:** Visualize radar/stereo tracked objects
- **Camera Dependency:** None (displays any lead source)
- **Variants:** ALL (adapts to stereo if available)
- **Complexity:** Medium
- **Integration:** Custom UI

### 🔲 Rainbow Path
**Status:** ⏳ **PENDING**
- **Branch:** `origin/min-feat/ui/rainbow-path`
- **Purpose:** Colorful path visualization
- **Camera Dependency:** None
- **Variants:** ALL
- **Complexity:** Low
- **Integration:** Custom UI

---

## Priority 5: Lateral Features (Already Covered or Redundant)

### ✅ Lane Change Assist (LCA)
**Status:** ⚠️ **SKIP** (openpilot has this)
- **Branch:** `origin/min-feat/lat/lca`
- **Reason:** Standard openpilot feature

### ✅ Road Edge Detection
**Status:** ✅ **COMPLETED** (already ported as eop_red_controller.py)

---

## NOT Camera-Dependent Features Summary

### Immediate Port (Week 1-2):
1. ✅ **DEC** - Mode switching (DONE)
2. ✅ **RED** - Road edge safety (DONE)
3. 🔲 **ACM** - Coasting efficiency (Simple, 47 lines)
4. 🔲 **ALKA** - Always-on lateral (Medium complexity)

### Short-term Port (Week 3-4):
5. 🔲 **Max Speed Limiter** - User speed limit
6. 🔲 **Auto Shutdown** - Power management
7. 🔲 **Alert Mode** - Alert customization
8. 🔲 **Model Selector** - Runtime model selection

### Medium-term Port (Week 5-8):
9. 🔲 **Lead Stats UI** - Lead vehicle display
10. 🔲 **Border Indicator UI** - Lateral limit display
11. 🔲 **Display Mode** - UI customization
12. 🔲 **Radar Tracks UI** - Object visualization

---

## Integration Pattern for All Features

All features follow the `eop_` prefix pattern:

```
selfdrive/controls/lib/
├── eop_dec_controller.py       ✅ DONE
├── eop_red_controller.py       ✅ DONE
├── eop_acm_controller.py       ⛔ Removed
├── eop_alka_controller.py      🔲 TODO (if separate from opendbc)
├── eop_maxspeed_controller.py  🔲 TODO
└── ... (other eop_* controllers)
```

### Enable/Disable Pattern:

```python
# All controllers follow this pattern:
params.put_bool("eop_dec_enabled", True/False)
params.put_bool("eop_lat_road_edge_detection", True/False)
params.put_bool("EopACMEnabled", True/False)
params.put_bool("EopALKAEnabled", True/False)
# ... etc
```

### Integration Template:

```python
# In controlsd.py
from openpilot.selfdrive.controls.lib.eop_xxx_controller import EopXXXController

class Controls:
    def __init__(self):
        self.eop_xxx = EopXXXController()

    def update(self):
        if self.eop_xxx.is_enabled():
            self.eop_xxx.update(self.sm)
```

---

## Camera-Independent Validation

All ported features **MUST** pass this test:

```python
def test_camera_independence():
    """Test that controller works with single camera (modeld only)"""

    # Test 1: Works with modeld outputs only
    sm = messaging.SubMaster(['modelV2', 'carState', 'radarState'])
    controller.update(sm)
    assert controller.is_functional()

    # Test 2: Gracefully handles missing stereoObjects
    assert 'stereoObjects' not in sm.valid or controller.has_fallback()

    # Test 3: Works on ALL variants
    for variant in ['single_camera', 'stereo', 'multi_camera']:
        controller.reset()
        controller.update(sm_for_variant(variant))
        assert controller.is_enabled()
```

---

## Next Steps

### Week 1:
1. ✅ Complete DEC integration testing
2. ✅ Complete RED integration testing
3. ⛔ ACM controller removed (feature dropped)
4. 🔲 Test ACM on all 3 variants

### Week 2:
5. 🔲 Research ALKA opendbc changes
6. 🔲 Create ALKA integration plan
7. 🔲 Begin ALKA porting

### Week 3-4:
8. 🔲 Port Max Speed Limiter
9. 🔲 Port Auto Shutdown
10. 🔲 Port Alert Mode

### Week 5+:
11. 🔲 Port UI features (lower priority)
12. 🔲 Comprehensive testing across variants

---

## Testing Checklist for Each Feature

Before marking any feature as "complete", verify:

- [ ] Works with single camera (modeld only)
- [ ] Works with stereo (modeld + stereod)
- [ ] Works with multi-camera (modeld + stereod + leftd + rightd)
- [ ] Enable/disable via params works
- [ ] No crashes when disabled
- [ ] Graceful degradation when inputs unavailable
- [ ] Follows `eop_` naming convention
- [ ] Has comprehensive docstrings
- [ ] Integration guide updated

---

## Summary

**Total Features to Port:** 12 non-camera-dependent features
**Completed:** 2 (DEC, RED)
**Remaining:** 10

**Estimated Total Effort:** 6-8 weeks
- Priority 1 (DEC, RED, ACM, ALKA): 2-3 weeks
- Priority 2-3 (System features): 2-3 weeks
- Priority 4 (UI features): 2-3 weeks

**Key Success Criteria:**
✅ ALL features work on basic single-camera variant
✅ ALL features enhance when stereo available (where applicable)
✅ Consistent `eop_` naming and enable/disable pattern
✅ Clean integration without breaking existing features
