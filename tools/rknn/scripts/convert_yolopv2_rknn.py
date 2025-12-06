#!/usr/bin/env python3
"""
Convert YOLOPv2 ONNX to RKNN INT8 for RK3588
"""

from pathlib import Path
from rknn.api import RKNN

from tools.rknn.scripts._paths import EXAMPLES_DIR, DATASET_DIR, resolve_path

DEFAULT_ONNX = resolve_path("YOLOPV2_ONNX", EXAMPLES_DIR / "YOLOPv2.onnx")
DEFAULT_OUTPUT = resolve_path("YOLOPV2_RKNN_OUT", Path("/data/models/yolopv2_rk3588.rknn"))
DEFAULT_DATASET = resolve_path("YOLOPV2_DATASET", DATASET_DIR / "yolo_int8_dataset_abs.txt")

def convert_yolopv2():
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
    print("Loading YOLOPv2 ONNX model...")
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
    output_path = Path(DEFAULT_OUTPUT)
    print(f"Exporting to {output_path}...")
    ret = rknn.export_rknn(str(output_path))
    if ret != 0:
        print('Export RKNN model failed!')
        exit(ret)

    print(f"✅ Successfully converted YOLOPv2 to {output_path}")

    rknn.release()

if __name__ == '__main__':
    convert_yolopv2()
