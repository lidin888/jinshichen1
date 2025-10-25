#!/usr/bin/env python3
"""
Convert openpilot supercombo (vision + policy) to RKNN format for RK3588 NPU.

Usage:
    python convert_supercombo.py vision     # Convert vision only
    python convert_supercombo.py policy     # Convert policy only
    python convert_supercombo.py all        # Convert both
"""

import sys
from pathlib import Path
from rknn.api import RKNN


def convert_vision_model(onnx_path: str, output_path: str, platform: str = 'rk3588'):
    """
    Convert driving_vision.onnx to RKNN.

    Input: img [1, 12, 128, 256] - 12 temporal frames
    Output: outputs [1, 1536] - vision features
    """
    print(f"\n{'='*60}")
    print("Converting Vision Model to RKNN")
    print(f"{'='*60}")
    print(f"Platform: {platform}")
    print(f"Input:  {onnx_path}")
    print(f"Output: {output_path}")

    rknn = RKNN(verbose=True)

    # Config
    print("\n--> Configuring model")
    rknn.config(
        mean_values=[[0, 0, 0]],
        std_values=[[1, 1, 1]],
        target_platform=platform,
        optimization_level=3
    )

    # Load ONNX
    print("\n--> Loading ONNX model")
    ret = rknn.load_onnx(model=onnx_path)
    if ret != 0:
        print(f"❌ Load model failed! ret={ret}")
        return False

    # Build (fp16 mode for better accuracy)
    print("\n--> Building RKNN model (fp16 mode)")
    ret = rknn.build(do_quantization=False)
    if ret != 0:
        print(f"❌ Build model failed! ret={ret}")
        return False

    # Export
    print("\n--> Exporting RKNN model")
    ret = rknn.export_rknn(output_path)
    if ret != 0:
        print(f"❌ Export failed! ret={ret}")
        return False

    rknn.release()

    # Show file size
    size_mb = Path(output_path).stat().st_size / (1024**2)
    print(f"\n✅ Vision model converted successfully!")
    print(f"   Output: {output_path}")
    print(f"   Size: {size_mb:.1f} MB")

    return True


def convert_policy_model(onnx_path: str, output_path: str, platform: str = 'rk3588'):
    """
    Convert driving_policy.onnx to RKNN.

    Inputs:
      - desire [1, 25, 8]
      - traffic_convention [1, 2]
      - lateral_control_params [1, 2]
      - prev_desired_curv [1, 25, 1]
      - features_buffer [1, 25, 512]
    Output: outputs [1, 4968] - driving policy
    """
    print(f"\n{'='*60}")
    print("Converting Policy Model to RKNN")
    print(f"{'='*60}")
    print(f"Platform: {platform}")
    print(f"Input:  {onnx_path}")
    print(f"Output: {output_path}")

    rknn = RKNN(verbose=True)

    # Config
    print("\n--> Configuring model")
    rknn.config(
        mean_values=[[0]],
        std_values=[[1]],
        target_platform=platform,
        optimization_level=3
    )

    # Load ONNX
    print("\n--> Loading ONNX model")
    ret = rknn.load_onnx(model=onnx_path)
    if ret != 0:
        print(f"❌ Load model failed! ret={ret}")
        return False

    # Build (fp16 mode for safety-critical outputs)
    print("\n--> Building RKNN model (fp16 mode)")
    ret = rknn.build(do_quantization=False)
    if ret != 0:
        print(f"❌ Build model failed! ret={ret}")
        return False

    # Export
    print("\n--> Exporting RKNN model")
    ret = rknn.export_rknn(output_path)
    if ret != 0:
        print(f"❌ Export failed! ret={ret}")
        return False

    rknn.release()

    # Show file size
    size_mb = Path(output_path).stat().st_size / (1024**2)
    print(f"\n✅ Policy model converted successfully!")
    print(f"   Output: {output_path}")
    print(f"   Size: {size_mb:.1f} MB")

    return True


if __name__ == '__main__':
    if len(sys.argv) < 2:
        print("Usage:")
        print("  python convert_supercombo.py vision   # Convert vision model")
        print("  python convert_supercombo.py policy   # Convert policy model")
        print("  python convert_supercombo.py all      # Convert both models")
        sys.exit(1)

    mode = sys.argv[1]
    platform = sys.argv[2] if len(sys.argv) > 2 else 'rk3588'

    models_dir = Path('/home/vcar/nagaspilot/selfdrive/modeld/models')

    vision_onnx = models_dir / 'driving_vision.onnx'
    vision_rknn = models_dir / 'driving_vision_rk3588.rknn'

    policy_onnx = models_dir / 'driving_policy.onnx'
    policy_rknn = models_dir / 'driving_policy_rk3588.rknn'

    success = True

    if mode in ['vision', 'all']:
        print(f"\n🔄 Converting vision model...")
        if not convert_vision_model(str(vision_onnx), str(vision_rknn), platform):
            success = False

    if mode in ['policy', 'all']:
        print(f"\n🔄 Converting policy model...")
        if not convert_policy_model(str(policy_onnx), str(policy_rknn), platform):
            success = False

    if success:
        print(f"\n{'='*60}")
        print("✅ All conversions completed successfully!")
        print(f"{'='*60}\n")
    else:
        print(f"\n❌ Some conversions failed")
        sys.exit(1)
