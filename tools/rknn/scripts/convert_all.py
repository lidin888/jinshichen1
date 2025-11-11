#!/usr/bin/env python3
"""
All-in-one conversion script
Runs the complete pipeline: Simplify -> Downgrade -> Fix Inputs -> Convert
"""
import sys
from pathlib import Path
import argparse

# Import conversion functions
sys.path.insert(0, str(Path(__file__).parent))
from importlib import import_module

def run_pipeline(input_onnx, output_rknn, dataset_txt=None, model_type='vision'):
    """
    Run complete conversion pipeline

    Args:
        input_onnx: Path to input ONNX model
        output_rknn: Path for output RKNN model
        dataset_txt: Path to calibration dataset (optional)
        model_type: 'vision' or 'policy'
    """
    print("\n" + "="*80)
    print("RKNN CONVERSION PIPELINE")
    print("="*80)
    print(f"Input: {input_onnx}")
    print(f"Output: {output_rknn}")
    print(f"Type: {model_type}")
    print(f"Dataset: {dataset_txt if dataset_txt else 'None (no quantization)'}")
    print("="*80 + "\n")

    input_path = Path(input_onnx)
    output_path = Path(output_rknn)
    work_dir = input_path.parent / 'rknn_conversion_temp'
    work_dir.mkdir(exist_ok=True)

    current_model = input_path

    # Step 1: Simplify
    print("\n### STEP 1/4: Simplifying ONNX ###")
    try:
        from onnxsim import simplify
        import onnx

        simplified_path = work_dir / f"{input_path.stem}_simplified.onnx"
        model = onnx.load(str(current_model))
        model_simplified, check = simplify(model)
        onnx.save(model_simplified, str(simplified_path))
        current_model = simplified_path
        print(f"✓ Simplified: {simplified_path}")
    except Exception as e:
        print(f"Warning: Simplification failed: {e}")
        print("Continuing with original model...")

    # Step 2: Downgrade opset
    print("\n### STEP 2/4: Downgrading Opset ###")
    try:
        import onnx

        opset14_path = work_dir / f"{input_path.stem}_opset14.onnx"
        model = onnx.load(str(current_model))
        original_opset = model.opset_import[0].version

        if original_opset > 14:
            model.opset_import[0].version = 14
            onnx.save(model, str(opset14_path))
            current_model = opset14_path
            print(f"✓ Downgraded: {original_opset} -> 14")
        else:
            print(f"✓ Already at opset {original_opset}")
    except Exception as e:
        print(f"Warning: Opset downgrade failed: {e}")

    # Step 3: Fix vision inputs (only for vision models)
    if model_type == 'vision':
        print("\n### STEP 3/4: Fixing Vision Inputs ###")
        try:
            import onnx
            from onnx import TensorProto

            fp32_path = work_dir / f"{input_path.stem}_fp32.onnx"
            model = onnx.load(str(current_model))
            graph = model.graph

            # Check if we need to modify inputs
            needs_fix = False
            for inp in graph.input:
                if inp.name in ['img', 'big_img'] and inp.type.tensor_type.elem_type == TensorProto.UINT8:
                    needs_fix = True
                    break

            if needs_fix:
                # Convert UINT8 to FLOAT32
                for inp in graph.input:
                    if inp.name in ['img', 'big_img']:
                        inp.type.tensor_type.elem_type = TensorProto.FLOAT

                # Remove Cast nodes
                nodes_to_remove = []
                cast_mapping = {}
                for node in graph.node:
                    if node.op_type == 'Cast' and node.input[0] in ['img', 'big_img']:
                        nodes_to_remove.append(node)
                        cast_mapping[node.output[0]] = node.input[0]

                # Redirect connections
                for node in graph.node:
                    for i in range(len(node.input)):
                        if node.input[i] in cast_mapping:
                            node.input[i] = cast_mapping[node.input[i]]

                for node in nodes_to_remove:
                    graph.node.remove(node)

                onnx.save(model, str(fp32_path))
                current_model = fp32_path
                print(f"✓ Fixed vision inputs: UINT8 -> FLOAT32")
            else:
                print("✓ No input fix needed")
        except Exception as e:
            print(f"Warning: Input fix failed: {e}")
    else:
        print("\n### STEP 3/4: Skipping Input Fix (policy model) ###")

    # Step 4: Convert to RKNN
    print("\n### STEP 4/4: Converting to RKNN ###")
    try:
        from rknn.api import RKNN

        rknn = RKNN(verbose=True)

        # Configure
        config_params = {
            'target_platform': 'rk3588',
            'optimization_level': 3,
            'compress_weight': True,  # ✅ Compress weights in output file
        }

        # Add quantization config if dataset is available
        if dataset_txt and Path(dataset_txt).exists():
            print("  Using INT8 quantization with weight compression")
            # For RK3588, use 'asymmetric_quantized-8' which means w8a8 (weights INT8, activations INT8)
            # Don't use quantize_weight=True as it conflicts with quantized_dtype
            config_params['quantized_dtype'] = 'asymmetric_quantized-8'  # INT8 weights + INT8 activations
            config_params['quantized_algorithm'] = 'normal'
            config_params['quantized_method'] = 'channel'  # Per-channel quantization
            config_params['float_dtype'] = 'float16'  # FP16 for non-quantized ops

        rknn.config(**config_params)

        # Load ONNX
        ret = rknn.load_onnx(str(current_model))
        if ret != 0:
            raise Exception(f"Load failed: {ret}")

        # Build with quantization
        if dataset_txt and Path(dataset_txt).exists():
            # Use simple do_quantization=True like lubancat examples
            # RKNN will auto-decide INT8 vs FP16 based on accuracy
            ret = rknn.build(do_quantization=True, dataset=str(dataset_txt))
        else:
            ret = rknn.build(do_quantization=False)

        if ret != 0:
            raise Exception(f"Build failed: {ret}")

        # Export
        ret = rknn.export_rknn(str(output_path))
        if ret != 0:
            raise Exception(f"Export failed: {ret}")

        rknn.release()

        size = output_path.stat().st_size / (1024 * 1024)
        print(f"\n✓ RKNN model created: {output_path} ({size:.1f} MB)")

    except Exception as e:
        print(f"\n✗ RKNN conversion failed: {e}")
        import traceback
        traceback.print_exc()
        return False

    print("\n" + "="*80)
    print("✓✓✓ CONVERSION COMPLETE!")
    print("="*80 + "\n")

    return True

if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description='Convert ONNX models to RKNN format (complete pipeline)',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Convert vision model with quantization
  python convert_all.py driving_vision.onnx vision.rknn --type vision --dataset vision_dataset.txt

  # Convert policy model
  python convert_all.py driving_policy.onnx policy.rknn --type policy --dataset policy_dataset.txt

  # Convert without quantization
  python convert_all.py model.onnx output.rknn --type vision
        """
    )

    parser.add_argument('input_onnx', help='Input ONNX model file')
    parser.add_argument('output_rknn', help='Output RKNN model file')
    parser.add_argument('--type', choices=['vision', 'policy'], default='vision',
                        help='Model type (default: vision)')
    parser.add_argument('--dataset', help='Dataset file for quantization (optional)')

    args = parser.parse_args()

    if not Path(args.input_onnx).exists():
        print(f"Error: Input file not found: {args.input_onnx}")
        sys.exit(1)

    success = run_pipeline(
        args.input_onnx,
        args.output_rknn,
        args.dataset,
        args.type
    )

    sys.exit(0 if success else 1)
