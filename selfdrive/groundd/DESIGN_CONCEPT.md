# Ground Evaluation Daemon (groundd) - Design Concept

## Overview

The `groundd` daemon is the companion to `gridd` that focuses on **static ground-based objects** while `gridd` handles **moving objects above ground**. This creates a clear architectural separation:

- **gridd**: Dynamic objects above ground (vehicles, pedestrians, cyclists, traffic lights)
- **groundd**: Static objects on/below ground surface (potholes, speedbumps, road edges, surface quality)

## Architectural Philosophy

### Ground vs Above-Ground Separation
```
Z-Axis (Height) Classification:
┌─────────────────────────────────────┐
│  Above Ground (> 0.5m)             │ ← gridd domain
│  ├── Moving vehicles                 │
│  ├── Pedestrians                    │
│  ├── Cyclists                       │
│  ├── Traffic lights                 │
│  └── Dynamic obstacles              │
├─────────────────────────────────────┤
│  Ground Level (±0.5m)              │ ← boundary layer
├─────────────────────────────────────┤
│  Below Ground (< -0.1m)            │ ← groundd domain  
│  ├── Potholes (depressions)         │
│  ├── Speed bumps (elevations)       │
│  ├── Road cracks                    │
│  ├── Surface roughness              │
│  └── Road edge detection            │
└─────────────────────────────────────┘
```

### Object Classification Matrix

| Object Type | Height Range | Movement | Daemon | Priority |
|-------------|--------------|----------|---------|----------|
| Vehicles | 0.5-2.0m | Dynamic | gridd | High |
| Pedestrians | 1.0-2.0m | Dynamic | gridd | High |
| Cyclists | 0.8-1.8m | Dynamic | gridd | High |
| Traffic Lights | 2.0-8.0m | Static | gridd | Medium |
| Potholes | -0.5-0.0m | Static | groundd | High |
| Speed Bumps | 0.0-0.3m | Static | groundd | High |
| Road Cracks | -0.1-0.1m | Static | groundd | Medium |
| Surface Roughness | -0.05-0.05m | Static | groundd | Low |
| Road Edges | -0.2-0.2m | Static | groundd | High |

## Core Responsibilities

### 1. Static Ground Object Detection
- **Potholes**: Depression detection with depth estimation
- **Speed Bumps**: Elevated surface detection
- **Road Cracks**: Linear surface discontinuities
- **Surface Quality**: Roughness and drivability assessment
- **Road Edges**: Boundaries and shoulder detection

### 2. Surface Quality Assessment
- **Drivability Scoring**: Probability of safe passage
- **Roughness Index**: Surface texture analysis
- **Material Classification**: Asphalt, concrete, gravel, etc.
- **Condition Monitoring**: Degradation tracking

### 3. 3D Ground Mapping
- **Elevation Mapping**: Height profile of road surface
- **Depth Estimation**: Accurate 3D positioning using stereo
- **Surface Modeling**: Continuous surface representation
- **Gradient Analysis**: Slope and banking detection

## Integration Points

### Input Sources
```
VisionIPC Streams:
├── Road Camera (primary)
├── Wide Road Camera (backup)
├── Stereo Depth Maps (3D positioning)
└── PP-LiteSeg Segmentation (surface analysis)

Messaging Inputs:
├── liveCalibration (camera calibration)
├── carState (vehicle dynamics)
├── stereoObjects (depth validation)
└── deviceState (system status)
```

### Output Destinations
```
Primary Consumers:
├── trackd (optional object tracking)
├── gridd (occupancy grid integration)
├── predictd (trajectory planning)
└── modeld (enhanced model inputs)

Control Systems:
├── Longitudinal Control (speed adjustment)
├── Lateral Control (path modification)
├── Suspension Control (adaptive damping)
└── Navigation (route optimization)
```

## Detection Pipeline

### 1. Preprocessing
```
Input Frame → Lens Distortion Correction → Exposure Normalization
                                      ↓
Stereo Depth Map → Depth Validation → 3D Point Cloud
                                      ↓
PP-LiteSeg Output → Surface Mask → Drivable Area
```

### 2. Detection Stages
```
Stage 1: Surface Segmentation
├── PP-LiteSeg road surface extraction
├── Drivable area identification
└── Surface type classification

Stage 2: Anomaly Detection
├── Pothole axmodel inference
├── Edge and corner detection
└── Texture analysis

Stage 3: 3D Positioning
├── Stereo depth integration
├── Camera calibration application
└── World coordinate transformation

Stage 4: Object Formation
├── Bounding box generation
├── Confidence scoring
└── Tracking ID assignment
```

### 3. Classification Hierarchy
```
Surface Objects (groundd domain):
├── Depression Objects
│   ├── Potholes (>5cm depth)
│   ├── Ruts (linear depressions)
│   └── Sinkholes (large depressions)
├── Elevation Objects
│   ├── Speed bumps (controlled)
│   ├── Road humps (traffic calming)
│   └── Raised crossings
├── Discontinuity Objects
│   ├── Cracks (linear gaps)
│   ├── Joints (construction seams)
│   └── Expansion joints
└── Texture Objects
    ├── Rough patches
    ├── Worn surfaces
    └── Material transitions
```

## Model Architecture

### Primary Models
1. **Pothole Detection Model**
   - Input: RGB image (640x640)
   - Output: Detection boxes + confidence
   - Architecture: YOLOv8-based with depth awareness
   - Training: Synthetic + real pothole datasets

2. **Surface Quality Model**
   - Input: RGB image + depth map
   - Output: Surface roughness score
   - Architecture: CNN with depth fusion
   - Training: Road condition datasets

3. **PP-LiteSeg Integration**
   - Input: RGB image
   - Output: Pixel-wise segmentation
   - Classes: Drivable, non-drivable, rough, smooth
   - Integration: Confidence-weighted fusion

### Fallback Strategies
```
Model Failure Hierarchy:
├── Primary: Full RKNN pipeline
├── Fallback 1: CPU-based detection
├── Fallback 2: Simple texture analysis
└── Fallback 3: Safe defaults (smooth surface)
```

## Performance Requirements

### Real-time Constraints
- **Frame Rate**: 20 FPS minimum
- **Latency**: < 50ms end-to-end
- **Memory**: < 500MB total footprint
- **CPU**: < 25% of one big core
- **NPU**: 2-3 cores when available

### Accuracy Targets
- **Pothole Detection**: > 90% precision, > 85% recall
- **Depth Accuracy**: < 10% error within 20m
- **Surface Classification**: > 95% accuracy
- **Position Accuracy**: < 0.5m lateral, < 1.0m longitudinal

## Safety and Validation

### Safety Classification
- **ASIL Level**: QM (Quality Management)
- **Criticality**: Advisory only
- **Fail-safe**: Conservative defaults
- **Redundancy**: Multiple detection methods

### Validation Strategy
```
Validation Pipeline:
├── Synthetic Data Testing
├── Real-world Dataset Validation
├── Hardware-in-the-Loop Testing
├── Shadow Mode Deployment
└── Gradual Rollout Strategy
```

### Error Handling
```
Failure Modes:
├── Model Unavailable → Fallback analysis
├── Depth Map Missing → 2D detection only
├── Camera Failure → Graceful degradation
├── Calibration Error → Default parameters
└── Performance Degradation → Reduced frequency
```

## Future Evolution

### Phase 1: Basic Detection (Current)
- Pothole detection with depth
- Surface roughness assessment
- Simple object tracking

### Phase 2: Enhanced Analysis
- Multi-scale detection
- Temporal consistency
- Weather adaptation
- Learning from fleet data

### Phase 3: Advanced Features
- Predictive maintenance
- Road condition mapping
- Integration with navigation
- Vehicle adaptation

### Phase 4: Ecosystem Integration
- Cloud-based model updates
- Crowdsourced mapping
- Municipal integration
- Infrastructure planning

## Comparison with Similar Systems

| System | Approach | Coverage | Accuracy | Integration |
|--------|----------|----------|----------|-------------|
| Tesla | Camera + AI | Limited | High | Proprietary |
| Mobileye | Camera + Chips | Medium | High | OEM Integration |
| groundd | Multi-modal | Comprehensive | Target: 90%+ | Open Source |

## Conclusion

The `groundd` daemon represents a systematic approach to ground-based object detection, complementing `gridd`'s above-ground focus. By maintaining clear architectural boundaries and leveraging multi-modal sensing, it provides comprehensive road surface awareness for enhanced vehicle safety and performance.