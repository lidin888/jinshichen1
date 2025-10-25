#!/usr/bin/env python3
"""
Convert PP-LiteSeg to RKNN format for RK3588 NPU.

Uses RKNN Model Zoo example as base.
"""

import sys
from pathlib import Path


def convert_ppliteseg():
    """Convert using RKNN Model Zoo script."""

    # Use RKNN Model Zoo conversion script
    model_zoo_path = Path.home() / 'lubancat/rknn_model_zoo/examples/ppseg/python'
    onnx_path = model_zoo_path.parent / 'model/pp_liteseg_cityscapes.onnx'

    if not onnx_path.exists():
        print(f"❌ ONNX not found: {onnx_path}")
        print(f"   Download with: cd {model_zoo_path.parent / 'model'} && ./download_model.sh")
        return False

    print(f"\n{'='*60}")
    print("Converting PP-LiteSeg to RKNN")
    print(f"{'='*60}")
    print(f"Using RKNN Model Zoo script")
    print(f"Input: {onnx_path}")

    import subprocess

    # Run RKNN Model Zoo conversion
    cmd = [
        'python3',
        str(model_zoo_path / 'convert.py'),
        str(onnx_path),
        'rk3588',
        'i8'  # Use int8 quantization
    ]

    print(f"\nRunning: {' '.join(cmd)}")
    result = subprocess.run(cmd, cwd=str(model_zoo_path))

    if result.returncode != 0:
        print("❌ Conversion failed")
        return False

    # Copy to our models directory
    output_rknn = model_zoo_path.parent / 'model/pp_liteseg_cityscapes.rknn'
    dest_path = Path('/home/vcar/nagaspilot/selfdrive/stereod/models/pp_liteseg_rk3588.rknn')

    if output_rknn.exists():
        import shutil
        shutil.copy2(output_rknn, dest_path)
        size_mb = dest_path.stat().st_size / (1024**2)
        print(f"\n✅ PP-LiteSeg converted successfully!")
        print(f"   Output: {dest_path}")
        print(f"   Size: {size_mb:.1f} MB")
        return True
    else:
        print(f"❌ Output file not found: {output_rknn}")
        return False


if __name__ == '__main__':
    success = convert_ppliteseg()
    sys.exit(0 if success else 1)
