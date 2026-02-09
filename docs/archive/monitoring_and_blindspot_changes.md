# Monitoring & Blindspot Configuration Updates

## Summary
- Added a dedicated **Monitoring** settings panel to manage driver webcam and forward helper cameras.
- Introduced persistent params for forward-left/right camera paths and side radar CAN bus assignments.
- Default blind spot detection uses radar; forward cameras act as optional helpers for lane-change suggestions.
- Driver webcam remains the primary source for monitoring; helper cameras are manually swappable in UI.
- Side radars now decode the BSD 500 kbps word stream (see `opendbc/car/side_radar.dbc`); parsed tracks are fused into `liveTracks` and consumed by `trackd` as `radar_left`/`radar_right` sources.

## UI / UX
- **Monitoring Panel** (`Settings ➜ Monitoring`):
  - Driver webcam path editor (webcamd primary).
  - Forward left/right helper camera path editors with swap button.
  - Side radar toggle + CAN bus selectors (left/right) for 77 GHz door-mounted radars.
  - Preview placeholders for driver, forward-left, forward-right streams (future hook-up).
- Removed camera/radar path rows from the EP panel to keep monitoring controls centralized.

## Params (persistent additions)
- `EPLeftCameraDevicePath` / `EPRightCameraDevicePath`: forward helper camera paths.
- `EPSideRadarEnabled`: gate to use side-mounted radars over CAN.
- `EPSideRadarLeftBus` / `EPSideRadarRightBus`: CAN bus indices for left/right side radars.

## Defaults
- Camera env vars now use `LEFT_CAMERA` / `RIGHT_CAMERA` (legacy rear vars still fallback).
- Radar-based blind spot is default (`USE_RADAR_BLINDSPOT=1`); cameras optional.
- Side radar considered available when `EPSideRadarEnabled` is set (even without cameras).
- Voice confirmation intent `voice_ok` (wake-free “Pilot OK / OK Pilot”) is available for lane-change prompts; direction inferred from active blinkers.

## Files Touched
- `selfdrive/ui/qt/offroad/dmonitor_panel.{cc,h}` — new monitoring page.
- `selfdrive/ui/qt/offroad/settings.cc`, `selfdrive/ui/SConscript` — panel wiring.
- `selfdrive/ui/qt/offroad/eop_panel.cc` — removed monitoring rows.
- `selfdrive/leftd/leftd.py`, `selfdrive/rightd/rightd.py` — forward camera defaults, clean exit if absent.
- `system/hardware/capabilities.py` — radar-first blind spot, side radar aware.
- `common/params_keys.h` — new persistent params.
- `selfdrive/car/side_radar_config.py` — helper loader for side radar settings.

## Migration
- Schema rename completed (`leftObjects`/`rightObjects` + `VISION_STREAM_LEFT/RIGHT`, regenerated headers via `scons -u cereal`).
- All publishers/subscribers (camerad/leftd/rightd/gridd/trackd/loggerd) now use the new stream names; docs/tools reference left/right.
- Refer to `docs/left_right_refactor_plan.md` for the step-by-step checklist and update it if future follow-ups are needed.
