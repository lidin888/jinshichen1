# LCA Parity Plan (with Voice Confirmation)

Goal: bring EnhancedOpenPilot's Lane Change Assist toward the richer, mode-based behavior seen in NagasPilot while keeping the lightweight voice confirmation flow (`voice_ok`).

## Milestones
- **M1: Voice intent in place (done)**
  - `voice_ok` intent published from `voiced` on “Pilot OK / OK Pilot” (wake-free during `preLaneChange`), direction inferred via active blinker in controlsd.
- **M2: LCA state machine upgrade (in progress)**
  - Port a 4-state machine (off → pre → starting → finishing) with user modes: `NUDGE`, `AUTO_DELAY`, `AUTO_INSTANT`.
  - Add safety gates: min speed (mph), torque min/max, one-per-signal, BSM delay.
  - Thread `voice_ok` as an alternate confirmation in `preLaneChange`.
- **M3: Status/telemetry**
  - Expose richer status (state, direction, progress, reason, voice_confirmed, abort counts) to UI/logs.
- **M4: DLP-lite integration**
  - Centralize laneful/laneless/LCA selection with simple confidence gates (lane width, blindspot, road edge).
- **M5: Curve/TSC fusion (optional)**
  - Fuse vision + optional map curvature with adaptive lateral accel to set curve speed caps.

## Notes
- Keep `voice_ok` generic for any module; LCA just consumes it via blinker context.
- Maintain CPU-light voice path (wake-free confirm window; no directional phrases).
- Regen capnp bindings (`VoiceCommand.intent`) once `capnpc` is available (`scons -u cereal`).
