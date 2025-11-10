#!/usr/bin/env python3
"""
Step 2: Downgrade ONNX opset version from 17 to 14
RKNN toolkit 2.3.2 supports opset 14
"""
import sys
from pathlib import Path
import onnx

def downgrade_opset(input_path, output_path, target_opset=14):
    """Downgrade ONNX opset version"""
    print(f"\n{'='*80}")
    print(f"Downgrading opset: {input_path.name}")
    print(f"{'='*80}\n")

    print(f"Loading model: {input_path}")
    model = onnx.load(str(input_path))

    original_opset = model.opset_import[0].version
    print(f"Original opset: {original_opset}")
    print(f"Target opset: {target_opset}")

    if original_opset <= target_opset:
        print(f"Model already at opset {original_opset}, no downgrade needed")
        return input_path

    print(f"\nDowngrading from opset {original_opset} to {target_opset}...")
    model.opset_import[0].version = target_opset

    print(f"Saving to: {output_path}")
    onnx.save(model, str(output_path))

    print(f"✓ Opset downgrade complete!\n")

    return output_path

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python 2_downgrade_opset.py <input.onnx> [output.onnx] [target_opset]")
        sys.exit(1)

    input_path = Path(sys.argv[1])

    if len(sys.argv) >= 3:
        output_path = Path(sys.argv[2])
    else:
        output_path = input_path.parent / f"{input_path.stem}_opset14.onnx"

    target_opset = int(sys.argv[3]) if len(sys.argv) >= 4 else 14

    if not input_path.exists():
        print(f"Error: Input file not found: {input_path}")
        sys.exit(1)

    downgrade_opset(input_path, output_path, target_opset)
