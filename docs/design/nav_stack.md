# Navigation Stack Overview

This document consolidates the pieces that power EnhancedOpenpilot's navigation-aware behaviour. It replaces the older scattered notes in `docs/design/navigation.md`, `nav_policy_architecture.md`, and `eop_convoy_controller.md` with a single source-of-truth.

## High-Level Flow

```
Mapbox Directions ─► navd (selfdrive/navd/navd.py)
                     ├─ navInstruction  ──► pathd intent/gating ─┐
                     ├─ navRoute       ──► UI MapLibre            │
                     └─ navigationData ─┘                        │
trackd/predictd + side cameras ───────► Shared safety gate ──────┤
convoy controller ─────────────────────►                         │
smart offset controller (SOC) ─────────► Trajectory blender ───► enhancedTrajectory
modelV2 base trajectory ───────────────►                         │
```

## Components

| Module | Path | Responsibility |
|--------|------|----------------|
| **navd** | `selfdrive/navd/navd.py` | FrogPilot-based Mapbox client. Publishes `navInstruction`, `navRoute`, and `navigationData`, handles reroute backoff and nav intent hashes. |
| **Map renderer** | `selfdrive/ui/qt/maps` | Displays `navRoute`/`navInstruction` on the HUD/MapLibre canvas. |
| **NavigationIntentProcessor** | `selfdrive/pathd/intent.py` | Parses nav instructions into structured intents (distance, lane-change flags, severity). |
| **Shared Lane-Change Gate** | `selfdrive/pathd/lane_change.py` + `blindspot.py` | Consumes intents + trackd/predictd + CAN blind-spot flags to enforce the turn-stalk → torque → blind-spot sequence. Used by NOO, convoy, MTSC, and any future LCA features. |
| **Navigation Nudge + SOC** | `selfdrive/pathd/pathd.py` | Converts intents into lateral offsets when gates pass, blends them with SOC offsets. |
| **Convoy Controller** | `selfdrive/pathd/convoy.py` | User-triggered lead-follow mode. Locks onto a tracked lead, mirrors FrogPilot’s turn-stalk → torque → blind-spot sequence, surfaces lane-change hints, and suppresses NOO offsets while active. |
| **MTSC** | `selfdrive/controls/lib/eop_mtsc_controller.py` + `longitudinal_planner.py` | Applies map-based speed caps using `liveMapDataSP` + shared nav gate info. |
| **Telemetry / UI** | `selfdrive/ui/ui.cc`, `selfdrive/ui/qt/onroad/hud.*` | Shows nav prompts, convoy/NOO status, and (future) nav intent hash & gate health. |

## Design Guarantees

1. **Policy-first**: `modelV2` remains authoritative. pathd only nudges lateral offsets/speed adjustments after passing the shared gate.
2. **Deterministic gating**: All navigation and convoy nudges require the exact same confirmation sequence (signal, torque or side cameras, blind-spot clearance).
3. **Priority order**: Convoy > Navigation Nudge > SOC. MTSC always respects nav gate state before entering TURNING.
4. **Safe fallbacks**: If nav data stales for >1 s or mapd stops publishing, nav influence is disabled (`nooBlocked`, `map_data_stale`) and only SOC remains.

## Implementation Checklist (Quick Reference)

- **navd**
  - Reroute backoff + `navd.reroute_trigger` events.
  - Publish nav intent hash (SHA-1) for parity checks (HUD/dev panel TODO).
- **navRoute / UI**
  - MapLibre overlay mirrors FrogPilot layout; add hash/gate indicators to the developer HUD.
- **Pathd**
  - `NavigationIntentProcessor` and `Navigation Nudge` live in `selfdrive/pathd/pathd.py`.
  - `NavIntentGate` reused across NOO, convoy, MTSC.
- **Convoy**
  - `EOPConvoyController` defines states, keeps the driver in the loop with lane-change hints (`requiresSignal`, `requiresTorque`, `convoyLaneChangeHint`), and overrides NOO offsets while active.
- **MTSC**
  - Reads shared gate and mapd freshness, emits `mtsc.map_target_velocities_stale` when needed.
- **Validation**
  - Follow `docs/how-to/navd_mapd_validation.md` for replay/HIL runs (still TODO to automate).

## Related Tracking

See `docs/tracking/navd_mapd_comprehensive_check.md` for current status, remaining gaps (HUD hash, gate telemetry, nav replay automation), and detailed deliverables.
