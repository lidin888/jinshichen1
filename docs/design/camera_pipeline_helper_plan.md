# Multi-Camera Pipeline Helper Plan

EnhancedOpenpilot’s multi-camera stack (leftd/rightd/stereod + trackd/predictd/gridd) grew quickly during the sprint to support convoy/NOO. The result is production-ready but difficult to maintain: identical code lives in multiple daemons, backend selection logic is copy-pasted, and every process re-implements the same `Params` toggles/health tracking. This document inventories the duplication and proposes **optional** reusable helpers so the camera pipeline stays modular and testable without adding hard dependencies. Each daemon must continue to run standalone; helpers are purely a code-sharing convenience.

## Observations

| Area | Evidence | Notes |
|------|----------|-------|
| **Side camera daemons** | `selfdrive/leftd/leftd.py:31-210` and `selfdrive/rightd/rightd.py:31-210` are nearly identical (param toggles, camera init, backend selection, YOLO config). | Bugs fixed in one file rarely make it to the other; even the log strings still say “Left” in `RightDFinal`. |
| **Param/availability toggles** | `trackd`, `predictd`, `gridd`, `leftd`, `rightd`, `stereod` each define `_param_enabled` / `_set_available` pairs (e.g., `predictd.py:58-82`, `gridd.py:48-74`). | Boilerplate repeats across >10 daemons. |
| **YOLO / AXCL backend management** | `_init_models`, `_run_yolo`, `_run_depth` in leftd/rightd mirror the stereo daemon’s backend wiring (see `stereod.py:16-120`). | Single bug in one backend path requires fixes in three files. |
| **Object fusion utilities** | Track propagation & camera bias logic (`trackd.py:24-160`) is tightly coupled to the daemon. gridd/predictd re-implement their own object iterators. | Makes it hard to add new camera sources. |

## Proposed Helpers

### 1. `selfdrive/camerad/side_camera_base.py` *(optional mixin)*

**Responsibilities**
- Parameter gating + availability publishing (encapsulate `_param_enabled` / `_set_available`).
- Camera open/close with restart cooldown + health map.
- VIPC buffer creation & frame ID persistence.
- Backend negotiation (AXCL vs RKNN vs CPU) and inference shims (YOLO, depth, segmentation).

**Adopters**
- `leftd` and `rightd` *may* subclass the base once parity is proven. Until then they keep their inline logic.
- Future rear camera variants can plug in when ready; no existing daemon is forced to migrate.

**Benefits**
- Single implementation for memory pressure checks, YOLO shape parsing, AXCL fallback.
- Simplifies testing: mock the base class to validate backend selection.

### 2. `selfdrive/perception/params_toggle.py` *(utility functions)*

**Responsibilities**
- Provide a `ParamToggleMixin` with `require_enabled(param_name)` and `publish_available(param_name)` helpers.
- Optionally expose a decorator for daemons to auto-exit when disabled.

**Adopters**
- Any daemon can import the helper instead of duplicating boilerplate, but the current inline checks remain valid. No process must adopt it simultaneously.

**Benefits**
- Removes dozens of lines of boilerplate; ensures availability bits are consistent (e.g., always cleared on exit).

### 3. `selfdrive/perception/vision_backends.py` *(shared runners)*

**Responsibilities**
- Shared YOLO runner interface (RKNN / AXCL / CPU) with consistent preprocessing (RGA, resize).
- Depth/segmentation runners with caching and watchdog timers.

**Adopters**
- Side cameras and stereod can opt-in per backend. For example, `leftd` might use the YOLO wrapper while keeping its custom depth path until tested.

**Benefits**
- When we swap in a new YOLO model or update AXCL APIs, we touch one module.
- Simplifies telemetry (fps, inference time) by centralizing counters.

### 4. `selfdrive/perception/object_utils.py` *(shared math)*

**Responsibilities**
- Track propagation (`_propagate_unmatched_track` currently in `trackd.py:24-52`).
- Camera bias load/save helpers.
- Common object conversions (CameraObject → Grid footprint, TrackedObject → PredictedObject seed).

**Adopters**
- Track/predict/grid daemons can migrate helper-by-helper; existing inline functions stay as fallbacks.

**Benefits**
- Unlocks unit tests for bias math and prediction seeding without instantiating the full daemon.

## Roadmap

| Step | Description |
|------|-------------|
| 1 | Introduce `ParamToggleMixin` and migrate *one* daemon (predictd or gridd) as a pilot while others keep their inline code. |
| 2 | Extract YOLO/depth runners into `vision_backends.py`, but let each daemon toggle adoption independently (env flag or try/import). |
| 3 | Create `SideCameraBase`; run leftd/rightd in dual mode (legacy path by default, base class behind a param) until validation is complete. |
| 4 | Move `_propagate_unmatched_track`/bias helpers into `object_utils.py`, but keep wrappers so legacy callers can stay unchanged during rollout. |
| 5 | (Optional) Share voxel/footprint constants between gridd and future nav-intent planner once they can import the helper safely. |

Each step should land with unit or replay coverage (e.g., `selfdrive/leftd/tests` for backend selection, `selfdrive/controls/tests/test_trackd.py` for bias math).

## Notes
- The new `blindspot.check_lane_change_safety` module already demonstrates the value of shared helpers—reuse the same pattern here.
- Keep helpers ASCII-only and free of hardware-specific imports so they can be tested on dev machines.
- When splitting files, update `docs/tracking/nav_convoy_tracking.md` to reflect the new milestones.
