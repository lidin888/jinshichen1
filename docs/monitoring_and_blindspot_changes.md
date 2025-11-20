# Monitoring & Blindspot Configuration Updates

## Summary
- Added a dedicated **Monitoring** settings panel to manage driver webcam and forward helper cameras.
- Introduced persistent params for forward-left/right camera paths and side radar CAN bus assignments.
- Default blind spot detection uses radar; forward cameras act as optional helpers for lane-change suggestions.
- Driver webcam remains the primary source for monitoring; helper cameras are manually swappable in UI.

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
- `EPSideHardwareSwap`: single toggle to swap left/right assignments for side radar and helper cameras (driver webcam unaffected).

## Defaults
- Camera env vars now prefer `FRONT_LEFT_CAMERA` / `FRONT_RIGHT_CAMERA` (fallback to legacy rear vars).
- Radar-based blind spot is default (`USE_RADAR_BLINDSPOT=1`); cameras optional.
- Side radar considered available when `EPSideRadarEnabled` is set (even without cameras).

## Files Touched
- `selfdrive/ui/qt/offroad/dmonitor_panel.{cc,h}` — new monitoring page.
- `selfdrive/ui/qt/offroad/settings.cc`, `selfdrive/ui/SConscript` — panel wiring.
- `selfdrive/ui/qt/offroad/ep_panel.cc` — removed monitoring rows.
- `selfdrive/leftd/leftd.py`, `selfdrive/rightd/rightd.py` — forward camera defaults, clean exit if absent.
- `system/hardware/capabilities.py` — radar-first blind spot, side radar aware.
- `common/params_keys.h` — new persistent params.
- `selfdrive/car/side_radar_config.py` — helper loader for side radar settings.
