# Multi-Camera Fusion Architecture
**RK3588 Hardware Design for Autonomous Driving**

**Last Updated:** 2025-09-30
**Status:** ✅ Design Complete - Ready for Implementation

---

## Core Concept

**Legacy System (NPU Core 0 + CPU Core 0) remains UNCHANGED as fallback**

New multi-camera system runs in parallel:
- **NPU Core 1 + 2:** Run perception models (stereo, wide, side cameras)
- **CPU Core 1-3:** Perform tracking, fusion, and trajectory planning
- **Final Output:** Adjust legacy trajectory using multi-camera awareness

```
┌─────────────────────────────────────────────────────────────┐
│                     SYSTEM ARCHITECTURE                     │
├─────────────────────────────────────────────────────────────┤
│                                                             │
│  LEGACY (UNCHANGED - FALLBACK):                            │
│  ═══════════════════════════════                            │
│  NPU Core 0 → Vision + Policy → modelV2                    │
│  CPU Core 0 → controlsd → carControl                       │
│                       ↓                                     │
│                  Base Trajectory                            │
│                       ↓                                     │
│  ─────────────────────────────────────────────────────     │
│                                                             │
│  NEW MULTI-CAMERA SYSTEM:                                  │
│  ════════════════════════                                   │
│  NPU Core 1 → Stereo + Wide models                         │
│  NPU Core 2 → Side L+R models                              │
│       ↓           ↓                                         │
│  CPU Core 1   CPU Core 2                                   │
│  (stereod)    (sided)                                      │
│       ↓           ↓                                         │
│  stereoDepth  sideDepth                                    │
│       └───────────┘                                         │
│            ↓                                                │
│       CPU Core 3                                            │
│       (fusiond)                                             │
│            ↓                                                │
│    fusionTrajectory                                         │
│            ↓                                                │
│  ─────────────────────────────────────────────────────     │
│                       ↓                                     │
│  BLENDING (CPU Core 0 - controlsd):                        │
│  ════════════════════════════════════                       │
│  if fusion.valid:                                           │
│      trajectory = fusion.adjustedCurvature                 │
│  else:                                                      │
│      trajectory = modelV2.desiredCurvature (FALLBACK)      │
│                                                             │
│  → clip_curvature() → carControl → Car                     │
│                                                             │
└─────────────────────────────────────────────────────────────┘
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

### CPU Cores (4× BIG A76 @ 2.4GHz)

| Core | Process | Responsibility | Load | Status |
|------|---------|----------------|------|--------|
| **0** | controlsd<br>plannerd<br>radard | Legacy control system<br>(FALLBACK) | 70% | UNCHANGED |
| **1** | stereod | Front camera processing:<br>• Stereo depth post-process<br>• Wide YOLO tracking<br>• Road segmentation<br>• Traffic lights | 45% | NEW |
| **2** | sided | Side camera processing:<br>• Side depth post-process<br>• Side YOLO tracking (L+R)<br>• Blind spot monitoring | 40% | NEW |
| **3** | fusiond | Multi-camera fusion:<br>• Occupancy grid fusion<br>• Costmap generation<br>• Trajectory adjustment | 88% | NEW |

**Clean Boundaries:** Each core has distinct responsibility, no cross-core processing.

---

## Camera Configuration

### 5 Active Cameras @ 20Hz

```
                    ┌─────────────────┐
                    │   Wide Camera   │ ← 120° FOV, YOLOv8n + SegFormer
                    │    (Front)      │
                    └────────┬────────┘
                             │
        ┌────────────────────┼────────────────────┐
        │                    │                    │
   ┌────┴────┐          ┌────┴────┐         ┌────┴────┐
   │ Stereo  │          │   Car   │         │ Stereo  │
   │  Left   │          │         │         │  Right  │
   └─────────┘          └─────────┘         └─────────┘
        │                                         │
        └─────────────► HITNet ◄─────────────────┘
              (Metric depth, ±10cm, 120mm baseline)

   ┌─────────┐                             ┌─────────┐
   │  Side   │                             │  Side   │
   │  Left   │                             │  Right  │
   │ Camera  │                             │ Camera  │
   └─────────┘                             └─────────┘
       │                                       │
       └─► Depth-Anything + YOLO              └─► Depth-Anything + YOLO
           (Blind spot, ±50cm)                    (Blind spot, ±50cm)
```

### Coverage & Uncertainty

| Camera | FOV | Depth Method | Range | Uncertainty | Purpose |
|--------|-----|-------------|-------|-------------|---------|
| Stereo | 90° front | HITNet (metric) | 1-50m | ±10cm | Accurate obstacle detection |
| Wide | 120° front | Monocular + SegFormer | 5-100m | ±80cm | 360° object detection + road |
| Side L+R | 90° lateral | Depth-Anything (relative→metric) | 0.5-10m | ±50cm | Blind spot monitoring |

**Calibration Status:**
- ✅ Stereo: Well-calibrated (120mm baseline, known extrinsics)
- ⚠️ Wide: Moderate calibration (shared with stereo left)
- ⚠️ Side: Poor pitch/yaw calibration → Use wide uncertainty margins

---

## Perception Pipeline

### NPU Core 0: Legacy (UNCHANGED)

**Input:** Stereo Left 512×256×3 RGB
**Models:**
1. Vision Model → 512D features + road edges (35ms, 1.5 TOPS)
2. Policy Model → Desired curvature + acceleration (10ms, 0.4 TOPS)

**Output:** `modelV2` @ 20Hz (base trajectory)

**Status:** ✅ Keep completely isolated, no modifications

---

### NPU Core 1: Front Cameras

**Inputs:**
- Stereo L+R: 480×270×3 × 2
- Wide: 256×256×3

**Models:**
1. **HITNet Stereo** → Disparity map 480×270 (20ms, 0.6 TOPS)
2. **YOLOv8n Wide** → Bboxes + classes (12ms, 0.2 TOPS)
3. **SegFormer-b0** → Road segmentation (10ms, 0.15 TOPS)
4. **EfficientNet-b1** → Traffic light classification (6ms, 0.05 TOPS)

**CPU Core 1 Post-Processing (stereod):**
- Disparity → metric depth conversion (8ms)
- YOLO NMS + ByteTrack-wide (9ms)
- Road segmentation + edge extraction (3ms)
- Traffic light two-stage logic (4ms)
- Message publishing (3ms)

**Outputs:** `stereoDepth`, `wideObjects`, `roadSegmentation`, `trafficLights` @ 20Hz

---

### NPU Core 2: Side Cameras

**Inputs:**
- Side Left: 256×256×3
- Side Right: 256×256×3

**Models:**
1. **Depth-Anything LEFT** → Relative depth [0-1] (12ms, 0.25 TOPS)
2. **YOLOv8n LEFT** → Bboxes + classes (12ms, 0.2 TOPS)
3. **Depth-Anything RIGHT** → Relative depth [0-1] (12ms, 0.25 TOPS)
4. **YOLOv8n RIGHT** → Bboxes + classes (12ms, 0.2 TOPS)

**CPU Core 2 Post-Processing (sided):**
- Depth relative→metric conversion (6ms)
- YOLO NMS + ByteTrack (L+R) (8ms)
- Blind spot validation (2ms)
- Message publishing (4ms)

**Outputs:** `sideDepth` (left + right) @ 20Hz

**Note:** Both side cameras always active (no blinker switching)

---

### CPU Core 3: Multi-Camera Fusion (fusiond)

**Inputs:**
- `modelV2` (legacy trajectory)
- `stereoDepth` (accurate obstacles)
- `wideObjects` (360° awareness)
- `sideDepth` (blind spots)
- `carState` (velocity, blinker)

**Processing Pipeline:**
1. **Cross-Camera Correlation** (5ms)
   - Match objects across cameras using position + velocity
   - Side cameras use rough correlation (±1m lateral uncertainty due to poor calibration)

2. **Position Estimation** (6ms)
   - Fuse stereo (±10cm) + wide (±80cm) + side (±50cm)
   - Weight by confidence: stereo > side > wide

3. **Occupancy Grid Fusion** (16ms)
   - Grid: 125×60 cells @ 20cm resolution (25m × 12m)
   - 4 layers: occupancy [0-1], confidence [0-1], uncertainty [m], velocity [m/s]

4. **Costmap Generation** (11ms)
   - Inflate obstacles by uncertainty:
     - Stereo: ±50cm inflation
     - Wide: ±80cm inflation
     - Side: ±100cm inflation (wider due to poor calibration)
   - Result: Cost [0-255] per cell

5. **Trajectory Validation & Adjustment** (2ms)
   ```python
   # Check legacy trajectory against costmap
   if path_cost > SAFE_THRESHOLD:
       # Adjust curvature/acceleration

   if lane_change_intended and not blind_spot_clear:
       # Block lane change

   if lateral_clearance < MIN_SAFE:
       # Limit curvature
   ```

6. **Message Publishing** (4ms)

**Output:** `fusionTrajectory` @ 20Hz
- Adjusted curvature
- Adjusted acceleration
- Adjustment reason (enum)
- Confidence [0-1]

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