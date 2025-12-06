#!/usr/bin/env python3
"""Test script for AX-M1 PCIe accelerator integration.

Usage:
    # Basic health check
    python tools/test_ax_m1_integration.py --check

    # Test inference with dummy data (uses platform defaults if not provided)
    python tools/test_ax_m1_integration.py --test-inference

    # Benchmark performance
    python tools/test_ax_m1_integration.py --benchmark --iterations 100

    # Full integration test
    python tools/test_ax_m1_integration.py --full
"""

import argparse
import time
import numpy as np
from pathlib import Path

from common.platform.model_paths import (
    get_adjacent_yolo_path,
    get_adjacent_depth_path,
)

def test_health_check():
    """Test AX-M1 availability and health."""
    print("\n" + "="*60)
    print("AX-M1 Health Check")
    print("="*60)

    from openpilot.common.axcl_runtime import AXCLHealthMonitor

    # Check availability
    available = AXCLHealthMonitor.check_availability()
    print(f"Device Available: {available}")

    if not available:
        print("❌ AX-M1 not available")
        print("\nTroubleshooting:")
        print("1. Check PCIe connection:")
        print("   lspci | grep -i axera")
        print("2. Check driver loaded:")
        print("   lsmod | grep axcl")
        print("3. Check device file:")
        print("   ls -la /dev/axera*")
        print("4. Install driver:")
        print("   sudo dpkg -i axcl-driver-arm64_*.deb")
        return False

    # Get device info
    info = AXCLHealthMonitor.get_device_info()
    print(f"\nDevice Info:")
    for key, value in info.items():
        print(f"  {key}: {value}")

    # Health check
    healthy, status = AXCLHealthMonitor.is_healthy()
    print(f"\nHealth Status: {status}")

    return healthy


def test_runtime_init():
    """Test AXCL runtime initialization."""
    print("\n" + "="*60)
    print("AXCL Runtime Initialization")
    print("="*60)

    from openpilot.common.axcl_runtime import AXCLRuntime

    try:
        runtime = AXCLRuntime(device_id=0)
        runtime.init()
        print("✅ Runtime initialized successfully")

        runtime.cleanup()
        print("✅ Runtime cleaned up successfully")
        return True

    except Exception as e:
        print(f"❌ Runtime initialization failed: {e}")
        return False


def test_model_loading(model_path: str):
    """Test model loading."""
    print("\n" + "="*60)
    print(f"Model Loading Test: {model_path}")
    print("="*60)

    if not Path(model_path).exists():
        print(f"❌ Model not found: {model_path}")
        return False

    from openpilot.common.axcl_runtime import AXCLRuntime

    try:
        runtime = AXCLRuntime(device_id=0)
        runtime.init()

        # Load model
        start = time.monotonic()
        engine = runtime.load_model(model_path)
        load_time = (time.monotonic() - start) * 1000

        print(f"✅ Model loaded in {load_time:.2f}ms")

        # Cleanup
        engine.destroy()
        runtime.cleanup()

        return True

    except Exception as e:
        print(f"❌ Model loading failed: {e}")
        return False


def test_inference(model_path: str, iterations: int = 10):
    """Test inference with dummy data."""
    print("\n" + "="*60)
    print(f"Inference Test: {iterations} iterations")
    print("="*60)

    if not Path(model_path).exists():
        print(f"❌ Model not found: {model_path}")
        return False

    from openpilot.common.axcl_runtime import AXCLRuntime

    try:
        runtime = AXCLRuntime(device_id=0)
        runtime.init()

        engine = runtime.load_model(model_path)

        # Create dummy input (640×640 BGR image for YOLO)
        dummy_input = np.zeros((640, 640, 3), dtype=np.uint8)

        # Warm-up
        print("Warming up...")
        for _ in range(5):
            engine.infer(dummy_input)

        # Benchmark
        print(f"Running {iterations} iterations...")
        latencies = []

        for i in range(iterations):
            start = time.monotonic()
            output = engine.infer(dummy_input)
            latency = (time.monotonic() - start) * 1000  # ms
            latencies.append(latency)

            if i % 10 == 0:
                print(f"  Iteration {i}/{iterations}: {latency:.2f}ms")

        # Statistics
        latencies_np = np.array(latencies)
        print(f"\n📊 Performance Statistics:")
        print(f"  Mean latency: {latencies_np.mean():.2f}ms")
        print(f"  Std dev: {latencies_np.std():.2f}ms")
        print(f"  Min: {latencies_np.min():.2f}ms")
        print(f"  Max: {latencies_np.max():.2f}ms")
        print(f"  P50: {np.percentile(latencies_np, 50):.2f}ms")
        print(f"  P95: {np.percentile(latencies_np, 95):.2f}ms")
        print(f"  P99: {np.percentile(latencies_np, 99):.2f}ms")

        # Cleanup
        engine.destroy()
        runtime.cleanup()

        # Check if performance meets expectations
        mean_latency = latencies_np.mean()
        if mean_latency < 6.0:  # Expected ~4.5ms for YOLOv8s
            print(f"\n✅ Performance excellent: {mean_latency:.2f}ms < 6ms target")
        elif mean_latency < 10.0:
            print(f"\n⚠️  Performance acceptable: {mean_latency:.2f}ms < 10ms")
        else:
            print(f"\n❌ Performance poor: {mean_latency:.2f}ms > 10ms")

        return True

    except Exception as e:
        print(f"❌ Inference test failed: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_hardware_capabilities():
    """Test hardware capabilities detection."""
    print("\n" + "="*60)
    print("Hardware Capabilities Detection")
    print("="*60)

    from openpilot.system.hardware.capabilities import HardwareCapabilities
    from openpilot.common.params import Params

    params = Params()

    # Run detection
    HardwareCapabilities.update_capabilities(params)

    # Print NPU allocation
    HardwareCapabilities.print_npu_allocation()

    return True


def main():
    parser = argparse.ArgumentParser(description="Test AX-M1 integration")
    parser.add_argument("--check", action="store_true", help="Run health check only")
    parser.add_argument("--test-inference", nargs="?", const="default", metavar="MODEL", help="Test inference (uses platform default if omitted)")
    parser.add_argument("--benchmark", nargs="?", const="default", metavar="MODEL", help="Benchmark model (uses platform default if omitted)")
    parser.add_argument("--iterations", type=int, default=100, help="Number of benchmark iterations")
    parser.add_argument("--full", action="store_true", help="Run full test suite")

    args = parser.parse_args()

    results = {}

    if args.check or args.full:
        results["health_check"] = test_health_check()

    if args.full:
        results["runtime_init"] = test_runtime_init()

    if args.test_inference is not None:
        model = args.test_inference
        if model == "default":
            model = str(get_adjacent_yolo_path())
        results["model_loading"] = test_model_loading(model)
        results["inference"] = test_inference(model, iterations=10)

    if args.benchmark is not None:
        model = args.benchmark
        if model == "default":
            model = str(get_adjacent_depth_path())
        results["benchmark"] = test_inference(model, iterations=args.iterations)

    if args.full:
        # Test with example model if available
        example_model = str(get_adjacent_yolo_path())
        if Path(example_model).exists():
            results["model_loading"] = test_model_loading(example_model)
            results["inference"] = test_inference(example_model, iterations=50)
        else:
            print(f"\n⚠️  Example model not found: {example_model}")
            print("   Convert model using Pulsar2 first")

        results["capabilities"] = test_hardware_capabilities()

    # Summary
    if results:
        print("\n" + "="*60)
        print("Test Summary")
        print("="*60)

        passed = sum(1 for v in results.values() if v)
        total = len(results)

        for test, result in results.items():
            status = "✅ PASS" if result else "❌ FAIL"
            print(f"{test:20s}: {status}")

        print("-"*60)
        print(f"Total: {passed}/{total} tests passed")
        print("="*60)

        return 0 if passed == total else 1

    else:
        # No tests specified
        parser.print_help()
        return 1


if __name__ == "__main__":
    exit(main())
