# DLP / TSC / DEM Parity Plan

NagasPilot ships a family of `np_*_controller.py` modules (Dynamic Lane Profile, Turn Speed Controller, Delay/Energy Management, ALCC, etc.) that provide a richer, mode-based experience. This document tracks how we bring EnhancedOpenPilot toward the same feature level while keeping our wake-free `voice_ok` confirmation and lighter architecture.

## DLP (Dynamic Lane Profile)

| Milestone | Status | Notes |
|-----------|--------|-------|
| **D1 – Mode parity**: port NP's laneful/laneless/LCA mode selection (user override + AUTO curves) into `EopDlpController`. | 🔄 | Extend DLP mode param, add skip logic, align thresholds with NP defaults. |
| **D2 – User intention hooks**: expose left/right intention state (NP's `LCUserIntention`) so `modeld`/pathd know when LCA is pending. | ⬜ | Feed signals from blinkers/LCA controller into DLP status, log to UI. |
| **D3 – ALCC integration**: allow DLP to drive standalone steering-only/full-control modes (like `np_alcc_controller`). | ⬜ | Define `EPALCCMode`, brake response modes, tie into existing `EopAlccController`. |

## TSC (Turn Speed Controller)

| Milestone | Status | Notes |
|-----------|--------|-------|
| **T1 – Vision + map fusion**: match `np_tsc_controller` by combining model curvature with optional mapd/OSM curves when available. | ⬜ | Add fusion block with fallback (vision-only if no map). |
| **T2 – Self-learning lat accel**: learn per-vehicle comfortable lateral acceleration and feed into speed cap. | ⬜ | Persist learned value via Params, cap at safety margins. |
| **T3 – Telemetry/logging**: surface map vs vision vs learned contributions for debugging. | ⬜ | Publish in `tscStatus` and log to UI/blackbox. |

## DEM / trip / ancillary controllers

| Milestone | Status | Notes |
|-----------|--------|-------|
| **E1 – Delay/Energy Management (DEM)**: evaluate NP's np_dem controller (charging/thermal scheduling) and decide scope for EP. | 🔄 | Document required sensors/params before coding. |
| **E2 – Trip metrics / beeps**: review `np_trip_controller` and `np_beep_controller`; determine which features add value (trip summary, safety chimes). | ⬜ | Implement minimal trip summary + optional chime hooks. |

## Voice intent alignment

- `voice_ok` remains the generic confirmation intent (neutral “Pilot OK / OK Pilot”). DLP/LCA/TSC/DEM should treat it as a common confirmation path where relevant (e.g., lane change, upcoming slow-down prompt).
- Keep the wake-free confirm window short and CPU-light.

## Next Steps

1. Finish LCA parity (see `docs/LCA_PARITY_PLAN.md`) to stabilize the state machine.
2. Start **D1** by extending `EopDlpController` with explicit LANEFUL/LANELESS/AUTO modes and NP-style AUTO heuristics.
3. Implement TSC fusion (**T1**) once DLP enhancements are in review; add DEM/trip planning afterward.
