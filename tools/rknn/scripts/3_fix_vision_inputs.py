#!/usr/bin/env python3
"""
Step 3: Fix vision model inputs (UINT8 → FLOAT32)
This is required for models with UINT8 image inputs that RKNN toolkit can't handle
"""
import sys
from pathlib import Path
import onnx
from onnx import TensorProto

def modify_vision_inputs(input_path, output_path, inputs_to_modify=None, target_dtype=TensorProto.FLOAT):
    """Convert vision model inputs from UINT8 to FLOAT32 and remove Cast nodes"""
    print(f"\n{'='*80}")
    print(f"Fixing vision inputs: {input_path.name}")
    print(f"{'='*80}\n")

    if inputs_to_modify is None:
        inputs_to_modify = ['img', 'big_img']

    print(f"Loading model: {input_path}")
    model = onnx.load(str(input_path))
    graph = model.graph

    # Check current input types
    print("\nCurrent inputs:")
    for inp in graph.input:
        dtype = onnx.TensorProto.DataType.Name(inp.type.tensor_type.elem_type)
        print(f"  {inp.name}: {dtype}")

    nodes_to_remove = []
    cast_output_to_original_input = {}

    print(f"\n1. Modifying input types to {onnx.TensorProto.DataType.Name(target_dtype)}")
    modified = False
    for inp in graph.input:
        if inp.name in inputs_to_modify:
            original_type = onnx.TensorProto.DataType.Name(inp.type.tensor_type.elem_type)
            print(f"  {inp.name}: {original_type} -> {onnx.TensorProto.DataType.Name(target_dtype)}")
            inp.type.tensor_type.elem_type = target_dtype
            modified = True

    if not modified:
        print("  No UINT8 inputs found, skipping modification")
        return input_path

    print("\n2. Finding Cast nodes connected to modified inputs")
    for node in graph.node:
        if node.op_type == 'Cast' and len(node.input) == 1 and node.input[0] in inputs_to_modify:
            original_input_name = node.input[0]
            cast_output_name = node.output[0]
            print(f"  Found Cast: {node.name}, input: {original_input_name}")
            nodes_to_remove.append(node)
            cast_output_to_original_input[cast_output_name] = original_input_name

    print("\n3. Redirecting subsequent nodes to use original inputs")
    for node in graph.node:
        for i in range(len(node.input)):
            input_name = node.input[i]
            if input_name in cast_output_to_original_input:
                original_input_name = cast_output_to_original_input[input_name]
                print(f"  {node.name}: {input_name} -> {original_input_name}")
                node.input[i] = original_input_name

    print("\n4. Removing Cast nodes")
    for node in nodes_to_remove:
        print(f"  Removing: {node.name}")
        graph.node.remove(node)

    print("\n5. Cleaning up ValueInfo")
    value_info_to_remove = set(cast_output_to_original_input.keys())
    if value_info_to_remove:
        new_value_info = [vi for vi in graph.value_info if vi.name not in value_info_to_remove]
        while len(graph.value_info) > 0:
            graph.value_info.pop()
        graph.value_info.extend(new_value_info)
        print(f"  Removed {len(value_info_to_remove)} ValueInfo entries")

    print("\n6. Running shape inference")
    try:
        model = onnx.shape_inference.infer_shapes(model)
        print("  ✓ Shape inference completed")
    except Exception as e:
        print(f"  Warning: {e}")

    print(f"\n7. Saving to: {output_path}")
    onnx.save(model, str(output_path))

    print(f"✓ Vision input modification complete!\n")

    return output_path

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python 3_fix_vision_inputs.py <input.onnx> [output.onnx]")
        print("  Modifies img/big_img inputs from UINT8 to FLOAT32")
        sys.exit(1)

    input_path = Path(sys.argv[1])

    if len(sys.argv) >= 3:
        output_path = Path(sys.argv[2])
    else:
        output_path = input_path.parent / f"{input_path.stem}_fp32.onnx"

    if not input_path.exists():
        print(f"Error: Input file not found: {input_path}")
        sys.exit(1)

    modify_vision_inputs(input_path, output_path)
