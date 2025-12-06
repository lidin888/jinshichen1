#!/usr/bin/env python3
"""
Replace Einsum operations with equivalent MatMul + Transpose operations.

Einsum equation: bchw,bkc->bkhw
This is: (B, C, H, W) @ (B, K, C) -> (B, K, H, W)

Equivalent to:
1. Transpose input1 from (B, C, H, W) to (B, C, H*W)
2. Transpose input2 from (B, K, C) to (B, C, K)
3. MatMul: (B, C, H*W) @ (B, C, K) -> (B, K, H*W)
4. Reshape back to (B, K, H, W)
"""

import onnx
from onnx import helper, numpy_helper
import numpy as np
from pathlib import Path

from tools.rknn.scripts._paths import EXAMPLES_DIR, resolve_path

def replace_einsum_with_matmul(model_path, output_path):
    model = onnx.load(model_path)
    graph = model.graph

    replacements = []  # List of (old_node_index, new_nodes)

    for node_idx, node in enumerate(graph.node):
        if node.op_type == "Einsum":
            # Get equation
            equation = None
            for attr in node.attribute:
                if attr.name == "equation":
                    equation = attr.s.decode('utf-8')
                    break

            if equation != "bchw,bkc->bkhw":
                print(f"⚠️  Unexpected Einsum equation: {equation}")
                continue

            print(f"✅ Replacing {node.name} with MatMul + Transpose")

            input1 = node.input[0]  # (B, C, H, W)
            input2 = node.input[1]  # (B, K, C)
            output = node.output[0]  # (B, K, H, W)

            base_name = node.name

            # Step 1: Reshape input1 from (B, C, H, W) to (B, C, H*W)
            shape1_name = f"{base_name}_reshape1_shape"
            reshape1_out = f"{base_name}_reshape1_out"

            # Create constant for reshape: [B, C, -1]
            shape1_tensor = helper.make_tensor(
                name=shape1_name,
                data_type=onnx.TensorProto.INT64,
                dims=[3],
                vals=[0, 0, -1]  # 0 means copy from input
            )
            graph.initializer.append(shape1_tensor)

            reshape1_node = helper.make_node(
                'Reshape',
                inputs=[input1, shape1_name],
                outputs=[reshape1_out],
                name=f"{base_name}_Reshape1"
            )

            # Step 2: Transpose input2 from (B, K, C) to (B, C, K)
            transpose2_out = f"{base_name}_transpose2_out"
            transpose2_node = helper.make_node(
                'Transpose',
                inputs=[input2],
                outputs=[transpose2_out],
                perm=[0, 2, 1],  # (B, K, C) -> (B, C, K)
                name=f"{base_name}_Transpose2"
            )

            # Step 3: MatMul: (B, C, H*W) @ (B, C, K) -> (B, K, H*W)
            # Wait, this is wrong. Let me reconsider...
            # bchw,bkc->bkhw means:
            # For each batch b:
            #   result[b,k,h,w] = sum_c( input1[b,c,h,w] * input2[b,k,c] )
            #
            # This is essentially: input2 @ input1_reshaped
            # input1: (B, C, H, W) -> reshape to (B, C, H*W)
            # input2: (B, K, C) -> transpose to (B, C, K)
            # MatMul: (B, C, K)^T @ (B, C, H*W) = (B, K, C) @ (B, C, H*W) = (B, K, H*W)
            # Reshape: (B, K, H*W) -> (B, K, H, W)

            # Actually simpler: just do MatMul(input2, input1_reshaped)
            matmul_out = f"{base_name}_matmul_out"
            matmul_node = helper.make_node(
                'MatMul',
                inputs=[input2, reshape1_out],  # (B, K, C) @ (B, C, H*W) = (B, K, H*W)
                outputs=[matmul_out],
                name=f"{base_name}_MatMul"
            )

            # Step 4: Reshape from (B, K, H*W) back to (B, K, H, W)
            # We need to extract H and W from the original input1 shape
            # This is tricky... let's use a dynamic reshape

            # Get shape of input1
            shape_node_out = f"{base_name}_input1_shape"
            shape_node = helper.make_node(
                'Shape',
                inputs=[input1],
                outputs=[shape_node_out],
                name=f"{base_name}_Shape"
            )

            # Extract H and W using Slice
            hw_slice_out = f"{base_name}_hw_slice"
            slice_node = helper.make_node(
                'Slice',
                inputs=[
                    shape_node_out,
                    f"{base_name}_slice_start",
                    f"{base_name}_slice_end",
                    f"{base_name}_slice_axes"
                ],
                outputs=[hw_slice_out],
                name=f"{base_name}_Slice_HW"
            )

            # Create constants for Slice
            slice_start = helper.make_tensor(f"{base_name}_slice_start", onnx.TensorProto.INT64, [1], [2])
            slice_end = helper.make_tensor(f"{base_name}_slice_end", onnx.TensorProto.INT64, [1], [4])
            slice_axes = helper.make_tensor(f"{base_name}_slice_axes", onnx.TensorProto.INT64, [1], [0])
            graph.initializer.extend([slice_start, slice_end, slice_axes])

            # Get K dimension from input2
            shape2_out = f"{base_name}_input2_shape"
            shape2_node = helper.make_node(
                'Shape',
                inputs=[input2],
                outputs=[shape2_out],
                name=f"{base_name}_Shape2"
            )

            k_slice_out = f"{base_name}_k_slice"
            k_slice_node = helper.make_node(
                'Slice',
                inputs=[
                    shape2_out,
                    f"{base_name}_k_slice_start",
                    f"{base_name}_k_slice_end",
                    f"{base_name}_k_slice_axes"
                ],
                outputs=[k_slice_out],
                name=f"{base_name}_Slice_K"
            )

            k_slice_start = helper.make_tensor(f"{base_name}_k_slice_start", onnx.TensorProto.INT64, [1], [1])
            k_slice_end = helper.make_tensor(f"{base_name}_k_slice_end", onnx.TensorProto.INT64, [1], [2])
            k_slice_axes = helper.make_tensor(f"{base_name}_k_slice_axes", onnx.TensorProto.INT64, [1], [0])
            graph.initializer.extend([k_slice_start, k_slice_end, k_slice_axes])

            # Concat [B, K, H, W]
            reshape_shape_out = f"{base_name}_reshape_final_shape"
            concat_node = helper.make_node(
                'Concat',
                inputs=[
                    f"{base_name}_batch_const",
                    k_slice_out,
                    hw_slice_out
                ],
                outputs=[reshape_shape_out],
                axis=0,
                name=f"{base_name}_Concat_Shape"
            )

            # Batch constant (always 1 for our use case, but let's get it dynamically)
            shape_b_out = f"{base_name}_input1_shape_b"
            shape_b_node = helper.make_node(
                'Shape',
                inputs=[input1],
                outputs=[shape_b_out],
                name=f"{base_name}_Shape_B"
            )

            b_slice_out = f"{base_name}_b_slice"
            b_slice_node = helper.make_node(
                'Slice',
                inputs=[
                    shape_b_out,
                    f"{base_name}_b_slice_start",
                    f"{base_name}_b_slice_end",
                    f"{base_name}_b_slice_axes"
                ],
                outputs=[b_slice_out],
                name=f"{base_name}_Slice_B"
            )

            b_slice_start = helper.make_tensor(f"{base_name}_b_slice_start", onnx.TensorProto.INT64, [1], [0])
            b_slice_end = helper.make_tensor(f"{base_name}_b_slice_end", onnx.TensorProto.INT64, [1], [1])
            b_slice_axes = helper.make_tensor(f"{base_name}_b_slice_axes", onnx.TensorProto.INT64, [1], [0])
            graph.initializer.extend([b_slice_start, b_slice_end, b_slice_axes])

            # Update concat to use dynamic batch
            concat_node = helper.make_node(
                'Concat',
                inputs=[
                    b_slice_out,
                    k_slice_out,
                    hw_slice_out
                ],
                outputs=[reshape_shape_out],
                axis=0,
                name=f"{base_name}_Concat_Shape"
            )

            # Final reshape - use original Einsum output name
            reshape_final_node = helper.make_node(
                'Reshape',
                inputs=[matmul_out, reshape_shape_out],
                outputs=[output],  # This already uses the original Einsum output name
                name=f"{base_name}_Reshape_Final"
            )

            print(f"   Replacing output: {output}")

            # Store replacement info
            new_nodes = [
                reshape1_node, matmul_node, shape_node, slice_node,
                shape2_node, k_slice_node, shape_b_node, b_slice_node,
                concat_node, reshape_final_node
            ]
            replacements.append((node_idx, new_nodes))

    # Apply replacements in reverse order to maintain indices
    for node_idx, new_nodes in reversed(replacements):
        # Remove the Einsum node and insert new nodes at same position
        del graph.node[node_idx]
        for i, new_node in enumerate(new_nodes):
            graph.node.insert(node_idx + i, new_node)

    # Save modified model
    onnx.save(model, output_path)
    print(f"\n✅ Saved modified model to {output_path}")
    print(f"   Removed {len(replacements)} Einsum nodes")
    total_new_nodes = sum(len(nodes) for _, nodes in replacements)
    print(f"   Added {total_new_nodes} replacement nodes")

if __name__ == "__main__":
    input_model = resolve_path("YOLOE_V8L_SEG_ONNX", EXAMPLES_DIR / "yoloe-v8l-seg.onnx")
    output_model = resolve_path("YOLOE_V8L_SEG_OUT", EXAMPLES_DIR / "yoloe-v8l-seg-no-einsum.onnx")

    replace_einsum_with_matmul(Path(input_model), Path(output_model))
