"""Simple test for RK3588 inference allocation without full imports."""

import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', '..', '..'))

# Import only what we need to avoid dependency issues
import importlib.util
spec = importlib.util.spec_from_file_location(
    "inference_allocation", 
    os.path.join(os.path.dirname(__file__), '..', 'inference_allocation.py')
)
inference_allocation = importlib.util.module_from_spec(spec)
spec.loader.exec_module(inference_allocation)

RK3588InferenceAllocator = inference_allocation.RK3588InferenceAllocator


def test_allocation_map():
    """Test that allocator has all expected models."""
    allocator = RK3588InferenceAllocator()
    
    expected_models = [
        "vision_model",
        "policy_model", 
        "stereo_yolo",
        "stereo_seg",
        "traffic_light",
        "adjacent_yolo",
        "adjacent_depth",
        "adjacent_seg",
        "stereo_yolo_redundant",
        "pointpillars",
        "voxelnet",
        "lidar_segmentation",
    ]
    
    print("Testing allocation map completeness...")
    for model_id in expected_models:
        allocation = allocator.get_allocation(model_id)
        if allocation is None:
            print(f"❌ Missing allocation for {model_id}")
            return False
        else:
            print(f"✅ {model_id}: {allocation.backend.value} on {allocation.device}")
    
    print(f"\n✅ All {len(expected_models)} models have allocations!")
    return True


def test_npu_budget():
    """Test NPU budget allocation."""
    allocator = RK3588InferenceAllocator()
    
    print("\nTesting NPU budget allocation...")
    
    # Main NPU models
    main_npu_models = [
        "vision_model",
        "policy_model",
        "stereo_yolo", 
        "stereo_seg",
        "traffic_light"
    ]
    
    for model_id in main_npu_models:
        allocation = allocator.get_allocation(model_id)
        if allocation.device == "main_npu":
            print(f"✅ {model_id}: {allocation.cores} cores on main NPU")
        else:
            print(f"❌ {model_id}: unexpected device {allocation.device}")
            return False
    
    # PCIe AXCL models
    pcie_axcl_models = [
        "adjacent_yolo",
        "adjacent_depth", 
        "adjacent_seg",
        "stereo_yolo_redundant"
    ]
    
    for model_id in pcie_axcl_models:
        allocation = allocator.get_allocation(model_id)
        if allocation.device == "pcie_axcl":
            print(f"✅ {model_id}: AXCL PCIe accelerator")
        else:
            print(f"❌ {model_id}: unexpected device {allocation.device}")
            return False
    
    # PCIe HAILO models
    pcie_hailo_models = [
        "pointpillars",
        "voxelnet",
        "lidar_segmentation"
    ]
    
    for model_id in pcie_hailo_models:
        allocation = allocator.get_allocation(model_id)
        if allocation.device == "pcie_hailo":
            print(f"✅ {model_id}: HAILO M8 PCIe accelerator")
        else:
            print(f"❌ {model_id}: unexpected device {allocation.device}")
            return False
    
    print("✅ NPU budget allocation looks correct!")
    return True


def test_no_conflicts():
    """Test that there are no resource conflicts."""
    allocator = RK3588InferenceAllocator()
    
    print("\nTesting for resource conflicts...")
    
    device_counts = {}
    for model_id, allocation in allocator.ALLOCATION_MAP.items():
        device = allocation.device
        if device not in device_counts:
            device_counts[device] = []
        device_counts[device].append(model_id)
    
    print(f"Device allocation summary:")
    for device, models in device_counts.items():
        print(f"  {device}: {len(models)} models")
        for model in models:
            print(f"    - {model}")
    
    # Verify no model appears in multiple device lists
    all_models = set()
    for device, models in device_counts.items():
        for model in models:
            if model in all_models:
                print(f"❌ Conflict: {model} appears in multiple device allocations")
                return False
            all_models.add(model)
    
    print("✅ No resource conflicts detected!")
    return True


def main():
    """Run all tests."""
    print("🚀 Testing RK3588 Inference Allocation")
    print("=" * 50)
    
    tests = [
        test_allocation_map,
        test_npu_budget,
        test_no_conflicts,
    ]
    
    passed = 0
    for test in tests:
        try:
            if test():
                passed += 1
            else:
                print(f"❌ Test {test.__name__} failed")
        except Exception as e:
            print(f"❌ Test {test.__name__} failed with exception: {e}")
    
    print("\n" + "=" * 50)
    print(f"Tests passed: {passed}/{len(tests)}")
    
    if passed == len(tests):
        print("🎉 All tests passed! RK3588 inference allocation is working correctly.")
        return True
    else:
        print("❌ Some tests failed. Please check the implementation.")
        return False


if __name__ == '__main__':
    success = main()
    exit(0 if success else 1)