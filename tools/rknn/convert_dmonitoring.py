#!/usr/bin/env python3
"""
Convert driver monitoring model to RKNN format for RK3588 NPU.
"""

import sys
from pathlib import Path
from rknn.api import RKNN


def convert_dmonitoring():
    """Convert driver monitoring ONNX to RKNN."""

    onnx_path = Path('/home/vcar/nagaspilot/selfdrive/driverd/models/dmonitoring_model.onnx')
    output_path = Path('/home/vcar/nagaspilot/selfdrive/driverd/models/dmonitoring_rk3588.rknn')

    if not onnx_path.exists():
        print(f"❌ ONNX not found: {onnx_path}")
        return False

    print(f"\n{'='*60}")
    print("Converting Driver Monitoring to RKNN")
    print(f"{'='*60}")
    print(f"Input:  {onnx_path}")
    print(f"Output: {output_path}")

    rknn = RKNN(verbose=True)

    # Config
    print("\n--> Configuring model")
    rknn.config(
        mean_values=[[0, 0, 0]],
        std_values=[[1, 1, 1]],
        target_platform='rk3588',
        optimization_level=3
    )

    # Load ONNX
    print("\n--> Loading ONNX model")
    ret = rknn.load_onnx(model=str(onnx_path))
    if ret != 0:
        print(f"❌ Load failed! ret={ret}")
        return False

    # Build (int8 quantization for efficiency)
    print("\n--> Building RKNN model (int8)")
    ret = rknn.build(do_quantization=True)
    if ret != 0:
        print(f"❌ Build failed! ret={ret}")
        return False

    # Export
    print("\n--> Exporting RKNN model")
    ret = rknn.export_rknn(str(output_path))
    if ret != 0:
        print(f"❌ Export failed! ret={ret}")
        return False

    rknn.release()

    size_mb = output_path.stat().st_size / (1024**2)
    print(f"\n✅ Driver monitoring converted successfully!")
    print(f"   Output: {output_path}")
    print(f"   Size: {size_mb:.1f} MB")

    return True


if __name__ == '__main__':
    success = convert_dmonitoring()
    sys.exit(0 if success else 1)
