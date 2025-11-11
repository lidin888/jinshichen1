#!/usr/bin/env python3
"""
Convert FP16 ONNX models to FP32 for better INT8 quantization.

RKNN Toolkit has difficulty quantizing FP16→INT8 directly.
This script converts FP16→FP32 first, allowing RKNN to properly quantize FP32→INT8.
"""
import onnx
from onnx import numpy_helper, TensorProto
import numpy as np
from pathlib import Path
import sys


def convert_fp16_to_fp32(model_path, output_path):
    """Convert all FP16 tensors in ONNX model to FP32."""
    print(f"Loading {model_path}...")
    model = onnx.load(model_path)

    # Convert initializers (weights)
    fp16_count = 0
    for init in model.graph.initializer:
        if init.data_type == TensorProto.FLOAT16:
            fp16_count += 1
            # Convert FP16 tensor to FP32
            tensor_fp16 = numpy_helper.to_array(init)
            tensor_fp32 = tensor_fp16.astype(np.float32)

            # Replace tensor data
            init.ClearField('raw_data')
            init.ClearField('float_data')
            init.data_type = TensorProto.FLOAT
            init.raw_data = tensor_fp32.tobytes()

    # Update value_info (intermediate tensors)
    for value_info in model.graph.value_info:
        if value_info.type.tensor_type.elem_type == TensorProto.FLOAT16:
            value_info.type.tensor_type.elem_type = TensorProto.FLOAT

    # Update inputs
    for input_info in model.graph.input:
        if input_info.type.tensor_type.elem_type == TensorProto.FLOAT16:
            input_info.type.tensor_type.elem_type = TensorProto.FLOAT

    # Update outputs
    for output_info in model.graph.output:
        if output_info.type.tensor_type.elem_type == TensorProto.FLOAT16:
            output_info.type.tensor_type.elem_type = TensorProto.FLOAT

    print(f"  Converted {fp16_count} FP16 tensors to FP32")

    # Save converted model
    print(f"Saving to {output_path}...")
    onnx.save(model, output_path)

    # Verify
    input_size = Path(model_path).stat().st_size / (1024**2)
    output_size = Path(output_path).stat().st_size / (1024**2)
    print(f"  Input size: {input_size:.1f} MB (FP16)")
    print(f"  Output size: {output_size:.1f} MB (FP32)")
    print(f"  Size increase: {(output_size/input_size - 1)*100:.1f}%")
    print(f"✓ Conversion complete!")


if __name__ == '__main__':
    if len(sys.argv) < 3:
        print("Usage: python3 convert_fp16_to_fp32.py <input_fp16.onnx> <output_fp32.onnx>")
        sys.exit(1)

    input_path = sys.argv[1]
    output_path = sys.argv[2]

    if not Path(input_path).exists():
        print(f"Error: Input file not found: {input_path}")
        sys.exit(1)

    convert_fp16_to_fp32(input_path, output_path)
