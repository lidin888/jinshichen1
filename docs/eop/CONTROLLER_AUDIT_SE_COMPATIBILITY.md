# EnhancedOpenpilot Controller SE Compatibility Audit

_All universal controllers must operate on the entry-level EOP2 SE (forward camera only). This audit confirms compatibility and highlights any product-specific caveats._

---

## Controller Checklist

| Controller | Camera dependence | SE status | Notes |
|------------|-------------------|-----------|-------|
| `eop_buzzer_controller.py` | None | ✅ | Publishes CAN frames for the external buzzer; driven by soundd alerts. |
| `eop_dec_controller.py` | None (stereo optional) | ✅ | Uses radar + model trajectory on SE; auto-upgrades when stereo is present. |
| `eop_red_controller.py` | None | ✅ | Consumes model road-edge/lane-line outputs; blocks unsafe lane changes. |
| `eop_trip_controller.py` | None | ✅ | Tracks distance, drives, and engagement stats; relies on carState + controlsState only. |
| `eop_dtsa_controller.py` | None | ✅ (car-specific) | BYD-only helper; stays disabled unless car params request it. |
| `eop_soc_controller.py` | Stereo (pathd embedded) | ➖ | Helper utilities used by `pathd`; SOC behaviour only activates on stereo products. |

Legacy `eop_mtsc` / `eop_vtsc` implementations were removed; upstream turn-speed logic covers those use-cases.

---

## Parameter Touchpoints

| Parameter | Default | Used by |
|-----------|---------|---------|
| `eop_dec_enabled` | `0` | DEC toggle |
| `eop_lat_road_edge_detection` | `0` | RED toggle |
| `eop_trip_*` | various | Trip statistics |
| `eop_device_beep` | `0` | External buzzer |

The off-road **EOP Panel** exposes these toggles for SE devices. No additional UI work is required.

---

## Integration Notes

- DEC and RED are wired via `controlsd` and only run when their params are enabled.
- Trip tracking runs as a standalone managed process (`eop_trip_controller`) and writes params consumed by the off-road UI.
- `eop_dtsa_controller.py` hooks into BYD car controllers; non-BYD fingerprints skip the logic automatically.
- SOC logic is embedded inside `pathd`. The helper module (`eop_soc_controller.py`) contains shared utilities and maintains backwards compatibility with previous builds.
- UI overlays consume the renamed `eopControlsState` message; ensure downstream consumers are updated from the legacy `npControlsState` topic.

---

## Outstanding Items

- Verify `eop_dec_enabled` / `eop_lat_road_edge_detection` defaults during factory reset flows.
- Ensure the EOP panel strings are updated in all translations (Chinese, Thai, etc.).
- Review SOC helper usage when new stereo products are added.

For historical context, see the archived roadmap at `docs/legacy/porting/archive_20250930/DRAGONPILOT_FEATURES_TO_PORT_EOP.md`.
