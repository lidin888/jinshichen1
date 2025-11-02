# EnhancedOpenpilot Controller Audit

_Last updated: October 2025_

All shipping EOP controllers live inside `selfdrive/controls/lib/` and are verified to run on every product tier (EOP2 SE → ProMax). Premium-only behaviour (SOC) remains embedded inside `pathd`.

---

## Shipping Controllers

| Controller | Path | Purpose | Availability |
|------------|------|---------|--------------|
| **eop_buzzer** | `eop_buzzer_controller.py` | CAN-based external buzzer shim | All products |
| **eop_dec** | `eop_dec_controller.py` | Dynamic Experimental Controller (ACC ↔ blended) | All products |
| **eop_red** | `eop_red_controller.py` | Road Edge Detection to guard lane changes | All products |
| **eop_trip** | `eop_trip_controller.py` | Trip statistics, intervention counters | All products |
| **eop_dtsa** | `eop_dtsa_controller.py` | BYD torque delay helper (kept disabled by default) | BYD torque vehicles only |
| **eop_soc** | `eop_soc_controller.py` | Smart Offset helper (logic continues to live in `pathd`) | Stereo-capable products |

Premium surround products add SOC behaviour via `selfdrive/pathd/pathd.py`. No standalone controller file is needed.

---

## Product Coverage

### EOP2 SE (forward camera)
- DEC, RED, Trip, Buzzer enabled by default once parameters are toggled.
- Works with radar + model traces only.

### EOP2 (forward + stereo)
- Gains SOC lateral offset and stereo-aware DEC lead handling.

### EOP2 Pro / ProMax (surround)
- Adds surround perception while reusing the same controller stack.

---

## Parameters

| Parameter | Description |
|-----------|-------------|
| `eop_dec_enabled` | Toggle DEC controller |
| `eop_lat_road_edge_detection` | Toggle RED controller |
| `eop_trip_*` | Trip statistics buckets |
| `eop_device_beep` | External buzzer enable |
| `eop_device_audible_alert_mode` | Buzzer output mode |

All of the toggles surface in the off-road **EOP Panel**.

---

## Notes

- `eop_dtsa_controller.py` remains in the tree for BYD torque builds but stays disabled on angle-only vehicles.
- SOC logic now lives in `pathd` and consumes stereo tracks directly; the helper module only exposes shared utilities.
- Legacy MTSC/VTSC implementations were removed in favour of upstream turn-speed solutions.
- UI status publications were renamed to `eopControlsState`; migrate any downstream tooling that previously subscribed to `npControlsState`.

---

## Companion Docs

- `docs/eop/README_DEC_RED.md`
- `docs/eop/INTEGRATION_GUIDE_DEC_RED.md`
- `docs/legacy/porting/archive_20250930/DRAGONPILOT_FEATURES_TO_PORT_EOP.md` (archived history)
