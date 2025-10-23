# Phase 2: Multi-Camera Perception Pipeline
**RK3588 CPU Core 5 (A76) + NPU Cores 1-2**

**Goal:** Implement new camera perception pipeline (stereod + sided) on Core 5 with dedicated NPU cores 1-2.

**Status:** 📋 Planning Stage
**Risk Level:** 🟡 MEDIUM (new code, NPU parallel execution, camera synchronization)
**Estimated Time:** 2-3 weeks
**Prerequisites:** Phase 1 completed and validated
**Date:** 2025-09-30

---

## Executive Summary

Phase 2 adds multi-camera perception capabilities:
- **stereod** (Core 5): Front stereo depth + wide FOV object detection
- **sided** (Core 5): Side camera blind spot monitoring
- **NPU Core 1**: Front camera models (HITNet stereo, YOLOv8n wide, SegFormer, EfficientNet traffic)
- **NPU Core 2**: Side camera models (Depth-Anything L+R, YOLOv8n L+R)

This runs in parallel with Phase 1 legacy system, providing enhanced perception without modifying proven control logic.

---

## Architecture Overview

```
┌─────────────────────────────────────────────────────────────┐
│               PHASE 2: NEW PERCEPTION PIPELINE              │
├─────────────────────────────────────────────────────────────┤
│                                                             │
│  CAMERAS @ 20Hz (NV12 streams via VisionIPC):              │
│  ══════════════════════════════════════════                 │
│  • Stereo Left (IMX415):  /dev/video0 → 480×270           │
│  • Stereo Right (IMX415): /dev/video1 → 480×270           │
│  • Wide Front (OX03C10):  /dev/video2 → 256×256           │
│  • Side Left (AHD USB):   /dev/video3 → 256×256           │
│  • Side Right (AHD USB):  /dev/video4 → 256×256           │
│                                                             │
│  NPU Core 1 (Front Cameras - 48ms/50ms budget):            │
│  ═══════════════════════════════════════════════            │
│  1. HITNet stereo depth:  Stereo L+R → 480×270 disparity  │
│     • Input: 2×480×270×3 (stereo pair)                     │
│     • Output: 480×270 disparity map                        │
│     • Time: 28ms, 0.4 TOPS                                 │
│                                                             │
│  2. YOLOv8n object detection: Wide → bounding boxes        │
│     • Input: 256×256×3                                     │
│     • Output: ~100 detections (cars, pedestrians, bikes)   │
│     • Time: 12ms, 0.3 TOPS                                 │
│                                                             │
│  3. SegFormer road segmentation: Wide → semantic map       │
│     • Input: 256×256×3                                     │
│     • Output: 256×256 road/lane mask                       │
│     • Time: 6ms, 0.15 TOPS                                 │
│                                                             │
│  4. EfficientNet traffic light: Wide → R/Y/G class         │
│     • Input: 128×128×3 (cropped from wide)                 │
│     • Output: 3-class softmax                              │
│     • Time: 2ms, 0.1 TOPS                                  │
│                                                             │
│  Total NPU 1: 48ms (96% time), 0.95 TOPS (47% capacity)   │
│                                                             │
│  NPU Core 2 (Side Cameras - 48ms/50ms budget):             │
│  ═══════════════════════════════════════════════            │
│  1. Depth-Anything Left: Side L → relative depth          │
│     • Input: 256×256×3                                     │
│     • Output: 256×256 depth map                            │
│     • Time: 18ms, 0.4 TOPS                                 │
│                                                             │
│  2. Depth-Anything Right: Side R → relative depth         │
│     • Input: 256×256×3                                     │
│     • Output: 256×256 depth map                            │
│     • Time: 18ms, 0.4 TOPS                                 │
│                                                             │
│  3. YOLOv8n Left: Side L → detections                     │
│     • Input: 256×256×3                                     │
│     • Output: ~50 detections                               │
│     • Time: 6ms, 0.05 TOPS                                 │
│                                                             │
│  4. YOLOv8n Right: Side R → detections                    │
│     • Input: 256×256×3                                     │
│     • Output: ~50 detections                               │
│     • Time: 6ms, 0.05 TOPS                                 │
│                                                             │
│  Total NPU 2: 48ms (96% time), 0.9 TOPS (45% capacity)    │
│                                                             │
│  CPU Core 5 (A76 - 85% load):                              │
│  ══════════════════════════════                             │
│  • stereod (45% CPU, priority 52):                         │
│    - Coordinate NPU 1 models                               │
│    - Convert disparity → metric depth                      │
│    - ByteTrack object tracking (wide FOV)                  │
│    - Traffic light detection and classification            │
│    - Publish: stereoDepth, wideObjects, trafficLights      │
│                                                             │
│  • sided (40% CPU, priority 52):                           │
│    - Coordinate NPU 2 models                               │
│    - Convert relative depth → metric (scale estimation)    │
│    - ByteTrack object tracking (L+R sides)                 │
│    - Blind spot zone detection                             │
│    - Publish: sideDepthLeft, sideDepthRight, blindSpots    │
│                                                             │
└─────────────────────────────────────────────────────────────┘
```

---

## Phase 1 Dependencies

**Prerequisites from Phase 1:**
- ✅ NPU Core 0 isolated for legacy (cores 1-2 free)
- ✅ Core 4 consolidated (cores 5-7 free)
- ✅ dmonitoringmodeld disabled
- ✅ Validated: NPU single-core maintains <50ms
- ✅ Validated: Core 4 stable at 90% load

**Phase 2 Assumptions:**
- Phase 1 running stable for >1 week
- No rollbacks needed
- Legacy system performance maintained

---

## New Processes

### stereod (Stereo + Wide Front Cameras)

**File:** `/home/vcar/nagaspilot/selfdrive/modeld/selfdrive/stereod/stereod.py` (NEW)

**Responsibilities:**
1. Capture stereo left + right frames via VisionIPC
2. Capture wide front frame via VisionIPC
3. Run HITNet stereo depth on NPU Core 1
4. Run YOLOv8n object detection on wide (NPU Core 1)
5. Run SegFormer road segmentation on wide (NPU Core 1)
6. Run EfficientNet traffic light classification (NPU Core 1)
7. Convert disparity map to metric depth (CPU, 120mm baseline)
8. Track objects across frames using ByteTrack (CPU)
9. Publish messages: `stereoDepth`, `wideObjects`, `roadSegment`, `trafficLights`

**Configuration:**
- CPU Core: 5 (A76)
- RT Priority: 52 (between modeld 54 and controlsd 53)
- NPU: Core 1 only
- Frame Rate: 20Hz (50ms budget)
- CPU Load: ~45%

---

### sided (Side L+R Cameras)

**File:** `/home/vcar/nagaspilot/selfdrive/modeld/sided.py` (NEW)

**Responsibilities:**
1. Capture side left + right frames via VisionIPC
2. Run Depth-Anything on both sides (NPU Core 2)
3. Run YOLOv8n object detection on both sides (NPU Core 2)
4. Convert relative depth to metric using scale estimation (CPU)
5. Track objects across frames using ByteTrack (CPU)
6. Detect blind spot zone occupancy
7. Publish messages: `sideDepthLeft`, `sideDepthRight`, `sideObjects`, `blindSpots`

**Configuration:**
- CPU Core: 5 (A76)
- RT Priority: 52 (same as stereod)
- NPU: Core 2 only
- Frame Rate: 20Hz (50ms budget, side cameras 15Hz actual)
- CPU Load: ~40%

---

## Cereal Message Definitions

### New Messages

**File:** `/home/vcar/nagaspilot/cereal/log.capnp`

```capnp
# Stereo depth map (metric depth from HITNet)
struct StereoDepth {
  frameId @0 :UInt32;
  timestampEof @1 :UInt64;
  depthMap @2 :Data;  # 480×270 float32 metric depth (meters)
  baseline @3 :Float32 = 0.12;  # 120mm stereo baseline
  focalLength @4 :Float32;  # Calibrated focal length (pixels)
  uncertainty @5 :Float32 = 0.1;  # ±10cm metric uncertainty
}

# Wide FOV object detections
struct WideObjects {
  frameId @0 :UInt32;
  timestampEof @1 :UInt64;
  detections @2 :List(Detection);  # YOLOv8n bounding boxes

  struct Detection {
    x @0 :Float32;  # Center X (0-1 normalized)
    y @1 :Float32;  # Center Y (0-1 normalized)
    w @2 :Float32;  # Width (0-1 normalized)
    h @3 :Float32;  # Height (0-1 normalized)
    confidence @4 :Float32;
    classId @5 :UInt8;  # 0=car, 1=pedestrian, 2=bike, etc.
    trackId @6 :UInt32;  # ByteTrack ID
  }
}

# Road segmentation (drivable area)
struct RoadSegment {
  frameId @0 :UInt32;
  timestampEof @1 :UInt64;
  segmentMask @2 :Data;  # 256×256 uint8 (0=not-road, 255=road)
}

# Traffic light detection
struct TrafficLights {
  frameId @0 :UInt32;
  timestampEof @1 :UInt64;
  detections @2 :List(TrafficLight);

  struct TrafficLight {
    x @0 :Float32;
    y @1 :Float32;
    state @2 :UInt8;  # 0=red, 1=yellow, 2=green
    confidence @3 :Float32;
  }
}

# Side camera depth (relative depth converted to metric)
struct SideDepth {
  frameId @0 :UInt32;
  timestampEof @1 :UInt64;
  side @2 :UInt8;  # 0=left, 1=right
  depthMap @3 :Data;  # 256×256 float32 metric depth
  uncertainty @4 :Float32 = 0.5;  # ±50cm uncertainty
}

# Side object detections + blind spot
struct SideObjects {
  frameId @0 :UInt32;
  timestampEof @1 :UInt64;
  side @2 :UInt8;  # 0=left, 1=right
  detections @3 :List(Detection);  # Same as WideObjects.Detection
  blindSpotOccupied @4 :Bool;  # True if object in blind spot zone
}
```

**File:** `/home/vcar/nagaspilot/cereal/services.py`

```python
# Add to services dict (find next available service IDs)
services = {
  # ... existing services ...

  # Phase 2: Multi-camera perception
  "stereoDepth": (152, True, 100., ["stereod"]),
  "wideObjects": (153, True, 100., ["stereod"]),
  "roadSegment": (154, True, 100., ["stereod"]),
  "trafficLights": (155, True, 100., ["stereod"]),
  "sideDepthLeft": (156, True, 100., ["sided"]),
  "sideDepthRight": (157, True, 100., ["sided"]),
  "sideObjectsLeft": (158, True, 100., ["sided"]),
  "sideObjectsRight": (159, True, 100., ["sided"]),
  "blindSpots": (160, True, 100., ["sided"]),
}
```

---

## NPU Model Requirements

### NPU Core 1 Models (Front Cameras)

| Model | Source | Input | Output | Size | TOPS |
|-------|--------|-------|--------|------|------|
| **hitnet_eth3d_480x270.rknn** | [HITNet ETH3D](https://github.com/google-research/google-research/tree/master/hitnet) | 2×480×270×3 | 480×270 disparity | 8 MB | 0.4 |
| **yolov8n_256x256.rknn** | [Ultralytics](https://github.com/ultralytics/ultralytics) | 256×256×3 | Detections | 6 MB | 0.3 |
| **segformer_b0_256x256.rknn** | [SegFormer](https://github.com/NVlabs/SegFormer) | 256×256×3 | 256×256 mask | 4 MB | 0.15 |
| **efficientnet_b1_128x128.rknn** | [EfficientNet](https://github.com/tensorflow/tpu/tree/master/models/official/efficientnet) | 128×128×3 | 3 classes | 7 MB | 0.1 |

**Total NPU Core 1:** 25 MB models, 0.95 TOPS

### NPU Core 2 Models (Side Cameras)

| Model | Source | Input | Output | Size | TOPS |
|-------|--------|-------|--------|------|------|
| **depth_anything_tiny_256x256.rknn** | [Depth-Anything](https://github.com/LiheYoung/Depth-Anything) | 256×256×3 | 256×256 depth | 5 MB | 0.4 |
| **yolov8n_256x256.rknn** | [Ultralytics](https://github.com/ultralytics/ultralytics) | 256×256×3 | Detections | 6 MB | 0.05 |

**Total NPU Core 2:** 11 MB models (Depth-Anything runs 2×), 0.9 TOPS

**Model Storage:** `/home/vcar/nagaspilot/selfdrive/modeld/models/`

---

## Implementation Plan

### Step 1: Cereal Schema (Week 1, Days 1-2)

- [ ] Add message structs to `cereal/log.capnp`
- [ ] Add services to `cereal/services.py`
- [ ] Compile: `cd cereal && scons -j8`
- [ ] Verify Python bindings: `import cereal.log as log`

### Step 2: Camera Streams (Week 1, Days 3-4)

**Prerequisites:**
- Verify camera hardware connected
- Test VisionIPC streams exist

**Tasks:**
- [ ] Verify `/dev/video0-4` devices present
- [ ] Check VisionIPC stream types available
- [ ] Test camera frame capture (basic script)
- [ ] Measure actual frame rates (stereo 20Hz, side 15Hz)

### Step 3: NPU Model Conversion (Week 1-2, Days 5-7)

**Convert ONNX → RKNN:**
- [ ] HITNet stereo: Convert ETH3D weights
- [ ] YOLOv8n: Export from Ultralytics
- [ ] SegFormer-b0: Export from transformers
- [ ] EfficientNet-b1: Export from TensorFlow
- [ ] Depth-Anything: Export from PyTorch

**Validation:**
- [ ] Test each model on sample images
- [ ] Verify output shapes match spec
- [ ] Measure inference times on NPU

### Step 4: stereod Implementation (Week 2, Days 8-12)

**File Structure:**
```
selfdrive/modeld/selfdrive/stereod/stereod.py          # Main process
selfdrive/modeld/runners/stereo_runner.py  # NPU coordination
selfdrive/modeld/parsers/hitnet_parser.py  # Disparity → depth
selfdrive/modeld/parsers/yolo_parser.py    # YOLO postprocessing
selfdrive/modeld/tracking/byte_track.py    # Object tracking
```

**Implementation:**
- [ ] Create selfdrive/stereod/stereod.py skeleton (VisionIPC + messaging)
- [ ] Implement StereoRunner (NPU Core 1 coordination)
- [ ] Add HITNet inference + disparity→depth conversion
- [ ] Add YOLOv8n inference + NMS postprocessing
- [ ] Add SegFormer inference + mask generation
- [ ] Add EfficientNet traffic light classifier
- [ ] Integrate ByteTrack for object persistence
- [ ] Add RT scheduling: `config_realtime_process(5, 52)`
- [ ] Publish all messages @ 20Hz

**Testing:**
- [ ] Standalone test: Run stereod without controlsd
- [ ] Verify NPU Core 1 isolation (cores 0,2 idle)
- [ ] Measure CPU Core 5 load (~45%)
- [ ] Check message publication rates

### Step 5: sided Implementation (Week 2-3, Days 13-15)

**File Structure:**
```
selfdrive/modeld/sided.py             # Main process
selfdrive/modeld/runners/side_runner.py    # NPU coordination
selfdrive/modeld/parsers/depth_anything_parser.py  # Relative→metric
selfdrive/modeld/blind_spot.py        # Blind spot zone detection
```

**Implementation:**
- [ ] Create sided.py skeleton
- [ ] Implement SideRunner (NPU Core 2 coordination)
- [ ] Add Depth-Anything inference (2× for L+R)
- [ ] Add relative→metric depth scaling
- [ ] Add YOLOv8n inference (2× for L+R)
- [ ] Integrate ByteTrack for side objects
- [ ] Implement blind spot zone logic
- [ ] Add RT scheduling: `config_realtime_process(5, 52)`
- [ ] Publish all messages @ 15Hz (side camera rate)

**Testing:**
- [ ] Standalone test: Run sided without controlsd
- [ ] Verify NPU Core 2 isolation (cores 0,1 idle)
- [ ] Measure CPU Core 5 load (total ~85% with stereod)
- [ ] Validate blind spot detection accuracy

### Step 6: Process Registration (Week 3, Day 16)

**File:** `/home/vcar/nagaspilot/system/manager/process_config.py`

```python
# Add to process list (around line 90)
PythonProcess("stereod", "selfdrive.modeld.stereod", only_onroad),
PythonProcess("sided", "selfdrive.modeld.sided", only_onroad),
```

### Step 7: Integration Testing (Week 3, Days 17-21)

**Test Scenarios:**
- [ ] All 3 systems running (Phase 1 + Phase 2)
- [ ] Core 4 (legacy) + Core 5 (perception) isolation verified
- [ ] NPU cores 0,1,2 all saturated correctly
- [ ] No performance degradation to Phase 1 legacy
- [ ] Message rates stable @ 20Hz (stereo) and 15Hz (side)
- [ ] 30-minute continuous operation test
- [ ] Blind spot detection under various conditions

---

## Validation Tests

### Test 1: NPU Core Isolation
```bash
# All 3 NPU cores should be active
watch -n 1 'cat /sys/kernel/debug/rknpu/load'

# EXPECTED:
# NPU Core 0: 90-95% (Phase 1 legacy)
# NPU Core 1: 85-95% (stereod front cameras)
# NPU Core 2: 85-95% (sided side cameras)
```

### Test 2: CPU Core 5 Load
```bash
# Monitor Core 5 with both stereod + sided
mpstat -P 5 1

# EXPECTED: 80-90% load
# stereod: ~45%
# sided: ~40%
```

### Test 3: Process CPU Affinity
```bash
ps aux | grep -E 'stereod|sided' | awk '{print $2}' | while read pid; do
    echo "$(ps -p $pid -o comm=): Core $(taskset -cp $pid | awk '{print $NF}')"
done

# EXPECTED:
# stereod: Core 5
# sided: Core 5
```

### Test 4: Message Publication Rates
```bash
# Check message rates
cereal-stats stereoDepth wideObjects sideDepthLeft sideDepthRight

# EXPECTED:
# stereoDepth: 20 Hz
# wideObjects: 20 Hz
# sideDepthLeft: 15 Hz (side camera actual rate)
# sideDepthRight: 15 Hz
```

### Test 5: Phase 1 Non-Regression
```bash
# Verify Phase 1 legacy system unaffected
# Core 4 load should remain 90%
# modeld latency should remain <50ms
# controlsd latency should remain <10ms

mpstat -P 4 1  # Should still show 90% as in Phase 1
```

### Test 6: Camera Synchronization
```bash
# Check frame timestamp alignment
# Stereo left/right must be <5ms apart
# Wide camera should align with stereo (same clock)
```

---

## Risk Assessment

### HIGH RISKS

**Risk 1: NPU Core Parallel Execution**
- **Issue:** RK3588 NPU cores share memory bus - parallel execution may cause contention
- **Impact:** If cores 1+2 contend, inference times could exceed 50ms budget
- **Probability:** 40%
- **Mitigation:** Benchmark all 3 NPU cores running simultaneously BEFORE Phase 2

**Risk 2: Camera Synchronization**
- **Issue:** 5 cameras must be synchronized for fusion (Phase 3)
- **Impact:** >10ms timestamp misalignment breaks multi-camera fusion
- **Probability:** 50%
- **Mitigation:**
  - Use hardware timestamp from camera drivers
  - Implement software synchronization in VisionIPC
  - Test with oscilloscope if needed

**Risk 3: Core 5 CPU Saturation**
- **Issue:** 85% load with 2 RT processes may cause priority inversion
- **Impact:** Latency spikes if both processes need CPU simultaneously
- **Probability:** 30%
- **Mitigation:**
  - Both processes at same priority 52 (equal importance)
  - If saturation occurs, split to Core 5 (stereod) + Core 6 (sided)

### MEDIUM RISKS

**Risk 4: AHD Side Camera Quality**
- **Issue:** Analog AHD cameras have poor image quality (noise, compression)
- **Impact:** Depth-Anything may fail on low-quality input
- **Probability:** 40%
- **Mitigation:** Add preprocessing (denoise, contrast enhancement)

**Risk 5: Model Conversion Quality**
- **Issue:** ONNX → RKNN conversion may lose accuracy
- **Impact:** Object detection/depth estimation degrades
- **Probability:** 30%
- **Mitigation:**
  - Validate each model on test set after conversion
  - Compare ONNX vs RKNN outputs (should be <5% difference)

**Risk 6: ByteTrack CPU Overhead**
- **Issue:** Tracking 100+ objects per frame adds CPU load
- **Impact:** CPU load exceeds 85% estimate
- **Probability:** 25%
- **Mitigation:**
  - Limit max tracked objects to 50 per camera
  - Use simplified tracking (IOU only, no Kalman filter)

---

## Rollback Plan

```bash
# If Phase 2 causes issues, disable new processes
# Edit process_config.py: set enabled=False for stereod, sided
# Restart system → Phase 1 only runs

# Or immediate rollback:
git checkout phase1-core4-consolidation
systemctl restart nagaspilot
```

**Rollback Triggers:**
1. NPU parallel contention causes >60ms inference
2. Core 5 exceeds 95% sustained load
3. Phase 1 legacy performance degrades (modeld >55ms)
4. Camera synchronization >20ms drift
5. System crashes or watchdog resets

---

## Success Criteria

✅ stereod and sided running on Core 5
✅ NPU cores 1-2 saturated (85-95%)
✅ All messages publishing at correct rates
✅ Core 5 load 80-90% (both processes)
✅ Phase 1 legacy unaffected (<5% performance change)
✅ Camera synchronization <10ms
✅ Blind spot detection accuracy >90%
✅ 1-hour continuous operation stable
✅ No NPU memory bus contention detected

---

## Phase 3 Preparation

**Phase 2 Outputs Used in Phase 3:**
- `stereoDepth` → Fusion occupancy grid
- `wideObjects` → Cross-camera correlation
- `sideDepthLeft/Right` → Lateral clearance detection
- `sideObjects` → Blind spot fusion
- `trafficLights` → Traffic light state in costmap

**Phase 3 will consume these messages on Core 6 (fusiond) to generate multi-camera trajectory adjustments.**

---

**Document Status:** 📋 Planning Complete
**Risk Level:** 🟡 MEDIUM (new code, requires validation)
**Next Action:** Complete Phase 1 validation, then begin Phase 2 Step 1 (Cereal schema)