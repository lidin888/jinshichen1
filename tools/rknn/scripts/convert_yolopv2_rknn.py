#!/usr/bin/env python3
"""
Convert YOLOPv2 ONNX to RKNN INT8 for RK3588
"""

from rknn.api import RKNN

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
    ret = rknn.load_onnx(model='/home/vcar/EnhancedPilot/tools/rknn/examples/YOLOPv2.onnx')
    if ret != 0:
        print('Load ONNX model failed!')
        exit(ret)

    # Build with quantization
    print("Building RKNN model with INT8 quantization...")
    ret = rknn.build(do_quantization=True, dataset='/home/vcar/EnhancedPilot/tools/rknn/dataset/yolo_int8_dataset_abs.txt')
    if ret != 0:
        print('Build RKNN model failed!')
        exit(ret)

    # Export RKNN model
    output_path = '/home/vcar/EnhancedPilot/selfdrive/stereod/models/yolopv2_rk3588.rknn'
    print(f"Exporting to {output_path}...")
    ret = rknn.export_rknn(output_path)
    if ret != 0:
        print('Export RKNN model failed!')
        exit(ret)

    print(f"✅ Successfully converted YOLOPv2 to {output_path}")

    rknn.release()

if __name__ == '__main__':
    convert_yolopv2()
