#!/usr/bin/env python3
"""
Convert CREStereo ONNX to RKNN INT8 with optimization rules disabled
"""

from rknn.api import RKNN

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
    ret = rknn.load_onnx(model='/home/vcar/EnhancedPilot/tools/rknn/examples/crestereo_init_iter2_480x640.onnx')
    if ret != 0:
        print('Load ONNX model failed!')
        exit(ret)

    # Build with quantization
    print("Building RKNN model with INT8 quantization...")
    ret = rknn.build(do_quantization=True, dataset='/home/vcar/EnhancedPilot/tools/rknn/dataset/crestereo_calib.txt')
    if ret != 0:
        print('Build RKNN model failed!')
        exit(ret)

    # Export RKNN model
    output_path = '/home/vcar/EnhancedPilot/selfdrive/modeld/models/crestereo_rk3588.rknn'
    print(f"Exporting to {output_path}...")
    ret = rknn.export_rknn(output_path)
    if ret != 0:
        print('Export RKNN model failed!')
        exit(ret)

    print(f"✅ Successfully converted CREStereo to {output_path}")

    rknn.release()

if __name__ == '__main__':
    convert_crestereo()
