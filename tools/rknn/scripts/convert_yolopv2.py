#!/usr/bin/env python3
"""Convert YOLOPv2 ONNX to INT8 RKNN"""
import sys
from pathlib import Path

from rknnlite.api import RKNNLite

from tools.rknn.scripts._paths import EXAMPLES_DIR, DATASET_DIR, resolve_path

# Paths
onnx_model = resolve_path("YOLOPV2_ONNX", EXAMPLES_DIR / "YOLOPv2.onnx")
output_rknn = resolve_path("YOLOPV2_RKNN_OUT", Path("/data/models/yolopv2_rk3588.rknn"))
dataset_file = resolve_path("YOLOPV2_DATASET", DATASET_DIR / "yolo_int8_dataset_abs.txt")

print(f"Converting {onnx_model.name} to INT8 RKNN...")
print(f"Using dataset: {dataset_file}")

# Create RKNN object
rknn = RKNNLite()

# Config
print("\n[1/4] Configuring RKNN...")
ret = rknn.config(
    target_platform='rk3588',
    quantized_dtype='asymmetric_quantized-8',
    quantized_algorithm='normal',
    quantized_method='channel',
    optimization_level=3,
    compress_weight=True,
    float_dtype='float16'
)
if ret != 0:
    print(f"Config failed: {ret}")
    sys.exit(1)

# Load ONNX
print("\n[2/4] Loading ONNX model...")
ret = rknn.load_onnx(model=str(onnx_model))
if ret != 0:
    print(f"Load ONNX failed: {ret}")
    sys.exit(1)

# Build with quantization
print("\n[3/4] Building RKNN with INT8 quantization...")
print(f"This may take 10-15 minutes...")
ret = rknn.build(do_quantization=True, dataset=str(dataset_file))
if ret != 0:
    print(f"Build failed: {ret}")
    sys.exit(1)

# Export
print("\n[4/4] Exporting RKNN model...")
output_rknn.parent.mkdir(parents=True, exist_ok=True)
ret = rknn.export_rknn(str(output_rknn))
if ret != 0:
    print(f"Export failed: {ret}")
    sys.exit(1)

rknn.release()

print(f"\n✅ Success! Saved to: {output_rknn}")
print(f"File size: {output_rknn.stat().st_size / 1024 / 1024:.1f} MB")
