# Convoy & NOO Controller Interlock

This implementation log tracks the staged integration of convoy mode with Navigation On Openpilot (NOO). The goal is to let convoy shadow the lead vehicle while selectively disabling NOO navigation overlays, all without forking the existing `pathd` pipeline.

## Objectives
- Stay compatible with upstream openpilot navigation (commit `97db26b6a` – the last revision before NOO removal) so navd/navInstruction wiring matches best‑in‑class behavior.
- Adopt FrogPilot/DragonPilot rule-based overlays (no navmodeld dependency) to keep maintenance simple and avoid AI tuning.
- Introduce a reusable `EOPNOOController` module that encapsulates NOO state, activation, and suppression flags.
- Provide a clean suppression hook so `eop_convoy_controller` can disable NOO overlays while convoy is active and restore them afterward.
- Maintain current behavior for drivers who rely on NOO-only navigation guidance.
- Source convoy trajectories from existing perception (`radarState`, `trackd`, `predictd`) to avoid adding path-generation logic inside `controlsd`.

## Migration Plan
1. **Controller Extraction**
   - Create `selfdrive/pathd/noo.py` with an `EOPNOOController` class.
   - Migrate NOO state tracking, param watching, and navigation message parsing into the class.
   - Ensure the public state includes `active`, `suppressed`, and `navigation_available`.
2. **Pathd Refactor**
   - Replace inline NOO state in `pathd.py` with an instance of `EOPNOOController`.
   - Update trajectory generation to read from the controller’s public state.
   - Preserve all existing SOC, speed reduction, and safety logic (regression-free baseline).
3. **Convoy Suppression Hook**
   - Add `set_suppressed(True/False)` to `EOPNOOController`.
   - Allow convoy mode to assert suppression when tracking a lead.
   - Surface suppression status in `convoyState` telemetry.
4. **Integration & Validation**
   - Update `compute_speed_reduction_with_nav` to respect the suppression flag.
   - Replay navigation-heavy routes to verify NOO behavior is unchanged when convoy is inactive.
   - Add regression tests for NOO activation, suppression, and fallback.
5. **Shared Pathd Consumer**
   - Introduce `selfdrive/pathd/convoy.py` with a mirrored interface (e.g., `get_state()` / future `get_trajectory()`).
   - Have `pathd` treat both controllers as inputs, emitting convoy-aligned `enhancedTrajectory` data when `convoy_state.active` is true, otherwise deferring to NOO / stock model paths.
   - Keep the selection logic centralized inside `pathd` so downstream modules (controlsd) continue consuming a single `enhancedTrajectory` topic.
6. **Alerting & UI (no controlsd edits)**
   - Extend `enhancedTrajectory` metadata with convoy (`convoyLaneChangeHint`, `convoyRequiresSignal`, `convoyRequiresTorque`, `convoyBlocked`) and NOO (`nooLaneChangeHint`, `nooRequiresSignal`, `nooRequiresTorque`, `nooBlocked`) hints.
   - Surface driver prompts (turn stalk confirmation) through existing event/UI channels rather than modifying controlsd logic.
   - Ensure pathd issues `abort` hints whenever convoy tracking confidence drops so alerts can be cleared safely.

## Current Status
- [x] Design doc (`docs/design/eop_convoy_controller.md`) for convoy architecture.
- [x] `EOPNOOController` scaffold extracted.
- [x] `pathd` refactored to use controller classes with rule-based overlays.
- [x] `selfdrive/pathd/convoy.py` emitting convoy offsets/signal requirements.
- [ ] UI / alert surfacing for convoy lane-change confirmation.
- [ ] Replay validation and unit tests in place.

## Next Steps
- Surface convoy/NOO lane-change prompts in the UI (read enhancedTrajectory metadata and reuse existing alert pipeline).
- Run replay/HIL validation to tune thresholds for convoy and NOO lane-change distances.
- Update `SAFETY.md` once validation confirms coexistence and driver confirmation workflow.
