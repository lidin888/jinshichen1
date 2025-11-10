#!/usr/bin/env python3
"""
Step 4: Convert ONNX to RKNN format
Main conversion script with quantization support
"""
import sys
from pathlib import Path
from rknn.api import RKNN

def convert_to_rknn(onnx_path, rknn_path, dataset_path=None, quantize=True):
    """Convert ONNX model to RKNN format"""
    print(f"\n{'='*80}")
    print(f"Converting to RKNN: {onnx_path.name}")
    print(f"{'='*80}\n")

    rknn = RKNN(verbose=True)

    try:
        print('[1/4] Configuring RKNN...')
        config = {
            'target_platform': 'rk3588',
            'optimization_level': 3,
        }
        if quantize and dataset_path:
            config['quantized_algorithm'] = 'kl_divergence'

        rknn.config(**config)
        print(f"  Platform: {config['target_platform']}")
        print(f"  Optimization: Level {config['optimization_level']}")
        if quantize:
            print(f"  Quantization: {'Enabled (INT8)' if dataset_path else 'Disabled (no dataset)'}")

        print('\n[2/4] Loading ONNX...')
        ret = rknn.load_onnx(str(onnx_path))
        if ret != 0:
            print(f'✗ Load failed with code: {ret}')
            return False
        print('  ✓ Model loaded')

        print('\n[3/4] Building RKNN model (10-20 min)...')
        if quantize and dataset_path and dataset_path.exists():
            print(f'  Using dataset: {dataset_path}')
            ret = rknn.build(do_quantization=True, dataset=str(dataset_path))
        else:
            print('  Building without quantization')
            ret = rknn.build(do_quantization=False)

        if ret != 0:
            print(f'✗ Build failed with code: {ret}')
            return False
        print('  ✓ Model built')

        print('\n[4/4] Exporting RKNN...')
        ret = rknn.export_rknn(str(rknn_path))
        if ret != 0:
            print(f'✗ Export failed with code: {ret}')
            return False

        size = rknn_path.stat().st_size / (1024 * 1024)
        print(f'  ✓ Exported: {rknn_path.name} ({size:.1f} MB)')

        print(f'\n{"="*80}')
        print(f'✓✓✓ SUCCESS! {rknn_path.name}')
        print(f'{"="*80}\n')

        return True

    except Exception as e:
        print(f'\n✗ Error during conversion: {e}')
        import traceback
        traceback.print_exc()
        return False

    finally:
        rknn.release()

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python 4_convert_to_rknn.py <input.onnx> [output.rknn] [dataset.txt] [--no-quantize]")
        print("\nExamples:")
        print("  python 4_convert_to_rknn.py model.onnx")
        print("  python 4_convert_to_rknn.py model.onnx model.rknn dataset.txt")
        print("  python 4_convert_to_rknn.py model.onnx model.rknn --no-quantize")
        sys.exit(1)

    onnx_path = Path(sys.argv[1])

    # Parse arguments
    rknn_path = None
    dataset_path = None
    quantize = True

    for arg in sys.argv[2:]:
        if arg == '--no-quantize':
            quantize = False
        elif arg.endswith('.rknn'):
            rknn_path = Path(arg)
        elif arg.endswith('.txt'):
            dataset_path = Path(arg)

    # Set defaults
    if rknn_path is None:
        rknn_path = onnx_path.parent / f"{onnx_path.stem}.rknn"

    if not onnx_path.exists():
        print(f"Error: Input file not found: {onnx_path}")
        sys.exit(1)

    if dataset_path and not dataset_path.exists():
        print(f"Warning: Dataset file not found: {dataset_path}")
        dataset_path = None

    success = convert_to_rknn(onnx_path, rknn_path, dataset_path, quantize)
    sys.exit(0 if success else 1)
