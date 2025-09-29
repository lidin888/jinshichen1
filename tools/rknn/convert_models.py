#!/usr/bin/env python3
"""
RKNN Model Conversion Script for NagasPilot
Converts ONNX models to RKNN format for RK3588 NPU inference.

Requirements:
- Run on x86_64 PC with rknn-toolkit2 installed
- pip install rknn-toolkit2

Usage:
    python3 tools/rknn/convert_models.py [--quantize]
"""

import argparse
import sys
from pathlib import Path

try:
    from rknn.api import RKNN
except ImportError:
    print("❌ rknn-toolkit2 not found")
    print("Install: pip install rknn-toolkit2")
    print("Note: Requires x86_64 Linux PC, not ARM device")
    sys.exit(1)


def convert_model(onnx_path: Path, rknn_path: Path, quantize: bool = False, dataset_path: Path | None = None) -> bool:
    """Convert ONNX model to RKNN format."""
    if not onnx_path.exists():
        print(f"❌ ONNX model not found: {onnx_path}")
        return False

    print(f"\n{'='*60}")
    print(f"Converting: {onnx_path.name}")
    print(f"Target: {rknn_path.name}")
    print(f"Quantization: {'enabled' if quantize else 'disabled'}")
    print(f"{'='*60}")

    rknn = RKNN(verbose=True)

    try:
        # Configure for RK3588
        print("\n[1/5] Configuring for RK3588...")
        rknn.config(target_platform='rk3588')
        print("✅ Configuration complete")

        # Load ONNX
        print("\n[2/5] Loading ONNX model...")
        ret = rknn.load_onnx(model=str(onnx_path))
        if ret != 0:
            print(f"❌ Failed to load ONNX model (error {ret})")
            return False
        print("✅ ONNX loaded")

        # Build
        print("\n[3/5] Building RKNN model...")
        if quantize:
            if dataset_path and dataset_path.exists():
                print(f"   Using calibration dataset: {dataset_path}")
                ret = rknn.build(do_quantization=True, dataset=str(dataset_path))
            else:
                print("   ⚠️ No dataset provided, using default quantization")
                ret = rknn.build(do_quantization=True)
        else:
            ret = rknn.build(do_quantization=False)

        if ret != 0:
            print(f"❌ Build failed (error {ret})")
            return False
        print("✅ Build complete")

        # Export
        print(f"\n[4/5] Exporting to {rknn_path}...")
        ret = rknn.export_rknn(str(rknn_path))
        if ret != 0:
            print(f"❌ Export failed (error {ret})")
            return False
        print(f"✅ Exported to {rknn_path}")

        # Verify
        print("\n[5/5] Verifying output...")
        if rknn_path.exists():
            size_mb = rknn_path.stat().st_size / (1024 * 1024)
            print(f"✅ Model created: {size_mb:.2f} MB")
            return True
        else:
            print("❌ Output file not found")
            return False

    except Exception as e:
        print(f"❌ Conversion failed: {e}")
        return False
    finally:
        rknn.release()


def main():
    parser = argparse.ArgumentParser(description="Convert NagasPilot ONNX models to RKNN format")
    parser.add_argument("--quantize", action="store_true", help="Enable quantization for better NPU performance")
    parser.add_argument("--dataset", type=Path, help="Calibration dataset for quantization (text file with paths)")
    parser.add_argument("--models-dir", type=Path, default=Path("selfdrive/modeld/models"),
                       help="Models directory (default: selfdrive/modeld/models)")
    args = parser.parse_args()

    models_dir = args.models_dir
    if not models_dir.exists():
        print(f"❌ Models directory not found: {models_dir}")
        print("Run from nagaspilot root directory")
        sys.exit(1)

    # Models to convert
    models = [
        "driving_vision",
        "driving_policy",
        "dmonitoring_model",
    ]

    results = {}
    for model_name in models:
        onnx_path = models_dir / f"{model_name}.onnx"
        rknn_path = models_dir / f"{model_name}.rknn"

        success = convert_model(onnx_path, rknn_path, args.quantize, args.dataset)
        results[model_name] = success

    # Summary
    print(f"\n{'='*60}")
    print("CONVERSION SUMMARY")
    print(f"{'='*60}")
    for model_name, success in results.items():
        status = "✅ SUCCESS" if success else "❌ FAILED"
        print(f"{status:12} {model_name}")

    total = len(results)
    passed = sum(results.values())
    print(f"\nTotal: {passed}/{total} models converted")

    if passed == total:
        print("\n✅ All models converted successfully!")
        print("\nNext steps:")
        print("1. Copy .rknn files to RK3588 device")
        print("2. Ensure rknn-toolkit-lite2 is installed on device")
        print("3. Run: python3 selfdrive/modeld/modeld.py")
        return 0
    else:
        print("\n❌ Some conversions failed. Check errors above.")
        return 1


if __name__ == "__main__":
    sys.exit(main())