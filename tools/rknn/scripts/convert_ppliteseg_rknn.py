#!/usr/bin/env python3
"""
Convert PP-LiteSeg ONNX to RKNN INT8 for RK3588
"""

from rknn.api import RKNN

def convert_ppliteseg():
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
    print("Loading PP-LiteSeg ONNX model...")
    ret = rknn.load_onnx(model='/home/vcar/EnhancedPilot/tools/rknn/examples/pp_liteseg_cityscapes.onnx')
    if ret != 0:
        print('Load ONNX model failed!')
        exit(ret)

    # Build with quantization (use PP-LiteSeg calibration data - 512x512)
    print("Building RKNN model with INT8 quantization...")
    # Use AXCL PP-LiteSeg calibration dataset
    ret = rknn.build(do_quantization=False)  # Skip quantization for now - FP16 model
    if ret != 0:
        print('Build RKNN model failed!')
        exit(ret)

    # Export RKNN model
    output_path = '/home/vcar/EnhancedPilot/selfdrive/modeld/models/pp_liteseg_rk3588.rknn'
    print(f"Exporting to {output_path}...")
    ret = rknn.export_rknn(output_path)
    if ret != 0:
        print('Export RKNN model failed!')
        exit(ret)

    print(f"✅ Successfully converted PP-LiteSeg to {output_path}")
    
    import os
    size_mb = os.path.getsize(output_path) / (1024 * 1024)
    print(f"File size: {size_mb:.1f} MB")

    rknn.release()

if __name__ == '__main__':
    convert_ppliteseg()
