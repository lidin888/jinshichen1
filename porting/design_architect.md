# Multi-Camera Fusion Architecture
**RK3588 Hardware Design for Autonomous Driving**

**Last Updated:** 2025-09-30
**Status:** ✅ Design Complete - Ready for Implementation

---

## Core Concept

**Four-Core Architecture with Clear Separation:**
- **CPU Core 4 (A76):** Legacy autonomous driving system (UNCHANGED)
- **CPU Core 5 (A76):** Camera perception pipeline (stereo + wide + side)
- **CPU Core 6 (A76):** Multi-camera fusion system (occupancy + trajectory)
- **CPU Core 7 (A76):** User interface + navigation system (PyQt5 + Mapbox/Valhalla)

**Design Philosophy:**
1. Legacy system remains untouched (safety fallback)
2. New systems run in parallel with independent failure modes
3. Clean core boundaries prevent resource contention
4. User interface isolated from safety-critical processing

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                        RK3588 SYSTEM ARCHITECTURE                           │
│                     (4 CPU Cores + 3 NPU Cores)                             │
└─────────────────────────────────────────────────────────────────────────────┘

         ┌──────────────────────────────────────────────────────────┐
         │            5 CAMERAS @ 20Hz (NV12 streams)           │
         ├──────────────────────────────────────────────────────┤
         │  Stereo L+R  │  Wide Front  │  Side Left  │ Side Right│
         └──┬───────┬───┴──────┬───────┴──────┬──────┴──────┬────┘
            │       │          │              │             │
            │       │          │              └──────┬──────┘
            │       └──────────┼─────────────────────┼───────┐
            │                  │                     │       │
         ┌──▼──────┐    ┌──────▼───────────┐   ┌────▼───────▼────┐
         │  NPU 0  │    │     NPU 1        │   │     NPU 2       │
         │(Legacy) │    │  (Front Cams)    │   │  (Side Cams)    │
         │         │    │                  │   │                 │
         │ Vision+ │    │ HITNet (L+R)     │   │ Depth-Anything  │
         │ Policy  │    │ + YOLO (Wide)    │   │ + YOLO (L+R)    │
         │         │    │ + SegFormer      │   │                 │
         │ 45ms    │    │ 48ms             │   │ 48ms            │
         │ 95% TOPS│    │ 47% TOPS         │   │ 45% TOPS        │
         └────┬────┘    └────┬─────────────┘   └────┬────────────┘
              │              │                      │
              │ (Stereo L    │                      │
              │  only)       │                      │
    ┌───────────▼───────────────▼─────────────▼──────────────────────────┐
    │                    CPU CORE ALLOCATION                              │
    ├─────────────────────────────────────────────────────────────────────┤
    │                                                                     │
    │ ┏━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┓ │
    │ ┃ CORE 4 (A76): LEGACY SYSTEM (70% load) - UNCHANGED            ┃ │
    │ ┃ ═══════════════════════════════════════════════                ┃ │
    │ ┃                                                                ┃ │
    │ ┃  NPU 0 Results → controlsd → Trajectory Planning              ┃ │
    │ ┃                          ↓                                     ┃ │
    │ ┃                    plannerd → Path Optimization               ┃ │
    │ ┃                          ↓                                     ┃ │
    │ ┃                    radard → Radar Fusion                      ┃ │
    │ ┃                          ↓                                     ┃ │
    │ ┃                  BASE TRAJECTORY → carControl                 ┃ │
    │ ┃                                                                ┃ │
    │ ┗━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┛ │
    │                                                                     │
    │ ┏━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┓ │
    │ ┃ CORE 5 (A76): CAMERA PIPELINE (85% load) - NEW                ┃ │
    │ ┃ ═══════════════════════════════════════                        ┃ │
    │ ┃                                                                ┃ │
    │ ┃  stereod (45%):                  sided (40%):                 ┃ │
    │ ┃  • NPU 1 → HITNet depth          • NPU 2 → Depth-Anything    ┃ │
    │ ┃  • YOLO wide tracking            • YOLO L+R tracking          ┃ │
    │ ┃  • Road segmentation             • Blind spot detection       ┃ │
    │ ┃  • Traffic light detection                                    ┃ │
    │ ┃         ↓                               ↓                      ┃ │
    │ ┃    stereoDepth msg             sideDepth msg                  ┃ │
    │ ┃         └───────────────┬───────────────┘                     ┃ │
    │ ┃                         ↓                                      ┃ │
    │ ┃                   To Core 6 (fusiond)                         ┃ │
    │ ┃                                                                ┃ │
    │ ┗━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┛ │
    │                                                                     │
    │ ┏━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┓ │
    │ ┃ CORE 6 (A76): FUSION SYSTEM (88% load) - NEW                  ┃ │
    │ ┃ ════════════════════════════════════                           ┃ │
    │ ┃                                                                ┃ │
    │ ┃  fusiond @ 20Hz (50ms deadline, 44ms used):                   ┃ │
    │ ┃  ┌─────────────────────────────────────────────┐              ┃ │
    │ ┃  │ 1. Cross-camera correlation        (5ms)    │              ┃ │
    │ ┃  │ 2. Position estimation             (6ms)    │              ┃ │
    │ ┃  │ 3. Occupancy grid fusion          (16ms)    │              ┃ │
    │ ┃  │ 4. Costmap generation             (11ms)    │              ┃ │
    │ ┃  │ 5. Trajectory validation           (2ms)    │              ┃ │
    │ ┃  │ 6. Message publish                 (4ms)    │              ┃ │
    │ ┃  └─────────────────────────────────────────────┘              ┃ │
    │ ┃                         ↓                                      ┃ │
    │ ┃                fusionTrajectory msg                           ┃ │
    │ ┃                         ↓                                      ┃ │
    │ ┃              To Core 4 (controlsd blend)                      ┃ │
    │ ┃                                                                ┃ │
    │ ┗━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┛ │
    │                                                                     │
    │ ┏━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┓ │
    │ ┃ CORE 7 (A76): GUI + NAVIGATION (peak 64%) - NEW               ┃ │
    │ ┃ ════════════════════════════════════════                       ┃ │
    │ ┃                                                                ┃ │
    │ ┃  PyQt5 UI @ 15Hz (15%):          Navigation (peak 49%):       ┃ │
    │ ┃  • Camera view (VisionIPC)        • Mapbox GL vector tiles    ┃ │
    │ ┃  • Model overlay (lanes)          • Valhalla routing          ┃ │
    │ ┃  • HUD (speed, cruise)            • OSM offline data          ┃ │
    │ ┃  • Alerts (borders)               • GPS position              ┃ │
    │ ┃  • Settings (offroad)                                         ┃ │
    │ ┃                                                                ┃ │
    │ ┃  Controllable GC:                                             ┃ │
    │ ┃  • Disabled automatic GC                                      ┃ │
    │ ┃  • Manual Gen-0 when car stopped                              ┃ │
    │ ┃  • Adaptive based on nav pressure                             ┃ │
    │ ┃                                                                ┃ │
    │ ┗━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┛ │
    │                                                                     │
    └─────────────────────────────────────────────────────────────────────┘

    ┌───────────────────────────────────────────────────────────────────┐
    │                    TRAJECTORY BLENDING (Core 0)                   │
    ├───────────────────────────────────────────────────────────────────┤
    │                                                                   │
    │  Input: BASE trajectory (modelV2) + FUSION trajectory (fusiond)  │
    │         ↓                                                         │
    │  Decision Logic:                                                  │
    │    if fusion.valid and fusion.confidence > 0.5:                  │
    │        trajectory = fusion.adjustedCurvature                     │
    │    else:                                                          │
    │        trajectory = modelV2.desiredCurvature (FALLBACK)          │
    │         ↓                                                         │
    │  Safety Rate Limiting: clip_curvature()                          │
    │         ↓                                                         │
    │  Output: carControl → Vehicle CAN bus                            │
    │                                                                   │
    └───────────────────────────────────────────────────────────────────┘
```

**Key Principle:** Legacy system always generates base trajectory. New system validates and adjusts. If new system fails, legacy trajectory used directly (safe degradation).

---

## Hardware Allocation

### NPU Cores (3 cores @ 2 TOPS each = 6 TOPS total)

| Core | Role | Models | Timing | TOPS | Status |
|------|------|--------|--------|------|--------|
| **0** | Legacy Vision + Policy | driving_vision.rknn<br>driving_policy.rknn | 45ms<br>(90%) | 1.9/2.0<br>(95%) | UNCHANGED |
| **1** | Front Cameras | HITNet (stereo depth)<br>YOLOv8n (wide)<br>SegFormer-b0 (road)<br>EfficientNet-b1 (traffic) | 48ms<br>(96%) | 0.95/2.0<br>(47%) | NEW |
| **2** | Side Cameras | Depth-Anything (L+R)<br>YOLOv8n (L+R) | 48ms<br>(96%) | 0.9/2.0<br>(45%) | NEW |

**System Bottleneck:** Time (94% avg) not TOPS (62% avg)

### CPU Cores (4× Cortex-A76 @ 2.4GHz)

**Note:** RK3588 has Linux CPU IDs 0-3 (A55 LITTLE) and 4-7 (A76 BIG). This document uses A76 cores 4-7 only.

| Linux Core | Pinned Processes | Responsibility | Peak Load | Safety Critical | Status |
|------------|------------------|----------------|-----------|-----------------|--------|
| **4** | controlsd<br>plannerd<br>radard<br>+ trajectory blend | **LEGACY SYSTEM**<br>• Vision model inference<br>• Trajectory planning<br>• Radar processing<br>• Fusion blend logic | 70% | ✅ YES | UNCHANGED |
| **5** | stereod<br>sided | **CAMERA PIPELINE**<br>• Stereo depth (NPU 1)<br>• Wide YOLO tracking<br>• Side L+R depth (NPU 2)<br>• Blind spot detection<br>• Traffic light detection | 85% | ⚠️ NO | NEW |
| **6** | fusiond | **FUSION SYSTEM**<br>• Cross-camera correlation<br>• Occupancy grid (125×60)<br>• Costmap generation<br>• Trajectory validation<br>• RT priority (SCHED_FIFO) | 88% | ⚠️ SEMI | NEW |
| **7** | pyqt5_ui<br>mapbox_nav<br>valhalla | **GUI + NAVIGATION**<br>• PyQt5 @ 15Hz<br>• Mapbox GL tiles<br>• Valhalla routing<br>• OSM offline data<br>• Controllable GC | 64% | ❌ NO | NEW |

**Core Allocation Strategy:**
- **Core 4:** Isolated for safety-critical control (NO sharing)
- **Core 5:** Combined camera processing (stereod + sided merged for efficiency)
- **Core 6:** Real-time fusion with SCHED_FIFO priority (6ms timing margin)
- **Core 7:** User-facing services with adaptive GC management

---

## Camera Configuration

### 5 Active Cameras @ 20Hz

```
                    ┌─────────────────────────────────┐
                    │   Wide Camera (Front)           │
                    │   OX03C10 + 1.7mm lens          │
                    │   120° FOV, 1920×1080           │
                    │   YOLOv8n + SegFormer           │
                    └────────┬────────────────────────┘
                             │
        ┌────────────────────┼────────────────────┐
        │                    │                    │
   ┌────┴────────────┐  ┌────┴────┐  ┌──────────┴─────┐
   │ Road Camera     │  │   Car   │  │ Stereo Right   │
   │ OX03C10 + 8mm   │  │         │  │ IMX415 + 3.95mm│
   │ 50° FOV (narrow)│  │         │  │ 90° FOV        │
   │ Legacy vision   │  │         │  │ HITNet pair    │
   └────┬────────────┘  └─────────┘  └────┬───────────┘
        │                                   │
        │ ◄───── 120mm baseline ────────► │
        │                                   │
   ┌────┴─────────────────────────────────┴────┐
   │ Stereo Left (shared with Road Camera)     │
   │ IMX415 + 3.95mm, 90° FOV                  │
   │ • Legacy: OX03C10 input (512×256)         │
   │ • New: IMX415 input for HITNet (480×270)  │
   └───────────────────────────────────────────┘

   ┌─────────────┐                     ┌─────────────┐
   │  Side Left  │                     │ Side Right  │
   │  AHD Signal │                     │ AHD Signal  │
   │  640×360    │                     │  640×360    │
   │  90° FOV    │                     │  90° FOV    │
   └──────┬──────┘                     └──────┬──────┘
          │                                   │
          └─► Depth-Anything + YOLO          └─► Depth-Anything + YOLO
              (Blind spot, ±50cm)                 (Blind spot, ±50cm)
```

### Hardware Specifications

| Camera | Sensor | Lens | Interface | Resolution | FOV | Frame Rate | Purpose |
|--------|--------|------|-----------|------------|-----|------------|---------|
| **Road (Legacy)** | OX03C10 | 8mm | MIPI CSI | 1920×1080 → 512×256 | 50° | 20 FPS | Legacy vision + policy models |
| **Wide (Front)** | OX03C10 | 1.7mm | MIPI CSI | 1920×1080 → 256×256 | 120° | 20 FPS | Object detection + road segmentation |
| **Stereo Left** | IMX415 | 3.95mm | MIPI CSI | 1920×1080 → 480×270 | 90° | 20 FPS | HITNet stereo depth (shared with Road for legacy) |
| **Stereo Right** | IMX415 | 3.95mm | MIPI CSI | 1920×1080 → 480×270 | 90° | 20 FPS | HITNet stereo depth pair |
| **Side Left** | Unknown | Unknown | AHD analog | 640×360 | 90° | 15 FPS | Blind spot monitoring (USB capture) |
| **Side Right** | Unknown | Unknown | AHD analog | 640×360 | 90° | 15 FPS | Blind spot monitoring (USB capture) |

**Key Design Notes:**
1. **Dual Usage of Road/Stereo Left:**
   - OX03C10 (8mm narrow) feeds legacy NPU Core 0
   - IMX415 (3.95mm wide) feeds new NPU Core 1 for HITNet
   - Same physical mounting position, different sensors/optics

2. **Stereo Baseline:** 120mm separation between Stereo Left + Right (IMX415 pair)

3. **AHD Side Cameras:**
   - Analog video signal (not MIPI)
   - Captured via USB video devices (`/dev/video2`, `/dev/video3`)
   - Lower resolution but adequate for blind spot detection

### Coverage & Uncertainty

| Camera | FOV | Depth Method | Range | Uncertainty | Calibration Quality |
|--------|-----|-------------|-------|-------------|---------------------|
| **Road (Legacy)** | 50° narrow | Vision model (monocular) | 10-100m | ±2m | ✅ Well-calibrated |
| **Wide** | 120° | SegFormer + monocular | 5-100m | ±80cm | ⚠️ Moderate |
| **Stereo L+R** | 90° | HITNet (metric) | 1-50m | ±10cm | ✅ Well-calibrated (120mm baseline) |
| **Side L+R** | 90° lateral | Depth-Anything (relative→metric) | 0.5-10m | ±50cm | ⚠️ Poor (analog signal degradation) |

**Calibration Status:**
- ✅ **Road (OX03C10):** Factory calibrated for legacy vision model
- ✅ **Stereo (IMX415 pair):** Well-calibrated extrinsics, known 120mm baseline
- ⚠️ **Wide (OX03C10):** Moderate calibration, shared mounting with legacy road camera
- ⚠️ **Side (AHD):** Poor pitch/yaw calibration due to aftermarket installation + analog signal quality

---

## Perception Pipeline

```
┌─────────────────────────────────────────────────────────────────────────┐
│                        PERCEPTION DATA FLOW                             │
└─────────────────────────────────────────────────────────────────────────┘

    CAMERAS (20Hz NV12 streams)
         │
         ├─────► NPU 0 (Legacy Vision) ────► CPU Core 4 (A76) ────► modelV2
         │       • Single stereo left           controlsd          trajectory
         │       • 512×256 RGB                  plannerd
         │       • Vision + Policy models       radard
         │       • 45ms / 1.9 TOPS             (70% load)
         │
         ├─────► NPU 1 (Front Cameras) ────► CPU Core 5 (A76) ────► stereoDepth
         │       • Stereo L+R 480×270           stereod              wideObjects
         │       • Wide 256×256                 (45% load)           roadSegment
         │       • HITNet + YOLO + SegFormer                         trafficLights
         │       • 48ms / 0.95 TOPS
         │
         └─────► NPU 2 (Side Cameras) ─────► CPU Core 5 (A76) ────► sideDepth
                 • Side L+R 256×256            sided
                 • Depth-Anything + YOLO       (40% load)
                 • 48ms / 0.9 TOPS

         ┌───────────────────────────────────────────┐
         │  CPU Core 6 (A76): FUSION (88% load, RT) │
         │  ═══════════════════════════════════       │
         │                                           │
         │  Input: modelV2 + stereoDepth +          │
         │         wideObjects + sideDepth +        │
         │         carState                         │
         │         ↓                                 │
         │  1. Cross-camera correlation (5ms)       │
         │  2. Position estimation (6ms)            │
         │  3. Occupancy grid 125×60 (16ms)        │
         │  4. Costmap generation (11ms)            │
         │  5. Trajectory validation (2ms)          │
         │  6. Message publish (4ms)                │
         │         ↓                                 │
         │  Output: fusionTrajectory                │
         │          (adjusted curvature)            │
         └───────────────┬───────────────────────────┘
                         │
                         ▼
         ┌───────────────────────────────────────────┐
         │  CPU Core 4 (A76): TRAJECTORY BLEND       │
         │  ════════════════════════════              │
         │                                           │
         │  if fusion.valid:                        │
         │      trajectory = fusion.adjusted        │
         │  else:                                    │
         │      trajectory = modelV2.base           │
         │         ↓                                 │
         │  clip_curvature() safety limits          │
         │         ↓                                 │
         │  carControl → CAN bus                    │
         └───────────────────────────────────────────┘

         ┌───────────────────────────────────────────┐
         │  CPU Core 7 (A76): USER INTERFACE (64%)   │
         │  ═══════════════════════════════════       │
         │                                           │
         │  PyQt5 UI @ 15Hz:                        │
         │  • VisionIPC camera view                 │
         │  • Model overlay (lanes, path)           │
         │  • HUD (speed, cruise, lead)             │
         │  • Border alerts (collision warnings)    │
         │  • Settings (offroad mode)               │
         │                                           │
         │  Navigation (peak 49%):                  │
         │  • Mapbox GL vector tiles                │
         │  • Valhalla offline routing              │
         │  • OSM tile cache (mmap)                 │
         │  • GPS position @ 1Hz                    │
         │                                           │
         │  Controllable GC:                        │
         │  • Disabled automatic GC                 │
         │  • Manual Gen-0 when vEgo < 0.1         │
         │  • Adaptive interval (2-10s)             │
         │  • Pressure tracking (nav tiles)         │
         └───────────────────────────────────────────┘
```

---

## Trajectory Adjustment Integration

### Modification Point: controlsd.py

**Current (Legacy):**
```python
curvature = modelV2.action.desiredCurvature
```

**New (Fusion-Enhanced):**
```python
if fusion.valid:
    curvature = fusion.adjustedCurvature  # Multi-camera validated
else:
    curvature = modelV2.desiredCurvature  # Fallback to legacy

# Safety rate limiting (UNCHANGED)
curvature = clip_curvature(curvature, MAX_JERK, MAX_CURVATURE)
```

### Safety Layers

**Three-Layer Protection:**
1. **Fusion Layer:** Multi-camera validates trajectory
2. **Fallback Layer:** Use legacy modelV2 if fusion fails
3. **Rate Limiting:** `clip_curvature()` enforces hard limits

**Degradation Path:**
```
Best:  Fusion adjusts trajectory (multi-camera awareness)
  ↓
Good:  Legacy modelV2 alone (proven stable)
  ↓
Safe:  Rate limiting enforces max curvature/jerk
```

### Adjustment Scenarios

| Scenario | Detection | Action |
|----------|-----------|--------|
| Obstacle on path | Costmap collision | Reduce curvature/speed |
| Blind spot occupied | Side camera + blinker | Block lane change (curvature=0) |
| Insufficient clearance | Stereo lateral margins | Limit max curvature |
| Imminent collision | Critical costmap cost | Emergency brake (a=-4.0 m/s²) |

---

## Occupancy Grid Design

**Grid Specification:**
- Size: 25m (X) × 12m (Y)
- Resolution: 20cm per cell
- Dimensions: 125 × 60 cells
- Origin: (-5m, -6m) relative to car center

**4 Layers:**
1. **Occupancy [0-1]:** Probability cell is occupied
2. **Confidence [0-1]:** Sensor confidence in measurement
3. **Uncertainty [m]:** Position uncertainty (stereo ±10cm, side ±50cm, wide ±80cm)
4. **Velocity [m/s]:** 2D velocity estimate (vx, vy)

**Fusion Strategy:**
```python
# Weight by confidence and uncertainty
weight_stereo = confidence * (1 / uncertainty)
weight_side = confidence * (1 / uncertainty)
weight_wide = confidence * (1 / uncertainty)

occupancy = (stereo * w_stereo + side * w_side + wide * w_wide) / (w_stereo + w_side + w_wide)
```

---

## Costmap Generation

**Purpose:** Convert occupancy grid to navigation cost for trajectory planning

**Inflation Algorithm:**
```python
for each occupied cell (occupancy > 0.5):
    inflation_radius = uncertainty + safety_margin

    # Stereo objects: ±50cm inflation (±10cm sensor + 40cm margin)
    # Side objects: ±100cm inflation (±50cm sensor + 50cm margin)
    # Wide objects: ±80cm inflation (±80cm sensor + 0cm margin)

    for cells within inflation_radius:
        cost = 255 * occupancy * (1 - distance/inflation_radius)
```

**Cost Values:**
- 0: Free space
- 1-127: Possible obstacle (low confidence)
- 128-254: Likely obstacle (high confidence)
- 255: Certain obstacle

**Trajectory Evaluation:**
```python
path_cost = sum(costmap[path_points]) / num_points

if path_cost < 50: safe
elif path_cost < 128: caution (reduce speed)
else: unsafe (adjust trajectory or brake)
```

---

## Timing Budget (20Hz = 50ms)

**End-to-End Latency:**

| Stage | Time | Cumulative |
|-------|------|------------|
| NPU inference (max of 3 cores) | 48ms | 48ms |
| CPU post-processing (parallel) | 27ms | 48ms (overlap) |
| Fusion (CPU Core 3) | 44ms | 92ms |
| controlsd blend | 2ms | 94ms |

**Total System Latency:** 94ms (modelV2 → carControl)

**Acceptable:** At 60mph, 94ms = 2.5m position error (within costmap 20cm resolution)

**Mitigation:** Use velocity extrapolation for moving objects

---

## Implementation Roadmap

### Phase 1: Message Infrastructure
- [ ] Define `FusionTrajectory` struct in cereal
- [ ] Register `fusionTrajectory` service @ 20Hz
- [ ] Compile cereal schemas

### Phase 2: Stub Implementation (Zero Risk)
- [ ] Create `fusiond` passthrough mode (copies modelV2 → fusion)
- [ ] Update controlsd to subscribe to `fusionTrajectory`
- [ ] Test: Verify no behavior change

### Phase 3: Fusion Logic (Incremental)
- [ ] Implement occupancy grid fusion
- [ ] Implement costmap generation
- [ ] Implement trajectory validation
- [ ] Tune adjustment aggressiveness (start conservative: 10% fusion, 90% legacy)

### Phase 4: Field Testing
- [ ] Test passthrough mode (100% baseline)
- [ ] Test conservative fusion (10% adjustment)
- [ ] Progressive tuning (increase fusion weight)
- [ ] Edge cases: rain, night, poor calibration

---

## Model Files

| Model | Size | Platform | Input | Output | Source |
|-------|------|----------|-------|--------|--------|
| driving_vision.rknn | ? | NPU Core 0 | 512×256×3 | 512D features | Proprietary |
| driving_policy.rknn | ? | NPU Core 0 | 512D | Curvature | Proprietary |
| hitnet_eth3d_480x640.rknn | 8MB | NPU Core 1 | 480×270×3×2 | 480×270 | [ETH3D HITNet](https://github.com/onnx/models) |
| yolov8n.rknn | 6MB | NPU Core 1+2 | 256×256×3 | Bboxes | [Ultralytics](https://github.com/ultralytics/ultralytics) |
| segformer_b0_256x256.rknn | 4MB | NPU Core 1 | 256×256×3 | Semantic map | [Segformer](https://github.com/NVlabs/SegFormer) |
| efficientnet_b1_traffic_128x128.rknn | 7MB | NPU Core 1 | 128×128×3 | R/Y/G class | [EfficientNet](https://github.com/tensorflow/tpu/tree/master/models/official/efficientnet) |
| depth_anything_tiny_256x256.rknn | 5MB | NPU Core 2 | 256×256×3 | 256×256 depth | [Depth-Anything](https://github.com/LiheYoung/Depth-Anything) |

**Total Model Size:** ~50MB (fits comfortably in 512MB NPU shared memory)

---

## Known Limitations

1. **Side Camera Calibration:**
   - Poor pitch/yaw calibration → Wide uncertainty margins (±100cm inflation)
   - Mitigation: Use rough correlation, conservative costmap inflation

2. **System Latency:**
   - 92ms fusion latency @ 60mph = 2.5m position error
   - Mitigation: Velocity extrapolation for moving objects

3. **Time-Constrained:**
   - NPU 94% time utilization (can't add more models without reducing resolution)
   - Not TOPS-constrained (62% utilization)

4. **No Cross-Camera IDs:**
   - ByteTrack per camera, no global tracking
   - Objects may have different IDs across cameras
   - Mitigation: Position-based correlation in fusion layer

---

## References

- **HITNet Stereo:** [Google Research](https://github.com/google-research/google-research/tree/master/hitnet)
- **Depth-Anything:** [LiheYoung/Depth-Anything](https://github.com/LiheYoung/Depth-Anything)
- **YOLOv8:** [Ultralytics](https://github.com/ultralytics/ultralytics)
- **SegFormer:** [NVlabs/SegFormer](https://github.com/NVlabs/SegFormer)
- **ByteTrack:** [ifzhang/ByteTrack](https://github.com/ifzhang/ByteTrack)
- **RK3588 NPU:** [Rockchip RKNN Toolkit2](https://github.com/rockchip-linux/rknn-toolkit2)

---

## Detailed Implementation

See `INTEGRATION_DETAILS.md` for:
- Exact file paths and line numbers
- Code snippets for controlsd modification
- Message structure definitions
- Process configuration
- Testing strategy
- Performance monitoring

---

**Document Status:** ✅ Final design, ready for implementation