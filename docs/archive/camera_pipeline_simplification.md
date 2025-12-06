# Camera Pipeline Simplification Log

Goal: keep each camera/perception daemon self-contained while trimming obvious duplication and correctness bugs. No shared frameworks—just targeted cleanups that make the current processes easier to reason about and safer to run.

## Focus Areas

| Area | Pain Point | Action Items |
|------|------------|--------------|
| `rightd` vs `leftd` | Copy/paste drift (wrong docstring, left VIPC stream, print-based logging). | Fix naming/streams, switch to logger for consistency, drop unused imports. |
| Backend toggles | Hidden defaults; hard to see which backend is active. | Ensure each daemon logs the active backend at startup. |
| Health flags | Some daemons never reset `EOP*Available` on failure paths. | Audit each process after code churn. |

## Task Tracker

| Task | Status | Notes |
|------|--------|-------|
| Align `rightd` metadata with actual hardware (docstring, VIPC stream, logging). | ✅ done | Docstring corrected, RIGHT VIPC stream & logger output now consistent. |
| Replace stray `print` statements with structured logging in `trackd` | ✅ done | Added module logger, keeps TTC alerts + startup messages consistent. |
| Replace stray `print` statements with structured logging in `gridd` | ✅ done | Keeps daemon output uniform with others. |
| Replace stray `print` statements with structured logging in `predictd` | ✅ done | Prevents silent stdout spam during replay. |
| Replace stray `print` statements with structured logging in `leftd` | ✅ done | Runtime + test paths now use logger output; no stray stdout noise. |
| Ensure leftd/rightd cleanup resets availability and log chosen backends | ✅ done | `run()` now wraps loop in `try/finally`, and both log YOLO/depth backend choices. |
| Audit backend logging per daemon. | ✅ done | Stereo daemon now logs matcher/geometry + YOLO backend alongside side cameras. |
| Verify availability flags drop on exit (leftd/rightd/stereod). | ✅ done | All three daemons call `cleanup()` via `finally`, which clears `EOP*Available`. |

> Update this log whenever we touch the camera pipeline so we can see what changed and why.
