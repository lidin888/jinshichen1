#!/usr/bin/env python3
"""
Convert openpilot vision and policy models to RKNN format for RK3588 NPU.

Vision model: Processes temporal camera frames
Policy model: Outputs driving commands from vision features

Note: Vision/policy models are complex and may not benefit from RKNN conversion.
Current ONNX runtime may provide better performance for these models.
"""

import sys
from pathlib import Path
from rknn.api import RKNN

def convert_vision_model(onnx_path: str, output_path: str, platform: str = 'rk3588', do_quant: bool = False):
    """
    Convert driving_vision.onnx to RKNN.

    Input: img [1, 12, 128, 256] - 12 temporal frames @ 128x256
    Output: outputs [1, 1536] - vision features

    Note: Quantization disabled by default as vision features need high precision.
    """
    print(f"\n{'='*60}")
    print("Converting Vision Model to RKNN")
    print(f"{'='*60}")
    print(f"Quantization: {'Enabled (i8)' if do_quant else 'Disabled (fp16)'}")

    rknn = RKNN(verbose=False)

    # Config
    print("--> Config model")
    rknn.config(
        mean_values=[[0, 0, 0]],
        std_values=[[1, 1, 1]],  # Normalized in preprocessing
        target_platform=platform
    )
    print("done")

    # Load ONNX
    print("--> Loading model")
    ret = rknn.load_onnx(model=onnx_path)
    if ret != 0:
        print(f"Load model failed! ret={ret}")
        return False
    print("done")

    # Build with optional quantization
    print("--> Building model")
    if do_quant:
        print("⚠️  Warning: Quantization may reduce driving model accuracy!")
    ret = rknn.build(do_quantization=do_quant)
    if ret != 0:
        print(f"Build model failed! ret={ret}")
        return False
    print("done")

    # Export
    print("--> Export rknn model")
    ret = rknn.export_rknn(output_path)
    if ret != 0:
        print(f"Export rknn model failed! ret={ret}")
        return False
    print("done")

    rknn.release()
    return True


def convert_policy_model(onnx_path: str, output_path: str, platform: str = 'rk3588', do_quant: bool = False):
    """
    Convert driving_policy.onnx to RKNN.

    Inputs:
      - desire [1, 25, 8]
      - traffic_convention [1, 2]
      - lateral_control_params [1, 2]
      - prev_desired_curv [1, 25, 1]
      - features_buffer [1, 25, 512]
    Output: outputs [1, 4968] - driving policy outputs

    Note: Quantization disabled by default for safety-critical policy outputs.
    """
    print(f"\n{'='*60}")
    print("Converting Policy Model to RKNN")
    print(f"{'='*60}")
    print(f"Quantization: {'Enabled (i8)' if do_quant else 'Disabled (fp16)'}")

    rknn = RKNN(verbose=False)

    # Config
    print("--> Config model")
    rknn.config(
        mean_values=[[0]],
        std_values=[[1]],
        target_platform=platform
    )
    print("done")

    # Load ONNX
    print("--> Loading model")
    ret = rknn.load_onnx(model=onnx_path)
    if ret != 0:
        print(f"Load model failed! ret={ret}")
        return False
    print("done")

    # Build with optional quantization
    print("--> Building model")
    if do_quant:
        print("⚠️  Warning: Quantization may reduce driving model accuracy!")
    ret = rknn.build(do_quantization=do_quant)
    if ret != 0:
        print(f"Build model failed! ret={ret}")
        return False
    print("done")

    # Export
    print("--> Export rknn model")
    ret = rknn.export_rknn(output_path)
    if ret != 0:
        print(f"Export rknn model failed! ret={ret}")
        return False
    print("done")

    rknn.release()
    return True


if __name__ == '__main__':
    if len(sys.argv) < 2:
        print("Usage:")
        print("  python convert_vision_policy.py vision   # Convert vision model")
        print("  python convert_vision_policy.py policy   # Convert policy model")
        print("  python convert_vision_policy.py both     # Convert both models")
        sys.exit(1)

    mode = sys.argv[1]
    platform = sys.argv[2] if len(sys.argv) > 2 else 'rk3588'

    models_dir = Path('/home/vcar/nagaspilot/selfdrive/modeld/models')

    vision_onnx = models_dir / 'driving_vision.onnx'
    vision_rknn = models_dir / 'driving_vision_rk3588.rknn'

    policy_onnx = models_dir / 'driving_policy.onnx'
    policy_rknn = models_dir / 'driving_policy_rk3588.rknn'

    if mode in ['vision', 'both']:
        print(f"\n🔄 Converting vision model...")
        success = convert_vision_model(str(vision_onnx), str(vision_rknn), platform)
        if success:
            print(f"✅ Vision model converted: {vision_rknn}")
            print(f"   Size: {vision_rknn.stat().st_size / (1024**2):.1f} MB")
        else:
            print(f"❌ Vision model conversion failed")
            sys.exit(1)

    if mode in ['policy', 'both']:
        print(f"\n🔄 Converting policy model...")
        success = convert_policy_model(str(policy_onnx), str(policy_rknn), platform)
        if success:
            print(f"✅ Policy model converted: {policy_rknn}")
            print(f"   Size: {policy_rknn.stat().st_size / (1024**2):.1f} MB")
        else:
            print(f"❌ Policy model conversion failed")
            sys.exit(1)

    print(f"\n{'='*60}")
    print("✅ All conversions completed successfully!")
    print(f"{'='*60}\n")
