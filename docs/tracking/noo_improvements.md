# NOO Improvement Tracker

This document tracks ongoing work to integrate Navigation On openpilot (NOO) with EnhancedOpenpilot’s pathd/convoy stack. It records the current state, pending tasks, and rationale so incremental changes remain coordinated.

## Current Snapshot (2025-02-XX)

| Area | Status | Notes |
|------|--------|-------|
| navd + MapLibre | ✅ | FrogPilot-derived navd publishes `navInstruction`/`navRoute`. |
| Pathd nav intent parsing | ✅ | `selfdrive/pathd/intent.py` normalizes nav instructions and feeds severity-based nudges. |
| Convoy interaction | ✅ | Convoy suppresses NOO and shares blind-spot gating logic. |
| EnhancedTrajectory metadata | ✅ | Includes convoy + NOO flags plus nav intent description/severity/distance. |
| UI HUD prompt | ✅ | HUD displays nav text prompt with severity coloring. |
| Auditory alerts | ✅ | New `navSignal*`/`navTorque*` audible alerts trigger when NOO awaits driver confirmation. |
| Rear camera previews | ⏳ | Convoy camera switching implemented; NOO still needs integration. |
| Navigation path shaping | ⏳ | Only severity-based offsets; no lane-level path blending yet. |

## Improvement Backlog

1. **Camera previews for NOO lane changes**  
   - Reuse the convoy camera switching logic to show the relevant side camera when NOO requests a lane change.  
   - Add UI hints (icons/labels) to distinguish convoy vs. nav-induced previews.  

2. **Nav lane alerts in UI overlays / camera previews**  
   - ✅ Camera switching now follows pure autop intent (convoy or NOO), independent of pathd internals. Cyan accent highlights NOO; legend/tooltips still pending.  

3. **Path shaping**  
   - Extend the severity-based nudge into a distance-dependent curve (e.g., gradually ramp offset over 80 m).  
   - Optionally feed intent into a lane-graph or A* planner once map data is ready.  

4. **Convoy/nav interlock**  
   - Allow convoy to consume nav intent for fallback or routing cues (e.g., resume NOO path when convoy cancels).  

Keep this tracker updated whenever a change ships so the outstanding items stay visible.
