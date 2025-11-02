# SOC Architecture Decision - Move to STARD

## Date: November 2, 2025

---

## Executive Summary

**Smart Offset Controller (SOC)** should be integrated into **STARD** (Stereo-Assisted Radar Detection), not maintained as a separate `np_*_controller.py`.

**Reason:** SOC is a **premium feature for EOP2/Pro models** with stereod, not a universal feature for all products.

---

## Design Philosophy

### `np_*_controller.py` Pattern (Universal Features)

**Rules:**
- ✅ MUST work on **ALL product variants** (SE → Pro)
- ✅ Camera-independent OR graceful stereo enhancement with radar fallback
- ✅ Examples: np_dec, np_red, np_mtsc, np_vtsc, np_acm

### STARD Integration Pattern (Premium Stereo Features)

**Rules:**
- ✅ Stereo-specific features for **EOP2/Pro only**
- ✅ Consumes stereod outputs (YOLOv8, depth, segmentation)
- ✅ Product differentiation: premium features for premium products
- ✅ Examples: Stereo lead fusion, **SOC lateral offset**

---

## Product Lineup & Feature Matrix

| Product | Cameras | SOC Availability | Justification |
|---------|---------|------------------|---------------|
| **EOP2 SE** | modeld only | ❌ NOT AVAILABLE | No stereod → no YOLOv8 detections |
| **EOP2** | modeld + stereod | ✅ AVAILABLE | **Has stereod YOLOv8 detections** ✅ |
| **EOP2 Pro** | modeld + stereod + leftd + rightd | ✅ AVAILABLE | stereod + full surround |
| **EOP2 ProMax** | TBD | ✅ AVAILABLE (future) | Premium tier with stereod |

**Product Differentiation Strategy:**
- **EOP2 SE:** Entry-level (DEC, RED, MTSC, VTSC, ACM) - excellent value, NO stereod
- **EOP2:** **First tier with stereod** → Gets stereo depth + **SOC lateral avoidance** ✅
- **EOP2 Pro:** stereod + surround cameras (leftd + rightd) → Full feature set
- **EOP2 ProMax:** Future flagship with all features

**SOC = Mid-tier+ Feature** available on **EOP2, EOP2 Pro, and EOP2 ProMax** (all models with stereod).

---

## NPU Resource Confirmation

**RK3588 NPU Budget (6.0 TOPS total):**
```
| Component | Model | TOPS | FPS | Device |
|-----------|-------|------|-----|--------|
| modeld | vision + policy | 3.5 | 20 Hz | RK3588 NPU |
| stereod | YOLOv8n-seg | 1.5 | 15 Hz | RK3588 NPU (stereo left) |
| stereod | PP-LiteSeg | 1.0 | 15 Hz | RK3588 NPU (stereo left) |
| **TOTAL** | | **6.0** | | **100% allocated** ✅ |
```

**Critical Findings:**
- ✅ SOC doesn't need additional NPU resources
- ✅ YOLOv8 detections already produced by stereod
- ✅ SOC just consumes existing detections (zero NPU overhead)
- ✅ Perfect synergy: stereod produces, SOC consumes

---

## Recommended Implementation

### Move SOC to STARD

**File:** `selfdrive/controls/lib/stard_soc.py` (or integrate into `stard.py`)

```python
"""
STARD SOC Enhancement - Smart Offset Controller for Stereo Models
EOP2/Pro exclusive feature using stereod YOLOv8 vehicle detections
"""

from typing import Dict, List
from openpilot.common.params import Params
from cereal import log

class STARDSOCEnhancement:
    """
    Smart Offset Controller - Stereo model exclusive feature
    
    Provides intelligent lateral vehicle avoidance using stereod YOLOv8 
    detections for EOP2/Pro products with stereo cameras.
    """
    
    def __init__(self, CP):
        self.enabled = Params().get_bool("StardSOCEnabled")
        self.max_offset = 0.25  # meters
        self.current_offset = 0.0
        
        # SOC core logic (from existing np_soc_controller.py)
        self.soc_core = SOCCore()  
    
    def update(self, stereo_objects: log.Event.StereoObjects, 
               driving_context: Dict) -> float:
        """
        Calculate lateral offset for vehicle avoidance
        
        Args:
            stereo_objects: YOLOv8 detections from stereod
            driving_context: Vehicle state (speed, accel, lane info)
            
        Returns:
            Lateral offset in meters (positive = left, negative = right)
        """
        if not self.enabled:
            return 0.0
        
        # No stereod detections available
        if not stereo_objects or not stereo_objects.objects:
            return 0.0
        
        # Parse YOLOv8 detections from stereod
        detections = self._parse_stereo_detections(stereo_objects.objects)
        
        # Calculate lateral offset using SOC core logic
        target_offset = self.soc_core.calculate_offset(
            detections, 
            driving_context
        )
        
        # Smooth transition
        self.current_offset = self._smooth_offset(target_offset)
        
        return self.current_offset
    
    def _parse_stereo_detections(self, objects: List) -> List[Dict]:
        """Convert stereod camera objects to SOC detection format"""
        detections = []
        
        for obj in objects:
            # Only care about vehicles (buses, trucks, cars)
            if obj.className not in ['bus', 'truck', 'car']:
                continue
                
            detection = {
                'className': obj.className,
                'confidence': obj.prob,
                'position3D': {
                    'x': obj.position.x,  # Distance ahead
                    'y': obj.position.y,  # Lateral position
                    'z': obj.position.z   # Height
                }
            }
            detections.append(detection)
        
        return detections
    
    def _smooth_offset(self, target_offset: float) -> float:
        """Apply rate limiting for smooth transitions"""
        max_change = 0.1 * 0.01  # 0.1 m/s at 100Hz
        offset_error = target_offset - self.current_offset
        
        if abs(offset_error) <= max_change:
            return target_offset
        else:
            return self.current_offset + (max_change if offset_error > 0 else -max_change)
```

### Integration with STARD

**File:** `selfdrive/controls/lib/stard.py`

```python
class STARD:
    """Stereo-Assisted Radar Detection - EOP2/Pro exclusive features"""
    
    def __init__(self, CP):
        # Existing STARD features
        self.stereo_lead_fusion = StereoLeadFusion()
        
        # Add SOC enhancement (EOP2/Pro only)
        self.soc = STARDSOCEnhancement(CP)
    
    def update(self, sm):
        """Update STARD with latest sensor data"""
        # Existing stereo lead fusion
        stereo_lead = self.stereo_lead_fusion.update(sm['stereoObjects'])
        
        # SOC lateral offset calculation
        soc_offset = self.soc.update(sm['stereoObjects'], 
                                      self._get_driving_context(sm))
        
        return {
            'stereo_lead': stereo_lead,
            'soc_lateral_offset': soc_offset
        }
```

### Integration with controlsd

**File:** `selfdrive/controls/controlsd.py`

```python
class Controls:
    def __init__(self, CI=None):
        # Initialize STARD (EOP2/Pro models only)
        if self.CP.has_stereo_cameras:  # Product detection
            self.stard = STARD(self.CP)
        else:
            self.stard = None  # SE model - no STARD
    
    def state_control(self, CS):
        # Update STARD if available
        if self.stard:
            stard_output = self.stard.update(self.sm)
            soc_offset = stard_output['soc_lateral_offset']
            
            # Apply SOC offset to DLP (Dynamic Lateral Planner)
            if abs(soc_offset) > 0.02:  # Minimum activation threshold
                self.lateral_planner.apply_soc_offset(soc_offset)
```

---

## Migration Plan

### Phase 1: Move SOC to STARD

1. **Create STARD SOC module**
   - File: `selfdrive/controls/lib/stard_soc.py`
   - Extract core SOC logic from `np_soc_controller.py`
   - Adapt to consume stereod `stereoObjects` message

2. **Integrate with STARD**
   - Add `STARDSOCEnhancement` to `stard.py`
   - Wire up to stereod detections
   - Provide lateral offset to DLP

3. **Update controlsd integration**
   - Remove `np_soc_controller.py` import
   - Use STARD SOC output instead
   - Add product detection (has_stereo_cameras)

4. **Update documentation**
   - Mark SOC as EOP2/Pro exclusive feature
   - Remove from universal controller list
   - Update product feature matrix

### Phase 2: Remove np_soc_controller.py

1. **Archive old controller**
   - Move `np_soc_controller.py` to `archive/` or delete
   - Update CONTROLLER_AUDIT document
   - Update feature documentation

2. **Update parameters**
   - Rename `np_soc_enabled` → `StardSOCEnabled`
   - Keep other SOC parameters unchanged
   - Migrate existing user settings

---

## Benefits of This Approach

### Design Clarity
- ✅ Maintains `np_*` controller philosophy (universal features)
- ✅ Clear separation: universal vs premium features
- ✅ STARD becomes feature repository for stereo enhancements

### Product Differentiation
- ✅ SE model: Excellent base features at lower price
- ✅ EOP2/Pro: Premium features justify higher price
- ✅ SOC = Tangible benefit of stereo cameras

### Technical Benefits
- ✅ Zero additional NPU resources (uses existing YOLOv8)
- ✅ Cleaner integration (stereod → STARD → DLP)
- ✅ Automatic disable on SE (stereod not running)

### User Experience
- ✅ SE users get honest feature set (no broken features)
- ✅ EOP2/Pro users get premium lateral avoidance
- ✅ Clear upgrade path (SE → EOP2 adds SOC + stereo depth)

---

## Controller Status After Reorganization

### Universal Controllers (np_*) - Work on ALL Products

| Controller | SE Compatible | Status |
|------------|---------------|--------|
| np_buzzer | ✅ YES | ✅ READY |
| np_dec | ✅ YES (stereo optional) | ✅ READY |
| np_mtsc | ✅ YES | ✅ READY |
| np_red | ✅ YES | ✅ READY |
| np_trip | ✅ YES | ✅ READY |
| np_vtsc | ✅ YES | ✅ READY |
| **np_acm** | **✅ YES** | **🔲 TODO (next priority)** |

### Disabled Controllers

| Controller | Reason | Status |
|------------|--------|--------|
| np_dtsa | System has angle control only (not torque) | ⚠️ DISABLED |

### STARD Features - EOP2/Pro Exclusive

| Feature | Products | Status |
|---------|----------|--------|
| Stereo Lead Fusion | EOP2, Pro | ✅ READY |
| **SOC Lateral Offset** | **EOP2, Pro** | **🔄 MOVE FROM np_soc** |
| Depth-based Tracking | EOP2, Pro | ✅ READY |

---

## Summary

**Decision:** Move Smart Offset Controller (SOC) to pathd ✅ **COMPLETED**

**Reason:** SOC is a **premium feature for stereod models** (EOP2/Pro), not a universal feature for all products.

**What We Discovered:**
- ✅ pathd ALREADY uses SOC (line 844: `self.soc = NpSOCController()`)
- ✅ pathd is the integration point for SOC lateral offset
- ✅ pathd requires trackd → stereod chain (stereo-only)
- ⚠️ np_soc_controller.py was in wrong location (nagaspilot/selfdrive/controls/lib/)

**Actions Completed:**
1. ✅ Moved `np_soc_controller.py` → `selfdrive/pathd/soc_controller.py`
2. ✅ Updated pathd import: `from selfdrive.pathd.soc_controller import NpSOCController`
3. ✅ Updated SOC docstring to reflect pathd integration
4. ✅ Removed from np_ controller list (it's pathd-specific, not universal)

**Architecture Confirmed:**
```
stereod (YOLOv8) → trackd (trackedObjects) → pathd (SOC lateral offset) → controlsd
```

**Next Steps:**
1. ✅ COMPLETE: SOC moved to pathd module
2. 📝 Update controller audit documentation
3. 🔜 Port ACM as next universal np_ controller

---

*Last Updated: November 2, 2025*
*Status: ✅ COMPLETED - SOC integrated into pathd*
