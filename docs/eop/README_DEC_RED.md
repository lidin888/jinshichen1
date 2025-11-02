# EnhancedOpenpilot DEC & RED Controllers ✅

EnhancedOpenpilot ships the Dynamic Experimental Controller (DEC) and the Road Edge Detection (RED) modules inside the main tree. Both controllers run on comma 3/3X hardware with the RK3588 stack and gracefully scale from single-camera to full surround configurations.

---

## DEC – Dynamic Experimental Controller

- **Path:** `selfdrive/controls/lib/eop_dec_controller.py`
- **Purpose:** Blend classic ACC with the experimental longitudinal planner using Kalman-filtered state, emergency overrides, and stereo-aware lead handling.
- **Key pieces:**
  - `EopDecController`
  - `SmoothKalmanFilter`
  - `ModeTransitionManager`
- **Parameter:** `eop_dec_enabled` (default `False`).

## RED – Road Edge Detection

- **Path:** `selfdrive/controls/lib/eop_red_controller.py`
- **Purpose:** Detect road edges so lane changes near drop-offs are blocked. Uses Kalman filters and cooldown logic for stability.
- **Key pieces:**
  - `EopRedController`
  - `EdgeKalmanFilter`
- **Parameter:** `eop_lat_road_edge_detection` (default `False`).

---

## Product Coverage

| Product | Cameras | DEC behaviour | RED behaviour |
|---------|---------|---------------|---------------|
| **EOP2 SE** | Forward (modeld) | Radar + modelled trajectory | modeld road-edges |
| **EOP2** | Forward + stereo | Stereo priority + radar fallback | modeld road-edges |
| **EOP2 Pro / ProMax** | Surround (left/right) | Full stereo + radar fusion | modeld road-edges |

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

`controlsd` broadcasts the engagement snapshot to the UI via the `eopControlsState` service, replacing the legacy `npControlsState`. The Qt layer reads this message to render ALCC/DLP indicators that now live under the `EOP_` naming.

See the companion docs for deeper dives:

- `docs/eop/INTEGRATION_GUIDE_DEC_RED.md`
- `docs/legacy/porting/archive_20250930/DRAGONPILOT_FEATURES_TO_PORT_EOP.md` (archived roadmap)

---

## Parameter Summary

| Param | Type | Purpose |
|-------|------|---------|
| `eop_dec_enabled` | bool | Toggle DEC controller |
| `eop_lat_road_edge_detection` | bool | Toggle RED controller |

Enable/disable the features through the off-road panel (`EOP Panel` → Longitudinal / UI toggles).
