# EnhancedOpenPilot DEC & RED Controllers ✅

EnhancedOpenPilot ships the Dynamic Experimental Controller (DEC) and the Road Edge Detection (RED) modules inside the main tree. Both controllers run on EnhancedOpenPilot devices with the RK3588 stack and gracefully scale from single-camera to full surround configurations.

---

## DEC – Dynamic Experimental Controller

- **Path:** `selfdrive/controls/lib/eop_dec_controller.py`
- **Purpose:** Blend classic ACC with the experimental longitudinal planner using Kalman-filtered state, emergency overrides, and stereo-aware lead handling.
- **Key pieces:**
  - `EopDecController`
  - `SmoothKalmanFilter`
  - `ModeTransitionManager`
- **Parameter:** `EPDecEnabled` (default `False`).

## RED – Road Edge Detection

- **Path:** `selfdrive/controls/lib/eop_red_controller.py`
- **Purpose:** Detect road edges so lane changes near drop-offs are blocked. Uses Kalman filters and cooldown logic for stability.
- **Key pieces:**
  - `EopRedController`
  - `EdgeKalmanFilter`
- **Parameter:** `EPLatRoadEdgeDetection` (default `False`).

---

## Product Coverage

| Product | Cameras | DEC behaviour | RED behaviour |
|---------|---------|---------------|---------------|
| **EP2 SE** | Forward (modeld) | Radar + modelled trajectory | modeld road-edges |
| **EP2** | Forward + stereo | Stereo priority + radar fallback | modeld road-edges |
| **EP2 Pro / ProMax** | Surround (left/right) | Full stereo + radar fusion | modeld road-edges |

DEC and RED auto-detect available sensors and degrade gracefully when stereo or radar is missing.

---

## Integration Notes

```python
# Example usage inside controlsd
from openpilot.selfdrive.controls.lib.eop_dec_controller import EopDecController
from openpilot.selfdrive.controls.lib.eop_red_controller import EopRedController

class Controls:
  def __init__(self, CI):
    self.eop_dec = EopDecController(self.CP, self.LoC.mpc)
    self.eop_red = EopRedController()

  def state_control(self, CS):
    if self.eop_dec.is_enabled():
      self.eop_dec.update(self.sm)
      dec_mode = self.eop_dec.mode()

    if self.eop_red.is_enabled():
      md = self.sm['modelV2']
      self.eop_red.update(md.roadEdgeStds, md.laneLineProbs)
      if self.eop_red.get_left_edge_detected() and CS.leftBlinker:
        pass  # custom handling
```

`controlsd` broadcasts the engagement snapshot to the UI via the `eopControlsState` service, replacing the legacy `npControlsState`. The Qt layer reads this message to render ALCC/DLP indicators that now live under the `EP_` naming.

See the companion docs for deeper dives:

- `docs/ep/INTEGRATION_GUIDE_DEC_RED.md`
- `docs/legacy/porting/archive_20250930/DRAGONPILOT_FEATURES_TO_PORT_EOP.md` (archived roadmap)

---

## Parameter Summary

| Param | Type | Purpose |
|-------|------|---------|
| `EPDecEnabled` | bool | Toggle DEC controller |
| `EPLatRoadEdgeDetection` | bool | Toggle RED controller |

Enable/disable the features through the off-road panel (`EP Panel` → Longitudinal / UI toggles).
