# Surface Evaluation Daemon (surfaced)

The surfaced daemon provides road surface analysis and pothole detection capabilities for EnhancedOpenpilot. It integrates PP-LiteSeg segmentation with pothole-specific axmodel detection to identify road surface anomalies and provide 3D positioning using stereo depth information.

## Features

- **Pothole Detection**: Uses specialized axmodel to detect potholes and road surface anomalies
- **Road Surface Analysis**: Evaluates surface quality and drivability using PP-LiteSeg segmentation
- **3D Positioning**: Integrates with stereod depth maps for accurate 3D object positioning
- **Multi-Camera Support**: Works with road and wide-road camera streams
- **Real-time Processing**: 20 FPS processing on RK3588 NPU
- **Tracking Integration**: Publishes surfaceObjects for trackd/gridd consumption

## Architecture

```
surfaced/
├── surfaced.py          # Main daemon entry point
├── controller.py        # Surface evaluation controller
├── models/              # RKNN models and metadata
├── SConscript          # Build configuration
└── test_surfaced.py    # Test script
```

## Integration

### Input Sources
- **Camera Streams**: Road and wide-road camera feeds via VisionIPC
- **Depth Maps**: Stereo depth information from stereod
- **Calibration**: Camera calibration data for accurate 3D projection
- **PP-LiteSeg**: Optional road surface segmentation

### Output Messages
- **surfaceObjects**: Detected surface anomalies with 3D positioning
  - Potholes, cracks, bumps, rough surfaces
  - 3D coordinates (x, y, depth)
  - Surface type classification
  - Confidence scores

### Message Format
```capnp
surfaceObjects: {
  mdMonoTime: UInt64
  carStateMonoTime: UInt64
  objects: List(SurfaceObject)
  roadSurface: RoadSurface
}
```

## Configuration

### Parameters
- `EOPSurfaceEnabled`: Enable/disable surface evaluation
- `EOPSurfaceAvailable`: System availability flag (auto-set)
- `EOPPotholeModelPath`: Custom pothole model path

### Environment Variables
- `SURFACE_DEBUG`: Enable debug logging
- `SURFACE_DISABLE_NPU`: Force CPU-only processing

## Model Requirements

### Pothole Detection Model
- **Format**: RKNN (RK3588 NPU)
- **Input**: RGB image (640x640)
- **Output**: Detection boxes, confidence, class predictions
- **Classes**: pothole, normal_surface

### PP-LiteSeg Model (Optional)
- **Format**: RKNN
- **Input**: RGB image
- **Output**: Pixel-wise segmentation
- **Classes**: drivable, non_drivable, rough, smooth

## Usage

### Basic Operation
```bash
# Start surfaced daemon
python3 selfdrive/surfaced/surfaced.py

# Run tests
python3 selfdrive/surfaced/test_surfaced.py
```

### Integration with Tracking
The surfaced daemon publishes `surfaceObjects` messages that are consumed by:
- **trackd**: For object tracking and state maintenance
- **gridd**: For occupancy grid and path planning
- **predictd**: For trajectory prediction

### Testing
```bash
# Unit tests
pytest selfdrive/surfaced/test_*.py

# Integration test with synthetic data
python3 selfdrive/surfaced/test_surfaced.py

# Live camera test (requires hardware)
surfaced --test-camera
```

## Performance

### RK3588 Targets
- **Processing Rate**: 20 FPS
- **Latency**: < 50ms per frame
- **NPU Cores**: 2-3 cores recommended
- **Memory**: < 200MB model footprint

### Accuracy Targets
- **Pothole Detection**: > 90% precision, > 85% recall
- **Depth Estimation**: < 10% error within 20m
- **Surface Classification**: > 95% accuracy

## Error Handling

### Fallback Modes
1. **No Models**: Basic texture analysis for surface roughness
2. **No Depth**: 2D detection with estimated depth
3. **No Segmentation**: Simple gradient-based surface analysis
4. **NPU Unavailable**: CPU processing with reduced performance

### Recovery
- Automatic retry on transient failures
- Graceful degradation when components unavailable
- Continuous availability monitoring

## Development

### Adding New Surface Types
1. Update `SurfaceType` enum in cereal/log.capnp
2. Add detection logic in controller
3. Update model training data
4. Add visualization support

### Model Updates
1. Convert new model to RKNN format
2. Update metadata file
3. Test with validation dataset
4. Deploy with A/B testing

### Debugging
```bash
# Enable debug logging
export SURFACE_DEBUG=1

# Monitor messages
 cereal-monitoring surfaceObjects

# Check system status
echo "EOPSurfaceAvailable: $(params_get EOPSurfaceAvailable)"
echo "EOPSurfaceEnabled: $(params_get EOPSurfaceEnabled)"
```

## Safety Considerations

- Surface objects are advisory only - not safety-critical
- Objects marked as stationary (potholes don't move)
- Confidence thresholds prevent false positives
- Integration with existing safety systems
- Driver remains responsible for road awareness

## Future Enhancements

- **Multi-Scale Detection**: Different models for near/far objects
- **Temporal Consistency**: Track surface objects across frames
- **Weather Adaptation**: Adjust detection for wet/icy conditions
- **Learning System**: Collect data for model improvement
- **3D Reconstruction**: Build detailed road surface maps