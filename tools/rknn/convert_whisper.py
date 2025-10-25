#!/usr/bin/env python3
"""
Convert Whisper encoder/decoder to RKNN format for RK3588 NPU.

Uses RKNN Model Zoo example as base.
"""

import sys
from pathlib import Path


def convert_whisper():
    """Convert using RKNN Model Zoo script."""

    # Use RKNN Model Zoo conversion script
    model_zoo_path = Path.home() / 'lubancat/rknn_model_zoo/examples/whisper/python'

    encoder_onnx = model_zoo_path.parent / 'model/whisper_encoder_base_20s.onnx'
    decoder_onnx = model_zoo_path.parent / 'model/whisper_decoder_base_20s.onnx'

    print(f"\n{'='*60}")
    print("Converting Whisper to RKNN")
    print(f"{'='*60}")

    import subprocess
    import shutil

    dest_dir = Path('/home/vcar/nagaspilot/selfdrive/modeld/models')
    dest_dir.mkdir(parents=True, exist_ok=True)

    success = True

    # Convert encoder
    if encoder_onnx.exists():
        print(f"\nConverting Whisper Encoder...")
        print(f"Input: {encoder_onnx}")

        cmd = [
            'python3',
            str(model_zoo_path / 'convert.py'),
            str(encoder_onnx),
            'rk3588',
            'i8'
        ]

        result = subprocess.run(cmd, cwd=str(model_zoo_path))

        if result.returncode == 0:
            output_rknn = model_zoo_path.parent / 'model/whisper_encoder_base_20s.rknn'
            dest_path = dest_dir / 'whisper_encoder_rk3588.rknn'

            if output_rknn.exists():
                shutil.copy2(output_rknn, dest_path)
                size_mb = dest_path.stat().st_size / (1024**2)
                print(f"✅ Encoder converted: {dest_path} ({size_mb:.1f} MB)")
            else:
                print(f"❌ Encoder output not found")
                success = False
        else:
            print("❌ Encoder conversion failed")
            success = False
    else:
        print(f"⚠️  Encoder ONNX not found: {encoder_onnx}")

    # Convert decoder
    if decoder_onnx.exists():
        print(f"\nConverting Whisper Decoder...")
        print(f"Input: {decoder_onnx}")

        cmd = [
            'python3',
            str(model_zoo_path / 'convert.py'),
            str(decoder_onnx),
            'rk3588',
            'i8'
        ]

        result = subprocess.run(cmd, cwd=str(model_zoo_path))

        if result.returncode == 0:
            output_rknn = model_zoo_path.parent / 'model/whisper_decoder_base_20s.rknn'
            dest_path = dest_dir / 'whisper_decoder_rk3588.rknn'

            if output_rknn.exists():
                shutil.copy2(output_rknn, dest_path)
                size_mb = dest_path.stat().st_size / (1024**2)
                print(f"✅ Decoder converted: {dest_path} ({size_mb:.1f} MB)")
            else:
                print(f"❌ Decoder output not found")
                success = False
        else:
            print("❌ Decoder conversion failed")
            success = False
    else:
        print(f"⚠️  Decoder ONNX not found: {decoder_onnx}")

    return success


if __name__ == '__main__':
    success = convert_whisper()
    sys.exit(0 if success else 1)
