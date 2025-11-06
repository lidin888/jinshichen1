# Convoy & NOO Controller Interlock

This implementation log tracks the staged integration of convoy mode with Navigation On Openpilot (NOO). The goal is to let convoy shadow the lead vehicle while selectively disabling NOO navigation overlays, all without forking the existing `pathd` pipeline.

## Objectives
- Introduce a reusable `EOPNOOController` module that encapsulates NOO state, activation, and suppression flags.
- Refactor `pathd` to depend on the controller interface instead of raw parameter checks and dictionaries.
- Provide a clean suppression hook so `eop_convoy_controller` can disable NOO overlays while convoy is active and restore them afterward.
- Maintain current behavior for drivers who rely on NOO-only navigation guidance.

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
   - Have `pathd` treat both controllers as inputs, forwarding the convoy trajectory when `convoy_state.active` is true, otherwise deferring to NOO.
   - Keep the selection logic centralized so other path consumers do not need to special-case convoy vs. NOO.
6. **Controlsd Handshake**
   - Extend `convoyTrajectory` (or a dedicated capnp) with a `convoyLaneChangeHint`.
   - Teach `controlsd` to translate hints into `DesireHelper` lane-change pulses and `EopLcaController` validation while leaving longitudinal planning untouched.
   - Ensure pathd issues `abort` hints whenever convoy tracking confidence drops so `controlsd` safely cancels lane-change requests.

## Current Status
- [x] Design doc (`docs/design/eop_convoy_controller.md`) for convoy architecture.
- [x] `EOPNOOController` scaffold extracted.
- [x] `pathd` refactored to use the controller class.
- [x] `pathd` now instantiates an `EOPConvoyController` stub to suppress NOO when convoy reports active.
- [x] `selfdrive/pathd/convoy.py` stub exporting convoy state + suppression flag.
- [ ] Extend `selfdrive/pathd/convoy.py` to provide trajectory data once controlsd publishes it.
- [ ] Convoy suppression flag plumbed through controls, UI, and telemetry.
- [ ] Replay validation and unit tests in place.

## Next Steps
- Implement the controller class and integrate it into `pathd`.
- Add convoy activation state machine in `controlsd`, calling the suppression hook.
- Update documentation (`NOO_IMPLEMENTATION.md`, `SAFETY.md`) once convoy + NOO coexistence is validated.
