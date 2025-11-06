# Pathd Module Overview

`selfdrive/pathd` hosts EnhancedOpenpilot's trajectory adjustment pipeline. The folder groups the policy-friendly path daemon (`pathd.py`) with two lightweight controllers that layer extra behaviour on top of the upstream `modelV2` policy curve.

## Core Components

| Component | Role | Key Inputs | Key Outputs |
|-----------|------|------------|--------------|
| `pathd.py` (`StarD`) | Central orchestrator that fuses neural trajectory, convoy offsets, NOO hints, occupancy grids, and SOC lateral bias | `modelV2`, `trackedObjects`, `predictedObjects`, `occupancyGrid`, `carState`, params | `enhancedTrajectory` (base path, lateral & speed adjustments, metadata flags) |
| `convoy.py` (`EOPConvoyController`) | Lead-follow controller triggered by a steering-wheel button; shadows current lead vehicle | CAN button events, tracked object lists, blinkers, torque, params | Convoy offset and gating flags (e.g. `suppressed_noo`, `convoyRequiresSignal`) |
| `noo.py` (`EOPNOOController`) | Navigation On Openpilot state tracker; replays FrogPilot-style gating for navd maneuvers | `navInstruction`, params | Structured navigation state (turn direction, lane-change requirement, suppression flag) |

### Message & Process Interactions

```
trackd / predictd ──►
                    │
occupancyGrid  ──►  │
                    │
navd (navInstruction) ─► NOO controller ─┐
                                         │
carState + buttonEvents ─► Convoy controller ─┤
                                             │
modelV2 ─────────────────────────────────────┼─► pathd (StarD) ─► enhancedTrajectory
SOC params ──────────────────────────────────┘

enhancedTrajectory metadata (convoy*, noo*, soc*, grid*) feeds:
  • controlsd via longitudinal/lat planners
  • UI for prompts, lane-change toasts, camera previews
```

## Selective Overlay Philosophy

- **Policy-first**: `modelV2` remains the authoritative trajectory. Pathd adds corrections through `lateralAdjustment` and `speedAdjustment` fields only when confidence checks pass.
- **Mutually exclusive overlays**: Convoy suppresses NOO whenever it enters `ARMING`, `TRACKING`, or `HOLD`, ensuring nav cues never steer during a lead-follow session.
- **Rule-based gating**: Both controllers rely on deterministic checks (blind-spot coverage, driver torque, steering angle guards) rather than ML heuristics, keeping behaviour predictable.

### Behaviour Table

| Scenario | Convoy State | NOO State | SOC | Result |
|----------|--------------|-----------|-----|--------|
| Default cruise | `INACTIVE` | Enabled when navd valid | Guarded by steering-angle gate | Navigation hints bias path (if safe) |
| Convoy button (lead present) | `TRACKING` | Suppressed | Steering guard still active | Lead lateral offset replaces nav hints |
| Lead lost (handoff) | `HOLD` → `INACTIVE` | Suppression clears automatically | SOC resumes normal bias | Path reverts to policy + NOO if available |
| Tight turn (>12.5° steering) | Any | Any | Disabled by SOC guard | Avoids over-biasing during sharp turns |

## Configuration & Params

| Param | Purpose | Location |
|-------|---------|----------|
| `EOPConvoyEnabled` | Enables convoy button feature | `common/paramsd.py` |
| `EOPNOOEnabled` | Toggles NOO gating | `selfdrive/pathd/noo.py` |
| `EOPSOCEnabled` | Enables Smart Offset Controller lateral bias | `pathd.py` SOC block |

## Implementation Notes

- **SOC Guardrail**: Convoy and NOO share the same SOC instance. Steering-angle guard (±12.5°) is enforced inside `compute_smart_offset`, so pathd callers need no extra logic.
- **Blind-spot helper**: Lane-change safety checks now live in `selfdrive/pathd/blindspot.py`, giving convoy, NOO, and future nav nudges a single API for side-camera + predictd gating.
- **Navigation intent parsing**: Incoming `navInstruction` messages are normalized by `selfdrive/pathd/intent.py` before NOO consumes them, so every overlay sees the same maneuver metadata (direction, severity, lane-change requirement). These details are forwarded on `enhancedTrajectory` so UI/alerts share the same source.
- **NOO severity nudges**: When NOO requests a lane change and passes all confirmations, severity-based offsets (immediate/near/far) are applied on top of SOC + convoy offsets to gently bias the trajectory.
- **Freshness Checks**: Pathd tracks model age (`MAX_MODEL_AGE = 0.5s`) and occupancy grid staleness (`GRID_STALE_TIMEOUT = 0.5s`) to prevent stale data from influencing the path.
- **Metadata Contract**: `enhancedTrajectory` includes flags (`convoyRequiresSignal`, `nooRequiresTorque`, etc.) consumed by `controlsd` and UI. Keep new features aligned with this schema to ensure downstream compatibility.

## Extensibility Guidelines

1. **Policy-aligned enhancements**: Bias the neural path; avoid wholesale replacement. Supplementary planners (e.g., map-based curvature) should feed into `lateralAdjustment`.
2. **Respect suppression rules**: New modules must honour convoy suppression so lead-follow remains authoritative when active.
3. **UI hooks**: When adding metadata, update on-road widgets (Qt UI) to reflect requirements (torque, blinkers, camera previews) and maintain rider awareness.

Refer to `docs/design/eop_convoy_controller.md` and `docs/enhanced/CONVOY_NOO_INTERLOCK.md` for deeper design rationale, safety casing, and integration history.
