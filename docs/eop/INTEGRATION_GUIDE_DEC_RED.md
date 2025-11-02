# EnhancedOpenpilot DEC & RED Integration Guide

This guide shows how to wire the DEC and RED controllers into `controlsd.py`. Both controllers work across EOP2 SE, EOP2, and the surround-capable Pro tiers. They automatically fall back to radar/model-only data when stereo inputs are unavailable.

---

## Product Coverage

| Product | Hardware | DEC behaviour | RED behaviour |
|---------|----------|---------------|---------------|
| **EOP2 SE** | modeld (forward camera) | Radar + modeld trajectory | modeld road-edges |
| **EOP2** | modeld + stereod | Stereo lead priority + radar fallback | modeld road-edges |
| **EOP2 Pro / ProMax** | Surround (stereo + side cams) | Stereo lead priority + radar fallback | modeld road-edges |

---

## 1. Imports

```python
# selfdrive/controls/controlsd.py
from openpilot.selfdrive.controls.lib.eop_dec_controller import EopDecController
from openpilot.selfdrive.controls.lib.eop_red_controller import EopRedController
```

## 2. Construction

```python
class Controls:
  def __init__(self, CI=None):
    # existing init …
    self.eop_dec = EopDecController(self.CP, self.LoC.mpc)
    self.eop_red = EopRedController()
```

## 3. Using DEC

```python
def state_control(self, CS):
  # … existing logic …
  if self.eop_dec.is_enabled():
    self.eop_dec.update(self.sm)
    dec_mode = self.eop_dec.mode()  # 'acc' or 'blended'
    # tie dec_mode into your experimental / blended mode handling
```

DEC exposes helper accessors:

```python
self.eop_dec.is_enabled()
self.eop_dec.mode()
self.eop_dec.get_urgency()
self.eop_dec.update(self.sm)
```

## 4. Using RED

```python
def update_desires(self, CS, CP):
  # … existing logic …
  if self.eop_red.is_enabled():
    md = self.sm['modelV2']
    self.eop_red.update(md.roadEdgeStds, md.laneLineProbs)

    if self.eop_red.get_left_edge_detected() and CS.leftBlinker:
      self.events.add(EventName.roadEdgeLeft)
    if self.eop_red.get_right_edge_detected() and CS.rightBlinker:
      self.events.add(EventName.roadEdgeRight)
```

RED exposes accessors for the edge state, cooldown timers, and Kalman values if you need additional hooks.

---

## Parameters

Declare the toggles via `common/params_keys.h` (already present in the tree):

| Param | Type | Default | Purpose |
|-------|------|---------|---------|
| `eop_dec_enabled` | bool | `0` | Enable DEC |
| `eop_lat_road_edge_detection` | bool | `0` | Enable RED |

The off-road EOP panel surfaces these settings for users.

---

## UI Publishing

`controlsd` now advertises DEC/RED state through the `eopControlsState` message:

```python
dat = messaging.new_message('eopControlsState')
ncs = dat.eopControlsState
ncs.alccActive = self.alcc_status.assist_active
ncs.alccPaused = self.alcc_status.paused
ncs.dlpMode = int(self.dlp_status.mode)
ncs.dlpLanelessActive = self.dlp_status.active_laneless
self.pm.send('eopControlsState', dat)
```

The Qt UI consumes `eopControlsState` (see `selfdrive/ui/ui.cc`) and renders the on-road overlays using the renamed `EOP_INDICATOR_*` constants found in `selfdrive/ui/qt/onroad/onroad_home.{h,cc}`.

---

## Companion Docs

- `docs/eop/README_DEC_RED.md` – high level summary
- `docs/legacy/porting/archive_20250930/DRAGONPILOT_FEATURES_TO_PORT_EOP.md` – archived roadmap / status
