# EOP DEC & RED Completion Summary

Two controllers were migrated from the legacy SunnyPilot stack and now live in the main EnhancedOpenpilot repo:

| Controller | Path | Notes |
|------------|------|-------|
| `eop_dec_controller.py` | `selfdrive/controls/lib/eop_dec_controller.py` | Kalman-based dynamic mode switching (ACC ↔ blended). |
| `eop_red_controller.py` | `selfdrive/controls/lib/eop_red_controller.py` | Road edge detection with Kalman smoothing + cooldown. |

Both controllers are universal across the product line (EOP2 SE → ProMax).

---

## Documentation Package

- `docs/eop/README_DEC_RED.md` – high level overview, parameters, quick reference.
- `docs/eop/INTEGRATION_GUIDE_DEC_RED.md` – step-by-step wiring into `controlsd`.
- `docs/legacy/porting/archive_20250930/DRAGONPILOT_FEATURES_TO_PORT_EOP.md` – archived roadmap/history.

---

## Feature Parity Highlights

| Capability | DEC | RED |
|------------|-----|-----|
| Works on SE (modeld only) | ✅ | ✅ |
| Stereo-aware enhancements | ✅ (auto-detects) | ✅ (n/a, modeld only) |
| Kalman filtering | ✅ | ✅ |
| Emergency override | ✅ | n/a |
| Param toggle | `eop_dec_enabled` | `eop_lat_road_edge_detection` |

---

## Integration Snapshot

```python
# selfdrive/controls/controlsd.py
from openpilot.selfdrive.controls.lib.eop_dec_controller import EopDecController
from openpilot.selfdrive.controls.lib.eop_red_controller import EopRedController

class Controls:
  def __init__(self, CI):
    self.eop_dec = EopDecController(self.CP, self.LoC.mpc)
    self.eop_red = EopRedController()

  def state_control(self, CS):
    if self.eop_dec.is_enabled():
      self.eop_dec.update(self.sm)

    if self.eop_red.is_enabled():
      md = self.sm['modelV2']
      self.eop_red.update(md.roadEdgeStds, md.laneLineProbs)
```

The UI receives controller status through the renamed `eopControlsState` topic, replacing the legacy `npControlsState`. The on-road overlays use the `EOP_` indicator constants to match the new naming scheme.

---

## Next Steps

- Validate defaults: DEC and RED remain opt-in (`False`) after a factory reset.
- Verify translations for the new EOP panel entries.
- Continue regression testing across SE and stereo-capable hardware.
