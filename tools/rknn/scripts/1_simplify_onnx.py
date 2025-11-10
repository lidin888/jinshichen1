#!/usr/bin/env python3
"""
Step 1: Simplify ONNX models to remove redundant operations
This reduces model size and improves conversion success rate
"""
import sys
from pathlib import Path
from onnxsim import simplify
import onnx

def simplify_model(input_path, output_path):
    """Simplify ONNX model"""
    print(f"\n{'='*80}")
    print(f"Simplifying: {input_path.name}")
    print(f"{'='*80}\n")

    print(f"Loading model: {input_path}")
    model = onnx.load(str(input_path))

    print(f"Original model size: {input_path.stat().st_size / 1024 / 1024:.1f} MB")
    print(f"Original ops: {len(model.graph.node)}")

    print("\nSimplifying...")
    model_simplified, check = simplify(model)

    if not check:
        print("WARNING: Simplification may have changed model behavior!")

    print(f"Simplified ops: {len(model_simplified.graph.node)}")
    print(f"Removed {len(model.graph.node) - len(model_simplified.graph.node)} operations")

    print(f"\nSaving to: {output_path}")
    onnx.save(model_simplified, str(output_path))

    final_size = output_path.stat().st_size / 1024 / 1024
    print(f"Final model size: {final_size:.1f} MB")
    print(f"✓ Simplification complete!\n")

    return output_path

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python 1_simplify_onnx.py <input.onnx> [output.onnx]")
        sys.exit(1)

    input_path = Path(sys.argv[1])

    if len(sys.argv) >= 3:
        output_path = Path(sys.argv[2])
    else:
        output_path = input_path.parent / f"{input_path.stem}_simplified.onnx"

    if not input_path.exists():
        print(f"Error: Input file not found: {input_path}")
        sys.exit(1)

    simplify_model(input_path, output_path)
