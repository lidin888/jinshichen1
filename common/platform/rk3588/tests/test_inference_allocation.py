"""Tests for RK3588 inference allocation."""

import unittest
from pathlib import Path

import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', '..', '..'))

from common.inference.types import Backend, ModelSpec, TaskType
from common.platform.rk3588.inference_allocation import (
    RK3588InferenceAllocator,
    AllocationStrategy,
)


class TestRK3588InferenceAllocator(unittest.TestCase):
    """Test RK3588 inference allocation strategy."""

    def setUp(self):
        """Set up test fixtures."""
        self.allocator = RK3588InferenceAllocator()
        self.test_spec = ModelSpec(
            model_id="test_model",
            task=TaskType.DETECTION,
            backend=Backend.RKNN,
            model_path=Path("/tmp/test.rknn"),
            input_size=(640, 640),
            priority=5,
            cores="all",
        )

    def test_allocation_map_complete(self):
        """Test that all expected models are in the allocation map."""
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
        
        for model_id in expected_models:
            allocation = self.allocator.get_allocation(model_id)
            self.assertIsNotNone(allocation, f"Missing allocation for {model_id}")
            self.assertIsInstance(allocation, AllocationStrategy)

    def test_vision_model_allocation(self):
        """Test vision model allocation."""
        allocation = self.allocator.get_allocation("vision_model")
        self.assertEqual(allocation.backend, Backend.RKNN)
        self.assertEqual(allocation.device, "main_npu")
        self.assertEqual(allocation.cores, "0,1")
        self.assertEqual(allocation.memory_strategy, "dmabuf")
        self.assertEqual(allocation.priority, 0)

    def test_policy_model_allocation(self):
        """Test policy model allocation."""
        allocation = self.allocator.get_allocation("policy_model")
        self.assertEqual(allocation.backend, Backend.RKNN)
        self.assertEqual(allocation.device, "main_npu")
        self.assertEqual(allocation.cores, "2")
        self.assertEqual(allocation.memory_strategy, "dmabuf")
        self.assertEqual(allocation.priority, 0)

    def test_adjacent_yolo_allocation(self):
        """Test adjacent lane YOLO allocation."""
        allocation = self.allocator.get_allocation("adjacent_yolo")
        self.assertEqual(allocation.backend, Backend.AXCL)
        self.assertEqual(allocation.device, "pcie_axcl")
        self.assertIsNone(allocation.cores)  # AXCL manages its own cores
        self.assertEqual(allocation.memory_strategy, "default")
        self.assertEqual(allocation.priority, 4)

    def test_pointpillars_allocation(self):
        """Test PointPillars allocation."""
        allocation = self.allocator.get_allocation("pointpillars")
        self.assertEqual(allocation.backend, Backend.HAILO)
        self.assertEqual(allocation.device, "pcie_hailo")
        self.assertIsNone(allocation.cores)  # HAILO manages its own cores
        self.assertEqual(allocation.memory_strategy, "default")
        self.assertEqual(allocation.priority, 2)

    def test_apply_allocation(self):
        """Test applying allocation to ModelSpec."""
        # Test with vision_model (has allocation)
        spec = ModelSpec(
            model_id="vision_model",
            task=TaskType.DETECTION,
            backend=Backend.RKNN,  # Will be overridden
            model_path=Path("/tmp/test.rknn"),
            input_size=(640, 640),
            priority=5,  # Will be overridden
            cores="all",  # Will be overridden
        )
        
        updated_spec = self.allocator.apply_allocation(spec)
        
        # Check that allocation was applied
        self.assertEqual(updated_spec.backend, Backend.RKNN)
        self.assertEqual(updated_spec.cores, "0,1")
        self.assertEqual(updated_spec.priority, 0)
        self.assertEqual(updated_spec.metadata['device'], "main_npu")
        self.assertEqual(updated_spec.metadata['memory_strategy'], "dmabuf")

    def test_apply_allocation_no_match(self):
        """Test applying allocation to unknown model."""
        spec = ModelSpec(
            model_id="unknown_model",
            task=TaskType.DETECTION,
            backend=Backend.RKNN,
            model_path=Path("/tmp/test.rknn"),
            input_size=(640, 640),
            priority=5,
            cores="all",
        )
        
        updated_spec = self.allocator.apply_allocation(spec)
        
        # Should return unchanged spec
        self.assertEqual(updated_spec.backend, Backend.RKNN)
        self.assertEqual(updated_spec.cores, "all")
        self.assertEqual(updated_spec.priority, 5)
        self.assertNotIn('device', updated_spec.metadata)

    def test_npu_budget_allocation(self):
        """Test that NPU budget is correctly allocated."""
        # Main NPU models should use cores 0,1 and 2
        vision_allocation = self.allocator.get_allocation("vision_model")
        policy_allocation = self.allocator.get_allocation("policy_model")
        stereo_yolo_allocation = self.allocator.get_allocation("stereo_yolo")
        stereo_seg_allocation = self.allocator.get_allocation("stereo_seg")
        
        # All should use main_npu device
        self.assertEqual(vision_allocation.device, "main_npu")
        self.assertEqual(policy_allocation.device, "main_npu")
        self.assertEqual(stereo_yolo_allocation.device, "main_npu")
        self.assertEqual(stereo_seg_allocation.device, "main_npu")
        
        # Core allocation should be balanced
        self.assertEqual(vision_allocation.cores, "0,1")
        self.assertEqual(policy_allocation.cores, "2")
        self.assertEqual(stereo_yolo_allocation.cores, "0,1")
        self.assertEqual(stereo_seg_allocation.cores, "2")

    def test_no_resource_conflicts(self):
        """Test that there are no resource conflicts between accelerators."""
        # Each accelerator should have dedicated models
        main_npu_models = []
        pcie_axcl_models = []
        pcie_hailo_models = []
        
        for model_id, allocation in self.allocator.ALLOCATION_MAP.items():
            if allocation.device == "main_npu":
                main_npu_models.append(model_id)
            elif allocation.device == "pcie_axcl":
                pcie_axcl_models.append(model_id)
            elif allocation.device == "pcie_hailo":
                pcie_hailo_models.append(model_id)
        
        # Verify no overlap
        all_models = set(self.allocator.ALLOCATION_MAP.keys())
        self.assertEqual(len(main_npu_models) + len(pcie_axcl_models) + len(pcie_hailo_models), 
                        len(all_models))
        
        # Verify each model is assigned to exactly one device
        for model in all_models:
            allocations = [alloc for alloc in self.allocator.ALLOCATION_MAP.values() 
                          if alloc.device in ["main_npu", "pcie_axcl", "pcie_hailo"]]
            matching = [alloc for alloc in allocations if model in 
                       [k for k, v in self.allocator.ALLOCATION_MAP.items() if v == alloc]]
            self.assertEqual(len(matching), 1, f"Model {model} has conflicting allocations")


if __name__ == '__main__':
    unittest.main()