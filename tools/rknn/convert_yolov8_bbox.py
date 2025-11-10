#!/usr/bin/env python3
"""Convert YOLOv8n/s bbox ONNX to RKNN for RK3588."""
import os
import sys
from pathlib import Path
from rknn.api import RKNN

DATASET_PATH = str(Path(__file__).parent / 'coco_subset_20.txt')

def convert_yolov8_bbox(onnx_path: str, output_path: str, platform: str = "rk3588", quantize: bool = True):
    """Convert YOLOv8 bbox ONNX to RKNN format."""

    if not os.path.exists(onnx_path):
        print(f"❌ ONNX file not found: {onnx_path}")
        return False

    if quantize and not os.path.exists(DATASET_PATH):
        print(f"⚠️  Calibration dataset not found: {DATASET_PATH}")
        print("   Continuing without quantization...")
        quantize = False

    print(f"Converting {Path(onnx_path).name} → {Path(output_path).name}")
    print(f"Platform: {platform}, Quantize: {quantize}")

    # Create RKNN object
    rknn = RKNN(verbose=True)

    # Config
    print('--> Configuring model')
    rknn.config(
        mean_values=[[0, 0, 0]],
        std_values=[[255, 255, 255]],
        target_platform=platform
    )
    print('✅ Config done')

    # Load ONNX
    print('--> Loading ONNX model')
    ret = rknn.load_onnx(model=onnx_path)
    if ret != 0:
        print('❌ Load model failed!')
        rknn.release()
        return False
    print('✅ Load done')

    # Build
    print('--> Building RKNN model')
    ret = rknn.build(do_quantization=quantize, dataset=DATASET_PATH if quantize else None)
    if ret != 0:
        print('❌ Build model failed!')
        rknn.release()
        return False
    print('✅ Build done')

    # Export
    print(f'--> Exporting to {output_path}')
    ret = rknn.export_rknn(output_path)
    if ret != 0:
        print('❌ Export failed!')
        rknn.release()
        return False
    print('✅ Export done')

    # Release
    rknn.release()

    # Check output size
    if os.path.exists(output_path):
        size_mb = os.path.getsize(output_path) / (1024 * 1024)
        print(f"\n✅ SUCCESS: {output_path} ({size_mb:.1f} MB)")
        return True
    else:
        print(f"\n❌ FAILED: Output file not created")
        return False

if __name__ == '__main__':
    # Convert YOLOv8n
    yolov8n_onnx = "/home/vcar/AXCL/models/external_sources/ultralytics/exported/yolov8n.onnx"
    yolov8n_output = "selfdrive/stereod/models/yolov8n_rk3588.rknn"

    print("=" * 60)
    print("Converting YOLOv8n bbox ONNX → RKNN")
    print("=" * 60)
    success_n = convert_yolov8_bbox(yolov8n_onnx, yolov8n_output)

    # Convert YOLOv8s
    yolov8s_onnx = "/home/vcar/AXCL/models/external_sources/ultralytics/exported/yolov8s.onnx"
    yolov8s_output = "selfdrive/stereod/models/yolov8s_rk3588.rknn"

    print("\n" + "=" * 60)
    print("Converting YOLOv8s bbox ONNX → RKNN")
    print("=" * 60)
    success_s = convert_yolov8_bbox(yolov8s_onnx, yolov8s_output)

    print("\n" + "=" * 60)
    print("SUMMARY")
    print("=" * 60)
    print(f"YOLOv8n: {'✅ SUCCESS' if success_n else '❌ FAILED'}")
    print(f"YOLOv8s: {'✅ SUCCESS' if success_s else '❌ FAILED'}")
    print()
