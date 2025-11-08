# Ground Evaluation Daemon (groundd)

The `groundd` daemon provides ground-based static object detection and road surface analysis for EnhancedOpenpilot. It is the companion to `gridd` - while `gridd` handles **moving objects above ground** (vehicles, pedestrians, traffic lights), `groundd` focuses on **static objects on/below ground** (potholes, speedbumps, road edges, surface quality).

## Quick Start

```bash
# Start ground evaluation daemon
python3 selfdrive/groundd/groundd.py

# Run tests with synthetic data
python3 selfdrive/groundd/test_groundd.py

# Test with live camera (requires hardware)
groundd --test-camera
```

## Architecture

### Ground vs Above-Ground Separation
```
Height Classification:
┌─────────────────────────────────────┐
│  Above Ground (> 0.5m)             │ ← gridd domain
│  ├── Moving vehicles                 │
│  ├── Pedestrians                    │
│  ├── Traffic lights                 │
│  └── Dynamic obstacles              │
├─────────────────────────────────────┤
│  Ground Level (±0.5m)              │ ← boundary layer  
├─────────────────────────────────────┤
│  Below Ground (< -0.1m)            │ ← groundd domain  
│  ├── Potholes (depressions)         │
│  ├── Speed bumps (elevations)       │
│  ├── Road cracks                    │
│  └── Surface roughness              │
└─────────────────────────────────────┘
```

## Features

### Core Detection Capabilities
- **🕳️ Pothole Detection**: Depression identification with depth estimation
- **🚧 Speed Bump Detection**: Elevated surface identification  
- **🛣️ Road Edge Detection**: Boundary and shoulder identification
- **📊 Surface Quality Assessment**: Roughness and drivability scoring
- **🔍 Crack Detection**: Linear surface discontinuity identification

### Advanced Analysis
- **3D Positioning**: Stereo depth integration for accurate positioning
- **Surface Classification**: Material and condition assessment
- **Temporal Consistency**: Multi-frame object tracking
- **Weather Adaptation**: Condition-aware detection tuning

### Integration
- **VisionIPC**: Camera stream integration
- **Stereo Depth**: 3D positioning from stereod
- **PP-LiteSeg**: Surface segmentation fusion
- **Messaging**: surfaceObjects publication

## Installation

### Dependencies
```bash
# Core dependencies (already in openpilot)
pip install numpy opencv-python cereal messaging

# Optional RKNN acceleration
pip install rknn-toolkit2  # For RK3588 NPU
```

### Model Setup
```bash
# Download pre-trained models
cd selfdrive/groundd/models
wget https://example.com/pothole_detection.rknn
wget https://example.com/pp_liteseg.rknn
wget https://example.com/pothole_metadata.pkl
```

## Configuration

### Parameters
```bash
# Enable ground evaluation
params_set EOPGroundEnabled true

# Set model paths
params_set EOPPotholeModelPath /data/models/pothole_detection.rknn
params_set EOPSurfaceModelPath /data/models/pp_liteseg.rknn

# Configure detection sensitivity
params_set EOPGroundSensitivity 0.7
params_set EOPMinPotholeDepth 0.05  # 5cm minimum
```

### Environment Variables
```bash
export GROUND_DEBUG=1           # Enable debug logging
export GROUND_DISABLE_NPU=1     # Force CPU processing
export GROUND_TEST_MODE=1       # Enable test mode
```

## Usage Examples

### Basic Operation
```python
from openpilot.selfdrive.groundd import GroundDaemon

# Create daemon
daemon = GroundDaemon()

# Run processing loop
daemon.run()
```

### Processing Single Frame
```python
from openpilot.selfdrive.groundd.controller import GroundController
import numpy as np

# Create controller
controller = GroundController()

# Process frame (with optional depth map)
frame = np.zeros((720, 1280, 3), dtype=np.uint8)
depth = np.zeros((720, 1280), dtype=np.float32)

result = controller.process_frame(frame, depth_map=depth)

# Access results
for obj in result.objects:
    print(f"Detected {obj.surface_type} at ({obj.d_rel:.1f}m, {obj.y_rel:.1f}m)")
    print(f"  Confidence: {obj.confidence:.2f}")
    print(f"  Size: {obj.width:.2f}m x {obj.length:.2f}m x {obj.depth:.2f}m")
```

### Message Integration
```python
import cereal.messaging as messaging

# Subscribe to ground objects
sm = messaging.SubMaster(["surfaceObjects"])

while True:
    sm.update()
    if sm.updated["surfaceObjects"]:
        ground_msg = sm["surfaceObjects"]
        
        # Process ground objects
        for obj in ground_msg.objects:
            if obj.surfaceType == 'pothole' and obj.prob > 0.7:
                print(f"Pothole detected at {obj.dRel:.1f}m ahead!")
```

## Message Format

### surfaceObjects Message
```capnp
struct SurfaceObjects {
  mdMonoTime @0 :UInt64;
  carStateMonoTime @1 :UInt64;
  objects @2 :List(SurfaceObject);
  roadSurface @3 :RoadSurface;

  struct SurfaceObject {
    trackId @0 :UInt64;
    prob @1 :Float32;
    dRel @2 :Float32;     // Forward distance (m)
    yRel @3 :Float32;     // Lateral distance (m)
    vRel @4 :Float32;     // Relative velocity (m/s)
    
    x @5 :List(Float32);  // Trajectory points
    y @6 :List(Float32);
    xStd @7 :Float32;     // Position uncertainty
    yStd @8 :Float32;
    
    surfaceType @9 :SurfaceType;
    depth @10 :Float32;   // Depth/height (m)
    width @11 :Float32;   // Width (m)
    length @12 :Float32;  // Length (m)
    
    cameraSources @13 :List(Text);
    measured @14 :Bool;
    stationary @15 :Bool = true;  // Ground objects don't move
  }
  
  struct RoadSurface {
    drivableProb @0 :Float32;
    surfaceType @1 :SurfaceType;
    roughness @2 :Float32;  // 0.0 = smooth, 1.0 = very rough
  }
}
```

### Surface Types
```capnp
enum SurfaceType {
  unknown @0;
  smooth @1;      // Normal asphalt/concrete
  rough @2;       // Rough surface, minor bumps
  pothole @3;     // Pothole or major depression
  crack @4;       // Surface crack
  bump @5;        // Speed bump or raised area
  wet @6;         // Wet surface
  icy @7;         // Icy/slippery surface
  debris @8;      // Debris on surface
}
```

## Model Information

### Pothole Detection Model
- **Format**: RKNN (RK3588 NPU optimized)
- **Input**: RGB image (640×640)
- **Output**: Detection boxes + confidence scores
- **Classes**: pothole, normal_surface, crack, bump
- **Performance**: 20 FPS on RK3588 NPU

### Surface Quality Model
- **Format**: RKNN or ONNX
- **Input**: RGB image + depth map
- **Output**: Surface roughness score (0.0-1.0)
- **Classes**: smooth, rough, very_rough
- **Integration**: PP-LiteSeg fusion

## Performance

### RK3588 Performance
- **Frame Rate**: 20 FPS
- **Latency**: < 50ms per frame
- **NPU Utilization**: 2-3 cores
- **Memory**: < 200MB model footprint
- **Power**: < 5W total consumption

### Accuracy Targets
- **Pothole Detection**: > 90% precision, > 85% recall
- **Depth Accuracy**: < 10% error within 20m
- **Surface Classification**: > 95% accuracy
- **Position Accuracy**: < 0.5m lateral, < 1.0m longitudinal

## Testing

### Unit Tests
```bash
# Run controller tests
python3 -m pytest selfdrive/groundd/test_controller.py

# Run integration tests
python3 -m pytest selfdrive/groundd/test_integration.py

# Run performance tests
python3 -m pytest selfdrive/groundd/test_performance.py
```

### Synthetic Testing
```bash
# Test with generated data
python3 selfdrive/groundd/test_groundd.py --synthetic

# Test visualization
python3 selfdrive/groundd/test_groundd.py --visualize

# Test specific scenarios
python3 selfdrive/groundd/test_groundd.py --scenario pothole
```

### Hardware Testing
```bash
# Test with live camera
python3 selfdrive/groundd/groundd.py --test-camera

# Test NPU acceleration
python3 selfdrive/groundd/groundd.py --test-npu

# Benchmark performance
python3 selfdrive/groundd/groundd.py --benchmark
```

## Integration

### With gridd
```python
# gridd can subscribe to surfaceObjects for grid occupancy
# Ground objects are treated as static obstacles in the grid
```

### With trackd
```python
# trackd can optionally track ground objects for consistency
# Ground objects are marked as stationary (vRel = 0)
```

### With predictd
```python
# predictd uses ground objects for trajectory planning
# Potholes and bumps affect comfort and safety predictions
```

### With modeld
```python
# modeld can use ground surface info for enhanced predictions
# Surface quality affects vehicle dynamics modeling
```

## Troubleshooting

### Common Issues

**Model Loading Failures**
```bash
# Check model files exist
ls -la selfdrive/groundd/models/

# Verify RKNN runtime
python3 -c "import rknn_runtime; print('RKNN available')"

# Test CPU fallback
export GROUND_DISABLE_NPU=1
```

**Camera Connection Issues**
```bash
# Check VisionIPC streams
visionipc_available_streams

# Test camera connectivity
camerad --test-connection

# Verify camera permissions
ls -la /dev/video*
```

**Performance Issues**
```bash
# Monitor CPU usage
top -p $(pgrep groundd)

# Check NPU utilization
rknn_monitor

# Profile memory usage
valgrind --tool=massif python3 groundd.py
```

### Debug Mode
```bash
# Enable verbose logging
export GROUND_DEBUG=1
export GROUND_LOG_LEVEL=DEBUG

# Run with profiling
python3 -m cProfile -o groundd.prof groundd.py

# Analyze profiling results
python3 -m pstats groundd.prof
```

## Development

### Adding New Surface Types
1. Update `SurfaceType` enum in cereal schema
2. Add detection logic in controller
3. Update model training data
4. Add visualization support

### Model Updates
1. Convert new model to RKNN format
2. Update metadata configuration
3. Validate with test dataset
4. Deploy with A/B testing

### Performance Optimization
1. Profile with py-spy or cProfile
2. Optimize hot paths (usually inference)
3. Batch processing where possible
4. Memory pool allocation

## Safety Considerations

- **Advisory Only**: Ground objects are not safety-critical
- **Conservative Defaults**: When uncertain, assume smooth surface
- **Redundant Detection**: Multiple methods for reliability
- **Graceful Degradation**: Continues operation with reduced capability
- **Driver Responsibility**: Driver remains responsible for road awareness

## Contributing

### Code Style
- Follow existing openpilot conventions
- Use type hints for new code
- Add tests for new features
- Document public APIs

### Testing Requirements
- Unit tests for new functionality
- Integration tests for messaging
- Performance benchmarks
- Real-world validation

### Submission Process
1. Fork and create feature branch
2. Implement with tests
3. Validate on hardware
4. Submit pull request with results

## License

This project is part of EnhancedOpenpilot and follows the same licensing terms. See the main repository LICENSE file for details.
