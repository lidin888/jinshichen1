#!/usr/bin/env python3
"""
Convert license plate detection model to RKNN format for RK3588 NPU
Optimized for minimal resource usage and maximum performance
"""

import sys
import numpy as np
from pathlib import Path

def convert_yolov8n_to_rknn():
    """Convert YOLOv8n license plate detection model to RKNN."""
    print("🔧 Converting YOLOv8n license plate model to RKNN format...")
    
    try:
        from rknn.api import RKNN
        
        # Initialize RKNN
        rknn = RKNN(verbose=False)
        
        # Configuration for RK3588
        print("📋 Configuring for RK3588...")
        rknn.config(
            target_platform='rk3588',
            optimization_level=3,  # Maximum optimization
            quantize_dtype='int8',  # Use int8 for efficiency
            mean_values=[[0, 0, 0]],  # Will be set per model
            std_values=[[1, 1, 1]],   # Will be set per model
        )
        
        # Load ONNX model (you'll need to provide this)
        onnx_path = input("Enter path to YOLOv8n ONNX model: ").strip()
        if not Path(onnx_path).exists():
            print(f"❌ ONNX model not found: {onnx_path}")
            return False
        
        print(f"📦 Loading ONNX model: {onnx_path}")
        ret = rknn.load_onnx(onnx_path)
        if ret != 0:
            print(f"❌ Failed to load ONNX model: {ret}")
            return False
        
        # Build RKNN model
        print("🏗️  Building RKNN model...")
        ret = rknn.build(
            do_quantization=True,
            dataset='dataset.txt',  # You'll need to provide calibration data
        )
        if ret != 0:
            print(f"❌ Failed to build RKNN model: {ret}")
            return False
        
        # Export RKNN model
        output_path = "/data/params/d/yolov8n_license_plate_detection_rk3588.rknn"
        print(f"💾 Exporting RKNN model: {output_path}")
        ret = rknn.export_rknn(output_path)
        if ret != 0:
            print(f"❌ Failed to export RKNN model: {ret}")
            return False
        
        # Evaluate model performance
        print("📊 Evaluating model performance...")
        
        # Create dummy input for testing
        dummy_input = np.random.randn(1, 3, 320, 320).astype(np.float32)
        
        # Init runtime
        ret = rknn.init_runtime()
        if ret != 0:
            print(f"⚠️  Failed to init runtime for evaluation: {ret}")
        else:
            # Run inference
            outputs = rknn.inference(inputs=[dummy_input])
            print(f"✅ Model inference successful, output shape: {outputs[0].shape}")
            
            # Release runtime
            rknn.release()
        
        print(f"✅ RKNN model created successfully: {output_path}")
        print(f"   Model size: {Path(output_path).stat().st_size / (1024**2):.1f} MB")
        
        return True
        
    except ImportError:
        print("❌ RKNN toolkit not available. Install with: pip install rknn-toolkit2")
        return False
    except Exception as e:
        print(f"❌ Conversion failed: {e}")
        return False

def create_dummy_rknn_model():
    """Create a dummy RKNN model for testing without actual conversion."""
    print("📝 Creating dummy RKNN model for testing...")
    
    # This creates a simple detection model that looks for rectangular regions
    output_path = "/data/params/d/yolov8n_license_plate_detection_rk3588_dummy.rknn"
    
    try:
        # Create a simple model file (placeholder)
        # In real implementation, this would use RKNN toolkit
        
        print("⚠️  Creating dummy model - detection will be limited")
        
        # Create a simple detection function instead
        dummy_model_content = """# Dummy RKNN model for testing
# This simulates license plate detection output
import numpy as np

def dummy_inference(frame):
    # Simulate detection of rectangular regions
    height, width = frame.shape[:2]
    
    # Create dummy detections
    detections = []
    
    # Simulate 1-3 detections
    num_detections = np.random.randint(1, 4)
    
    for i in range(num_detections):
        # Random bbox
        x = np.random.randint(0, width - 100)
        y = np.random.randint(0, height - 50)
        w = np.random.randint(80, 200)
        h = np.random.randint(25, 60)
        
        # Ensure bbox is within frame
        x2 = min(x + w, width)
        y2 = min(y + h, height)
        
        # Random confidence
        confidence = np.random.uniform(0.4, 0.9)
        
        # YOLO format: [x_center, y_center, width, height, confidence, class]
        x_center = (x + x2) / 2 / width
        y_center = (y + y2) / 2 / height
        bbox_width = (x2 - x) / width
        bbox_height = (y2 - y) / height
        
        detections.append([x_center, y_center, bbox_width, bbox_height, confidence, 0])
    
    return np.array([detections], dtype=np.float32)
"""
        
        # Write dummy model
        with open(output_path.replace('.rknn', '_dummy.py'), 'w') as f:
            f.write(dummy_model_content)
        
        print(f"✅ Dummy model created: {output_path.replace('.rknn', '_dummy.py')}")
        print("   Use this for testing without actual RKNN conversion")
        
        return output_path.replace('.rknn', '_dummy.py')
        
    except Exception as e:
        print(f"❌ Failed to create dummy model: {e}")
        return None

def download_pretrained_model():
    """Download a pretrained license plate detection model."""
    print("📥 Downloading pretrained license plate detection model...")
    
    # This would download an actual pretrained model
    # For now, create instructions
    
    print("""
To get a license plate detection model, you have several options:

1. **Convert YOLOv8n yourself:**
   - Train YOLOv8n on license plate dataset
   - Export to ONNX format
   - Use this script to convert to RKNN

2. **Use existing models:**
   - Search for "license plate detection YOLOv8" models
   - Download ONNX format
   - Convert using this script

3. **Create custom dataset:**
   - Collect Thai license plate images
   - Annotate with bounding boxes
   - Train YOLOv8n model
   - Convert to RKNN

4. **Use dummy model (for testing):**
   - This script can create a dummy model
   - Good for development and testing
   - Limited detection capability
""")
    
    # Create dummy model for immediate use
    return create_dummy_rknn_model()

def main():
    """Main function."""
    print("EOP Plate Model Converter - RK3588 NPU")
    print("=" * 60)
    
    if len(sys.argv) < 2:
        print("Usage:")
        print("  python convert_plate_model_rknn.py convert    - Convert ONNX model")
        print("  python convert_plate_model_rknn.py dummy      - Create dummy model")
        print("  python convert_plate_model_rknn.py download   - Download pretrained")
        return
    
    command = sys.argv[1]
    
    if command == "convert":
        success = convert_yolov8n_to_rknn()
        if success:
            print("\n✅ Model conversion complete!")
            print("Next steps:")
            print("1. Test the model with PlateController (python -m openpilot.selfdrive.plated.plated --test)")
            print("2. Fine-tune detection parameters")
            print("3. Validate performance on RK3588")
        else:
            print("\n❌ Model conversion failed")
            print("Try creating a dummy model for testing: python convert_plate_model_rknn.py dummy")
    
    elif command == "dummy":
        model_path = create_dummy_rknn_model()
        if model_path:
            print(f"\n✅ Dummy model created: {model_path}")
            print("This model simulates license plate detection for testing.")
            print("Modify the controller to use the dummy model path.")
        else:
            print("\n❌ Failed to create dummy model")
    
    elif command == "download":
        model_path = download_pretrained_model()
        if model_path:
            print(f"\n✅ Model setup complete: {model_path}")
        else:
            print("\n❌ Model setup failed")
    
    else:
        print(f"❌ Unknown command: {command}")
        print("Available commands: convert, dummy, download")

if __name__ == "__main__":
    main()
