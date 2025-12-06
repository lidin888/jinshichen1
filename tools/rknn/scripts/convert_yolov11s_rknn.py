#!/usr/bin/env python3
"""
Convert YOLOv11s ONNX to RKNN INT8 for RK3588
"""

from pathlib import Path
from rknn.api import RKNN


SCRIPT_DIR = Path(__file__).resolve().parent
EXAMPLES_DIR = SCRIPT_DIR.parent / "examples"
DATASET_DIR = SCRIPT_DIR.parent / "dataset"
DEFAULT_OUTPUT = Path(os.getenv("YOLOV11S_RKNN_OUT", "/data/models/yolov11s_rk3588.rknn"))
DEFAULT_ONNX = Path(os.getenv("YOLOV11S_ONNX", EXAMPLES_DIR / "yolo11s.onnx"))
DEFAULT_DATASET = Path(os.getenv("YOLOV11S_DATASET", DATASET_DIR / "yolov11s_int8_dataset.txt"))

def convert_yolov11s():
    rknn = RKNN(verbose=True)

    # Configure
    print("Configuring RKNN...")
    ret = rknn.config(
        mean_values=[[0, 0, 0]],
        std_values=[[255, 255, 255]],
        target_platform='rk3588',
        quantized_dtype='asymmetric_quantized-8',
        optimization_level=3
    )
    if ret != 0:
        print('Config failed!')
        exit(ret)

    # Load ONNX model
    print("Loading YOLOv11s ONNX model...")
    ret = rknn.load_onnx(model=str(DEFAULT_ONNX))
    if ret != 0:
        print('Load ONNX model failed!')
        exit(ret)

    # Build with quantization
    print("Building RKNN model with INT8 quantization...")
    ret = rknn.build(do_quantization=True, dataset=str(DEFAULT_DATASET))
    if ret != 0:
        print('Build RKNN model failed!')
        exit(ret)

    # Export RKNN model
    output_path = DEFAULT_OUTPUT
    print(f"Exporting to {output_path}...")
    ret = rknn.export_rknn(str(output_path))
    if ret != 0:
        print('Export RKNN model failed!')
        exit(ret)

    print(f"✅ Successfully converted YOLOv11s to {output_path}")
    
    import os
    size_mb = os.path.getsize(output_path) / (1024 * 1024)
    print(f"File size: {size_mb:.1f} MB")

    rknn.release()

if __name__ == '__main__':
    convert_yolov11s()
