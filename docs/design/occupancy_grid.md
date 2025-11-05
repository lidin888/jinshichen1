# Occupancy Grid Architecture

**Status:** Draft implementation  
**Last updated:** 2025-02-16

---

## Goals
- Provide a 1×1 m top-down grid around the ego vehicle with fused obstacle and free-space information.
- Publish both occupancy probability and navigation cost layers for downstream consumers (pathd, navd, planners). See `navigation.md` for how these layers feed path adjustments.
- Fuse detections from stereo, side cameras, voxel-based unknown obstacles, tracked objects, and road boundaries.
- Maintain short-term history so transient dropouts do not instantly clear obstacles.

---

## Frame & Resolution
- Frame: ego-centric, X points right, Y points forward (matching camera `dRel`/`yRel` convention).
- Resolution: configurable, defaults to `1.0` m per cell.
- Coverage: configurable width/height (default 60 m forward × 24 m lateral ⇒ 60×24 cells).
- Origin: cell (0, 0) is the rear-left corner of the grid; metadata exposes floating origin to allow changes without recompile.

---

## Data Model
`cereal.log.OccupancyGrid` carries the fused state:

| Field | Description |
|-------|-------------|
| `timestamp` | Monotonic nanoseconds |
| `frameId` | Sequential counter (per publisher) |
| `resolution` | Cell size in meters (float) |
| `width` / `height` | Grid dimensions in cells |
| `originX` / `originY` | Offset of grid (meters) relative to ego |
| `yaw` | Heading of grid frame (radians, usually 0) |
| `decayTime` | Time constant for occupancy decay (s) |
| `layers` | List of `OccupancyGridLayer` entries described below |
| `sourceFlags` | Bitmask enumerating contributing sensors |

### Layers
Each `OccupancyGridLayer` contains:
- `name`: e.g. `"occupancy"`, `"cost"`, `"drivable"`.
- `encoding`: enum describing contents:
  - `probability` (uint8 0-255 == 0-100 % occupancy),
  - `cost` (uint16 0-65535 navigation penalty),
  - `mask` (bitmask).
- `data`: flattened row-major bytes.
- `scale` / `offset`: affine transform to recover metric value.

---

## Fusion Strategy
1. **Stereo depth (`stereoObjects`, `stereoGround`):**
   - Project voxel clusters and YOLO detections into grid cells.
   - Inflate occupied cells by object extents.
 - Add ground mask as primary free-space.
2. **Side cameras (`rearLeftObjects`, `rearRightObjects`):**
   - Blend depth estimates using per-camera biases from `trackd`.
   - Inflate laterally to cover blind-spot lane width.
3. **Tracked objects (`trackedObjects`):**
   - Use fused tracks for temporal stability & predicted positions.
   - Increase occupancy persistence.
4. **Predicted trajectories (`predictedObjects` from predictd):**
  - Raise future navigation cost along projected paths.
5. **Model outputs (`modelV2` leads, `navd` route):**
  - Seed anticipated path cost reductions/increases.
6. **PP-LiteSeg / confidence map (`stereoGround`):**
  - When available, drivable mask downsampled onto the grid to lower occupancy inside road surface.
7. **History decay:**
  - Occupancy decays toward prior after `decayTime` seconds with configurable rate.
  - Cost layer retains penalties until occupancy probability < threshold.

---

## Publication & Consumers
- New cereal service: `occupancyGrid` @ 20 Hz.
- Publisher: `gridd` daemon (`selfdrive/gridd/gridd.py`).
- Publication rate: 20 Hz to align with `trackedObjects`/`pathd` update cadence.
- Subscribers:
  - `pathd` for collision-aware path and speed adjustments (lateral bias + forward braking cues).
  - `navd` for cost-aware routing.
  - Future planners (`longitudinalPlan`, `lateralPlan`) for grid-based trajectory evaluation.

---

## Outstanding Items
1. Implement grid mapper daemon and register in `process_config`.
2. Integrate decay tuning and occupancy inflation factors per source.
3. Add unit tests for coordinate transforms and decay behaviour.
4. Extend UI debug tools to visualise the occupancy grid layers.
5. Validate bandwidth impact (grid published as ~3 KB per layer at default size).
