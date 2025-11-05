# Navigation on openpilot

This document outlines how navigation data is generated, consumed, and translated into actionable trajectory adjustments within EnhancedOpenpilot.

## Components
- `selfdrive/navd/navd.py` fetches Mapbox directions, maintains the active route, and publishes `navInstruction`, `navRoute`, and `navigationData` messages.
- `selfdrive/gridd/` fuses stereo and side camera detections into the `occupancyGrid`, providing geometric context (free space, obstacles, costs).
- `selfdrive/pathd/pathd.py` listens to `trackedObjects`, `navigationData`, and `occupancyGrid` to produce `enhancedTrajectory` overlays (lateral offsets, slowdown cues) without modifying core planners.
- `selfdrive/controls/` consumes `enhancedTrajectory` opportunistically; if the signal is absent or stale, stock `modelV2` paths are used.

## Data Flow
```
navd (navigationData, navRoute, navInstruction)
            │
            ▼
gridd (occupancyGrid) ──▶ pathd ──▶ enhancedTrajectory ──▶ controlsd / planners
            │                                             ▲
            └──── trackedObjects, sensor feeds ───────────┘
```

1. navd exposes turn-by-turn context (distance to maneuver, speed limits, intersection metadata).
2. gridd tracks environment state (per-cell probabilities, cost layers) using camera detections.
3. pathd cross-references navigation intent with obstacle grids and generates safe offsets or speed reductions.
4. controlsd integrates those adjustments when lateral control is active; otherwise it falls back to the model trajectory.

## Guidelines for Contributors
- Prefer enhancing navd to align with upstream FrogPilot/SunnyPilot message schemas rather than introducing new services.
- Keep pathd focused on trajectory adaptation; publish any additional signals through `enhancedTrajectory` or new cereal messages if justified.
- When adding map-aware behaviors, update both navd (for intent) and gridd (for environment data) instead of bypassing existing modules.
- Document new navigation features here and mirror any schema changes in `docs/contributing/repo_guidelines.md` so onboard contributors stay aligned.
