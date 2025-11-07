# NOO Improvement Tracker

This document tracks ongoing work to integrate Navigation On openpilot (NOO) with EnhancedOpenpilot’s pathd/convoy stack. It records the current state, pending tasks, and rationale so incremental changes remain coordinated.

## Current Snapshot (2025-02-XX)

| Area | Status | Notes |
|------|--------|-------|
| navd + MapLibre | ✅ | navd is publishing and MapLibre renderer now mirrors FrogPilot behaviour on-road. |
| Pathd nav intent parsing | ✅ | `selfdrive/pathd/intent.py` normalizes nav instructions and feeds severity-based nudges. |
| Convoy interaction | ✅ | Convoy suppresses NOO and shares blind-spot gating logic. |
| EnhancedTrajectory metadata | ✅ | Includes convoy + NOO flags plus nav intent description/severity/distance. |
| UI HUD prompt | ✅ | HUD displays nav text prompt with severity coloring. |
| Auditory alerts | ✅ | New `navSignal*`/`navTorque*` audible alerts trigger when NOO awaits driver confirmation. |
| Rear camera previews | 🟡 in progress | Side-camera previews fire on stalk input; need NOO/convoy intent-driven previews before stalk confirmation. |
| Navigation path shaping | 🟡 in progress | Distance-based lane-change ramp merged; lane-level path blending still pending. |

## Improvement Backlog

1. **NOO lane-change offset generator**  
   - ✅ Replace the fixed severity offset with a distance-based ramp (0–120 m horizon) and share the signal → torque → blind-spot gating helper with convoy.  
   - ⏳ Wire the richer metadata into UI prompts/camera previews so drivers see the nav request before the stalk input.  

2. **Camera previews for NOO lane changes**  
   - Trigger side-camera previews when NOO raises a lane-change hint (even before stalk confirmation) and add UI affordances to distinguish nav vs. convoy previews.  

3. **MapLibre/navRoute overlays**  
   - Render navRoute geometry in the on-road UI, validate tile loading, and surface Mapbox attribution before marking the nav stack as production ready.  

4. **Convoy/nav interlock**  
   - Allow convoy to consume nav intent for fallback or routing cues (e.g., resume NOO path when convoy cancels).  

Keep this tracker updated whenever a change ships so the outstanding items stay visible.
