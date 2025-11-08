# Surface Evaluation Models

This directory contains the RKNN models for road surface analysis and pothole detection.

## Required Models

### 1. Pothole Detection Model
- **File**: `pothole_detection.rknn`
- **Purpose**: Detects potholes and road surface anomalies
- **Input**: RGB image (640x640 recommended)
- **Output**: Detection boxes, confidence scores, class predictions
- **Source**: Convert from trained ONNX/TensorFlow model using RKNN toolkit

### 2. PP-LiteSeg Model (Optional)
- **File**: `pp_liteseg.rknn`
- **Purpose**: Road surface segmentation for drivable area analysis
- **Input**: RGB image
- **Output**: Pixel-wise segmentation masks
- **Source**: Convert from PaddlePaddle PP-LiteSeg model

### 3. Model Metadata
- **File**: `pothole_metadata.pkl`
- **Purpose**: Input/output shapes, normalization parameters, class mappings
- **Format**: Python pickle containing dict with model configuration

## Model Conversion

### Pothole Detection Model
```bash
# Convert from ONNX to RKNN
rknn_convert \
  --model pothole_detection.onnx \
  --output pothole_detection.rknn \
  --target rk3588 \
  --input-size 640,640,3 \
  --mean 123.675,116.28,103.53 \
  --std 58.395,57.12,57.375
```

### PP-LiteSeg Model
```bash
# Convert from PaddlePaddle to RKNN
rknn_convert \
  --model pp_liteseg.pdmodel \
  --output pp_liteseg.rknn \
  --target rk3588 \
  --input-size 512,512,3
```

## Metadata Format

The metadata file should contain:
```python
{
    'input_shapes': {
        'image': [1, 3, 640, 640]
    },
    'output_shapes': {
        'boxes': [1, 100, 4],
        'scores': [1, 100],
        'classes': [1, 100]
    },
    'output_slices': {
        'boxes': slice(0, 400),
        'scores': slice(400, 500),
        'classes': slice(500, 600)
    },
    'num_classes': 2,  # pothole, normal
    'class_names': ['pothole', 'normal'],
    'input_mean': [123.675, 116.28, 103.53],
    'input_std': [58.395, 57.12, 57.375]
}
```

## Performance Targets

- **Processing FPS**: 20 FPS minimum
- **Latency**: < 50ms per frame
- **NPU Utilization**: 2-3 cores recommended
- **Memory**: < 200MB model size

## Integration Notes

- Models are loaded lazily on first use
- Fallback to CPU processing if NPU unavailable
- Supports dynamic input sizes within model constraints
- Automatic batch size optimization for throughput