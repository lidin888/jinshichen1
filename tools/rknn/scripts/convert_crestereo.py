#!/usr/bin/env python3
"""
Convert CREStereo ONNX to RKNN INT8 with optimization rules disabled
"""

from rknn.api import RKNN
from pathlib import Path

from tools.rknn.scripts._paths import EXAMPLES_DIR, DATASET_DIR, resolve_path

DEFAULT_ONNX = resolve_path("CRESTEREO_ONNX", EXAMPLES_DIR / "crestereo_init_iter2_480x640.onnx")
DEFAULT_DATASET = resolve_path("CRESTEREO_DATASET", DATASET_DIR / "crestereo_calib.txt")
DEFAULT_OUTPUT = resolve_path("CRESTEREO_RKNN_OUT", Path("/data/models/crestereo_rk3588.rknn"))

def convert_crestereo():
    rknn = RKNN(verbose=True)

    # Configure with disabled optimization rules
    print("Configuring RKNN with disabled reshape optimization...")
    ret = rknn.config(
        mean_values=[[0, 0, 0], [0, 0, 0]],
        std_values=[[255, 255, 255], [255, 255, 255]],
        target_platform='rk3588',
        quantized_dtype='asymmetric_quantized-8',
        optimization_level=3,
        disable_rules=['replace_inner_dim_shuffle_tp_rs_to_rs_gather', 'swap_transpose_reshape']
    )
    if ret != 0:
        print('Config failed!')
        exit(ret)

    # Load ONNX model
    print("Loading CREStereo ONNX model...")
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

    print(f"✅ Successfully converted CREStereo to {output_path}")

    rknn.release()

if __name__ == '__main__':
    convert_crestereo()
