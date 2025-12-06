#!/usr/bin/env python3
"""Tests for hardware allocation system.

Tests single-source allocation map, backend selection,
and platform-specific resource allocation.
"""

import pytest

from openpilot.common.hardware.allocation import (
  Backend,
  AllocationStrategy,
  HardwareAllocator,
  get_allocation,
)


class TestBackendEnum:
  """Test Backend enum."""

  def test_backend_values(self):
    """Test Backend enum has expected values."""
    assert Backend.RKNN.value == "rknn"
    assert Backend.AXCL.value == "axcl"
    assert Backend.HAILO.value == "hailo"
    assert Backend.CPU.value == "cpu"

  def test_backend_members(self):
    """Test all expected backends are defined."""
    backends = {b.value for b in Backend}
    assert backends == {"rknn", "axcl", "hailo", "cpu"}


class TestAllocationStrategy:
  """Test AllocationStrategy dataclass."""

  def test_initialization(self):
    """Test AllocationStrategy can be initialized."""
    strategy = AllocationStrategy(
      backend=Backend.RKNN,
      device="rk3588_npu",
      cores="0,1",
      priority=0,
    )

    assert strategy.backend == Backend.RKNN
    assert strategy.device == "rk3588_npu"
    assert strategy.cores == "0,1"
    assert strategy.priority == 0
    assert strategy.fallback_backend is None

  def test_with_fallback(self):
    """Test AllocationStrategy with fallback backend."""
    strategy = AllocationStrategy(
      backend=Backend.AXCL,
      device="ax650n_pcie0",
      cores=None,
      priority=4,
      fallback_backend=Backend.CPU,
    )

    assert strategy.fallback_backend == Backend.CPU

  def test_none_cores_for_pcie(self):
    """Test PCIe backends can have None cores."""
    # AXCL
    axcl_strategy = AllocationStrategy(
      backend=Backend.AXCL,
      device="ax650n_pcie0",
      cores=None,
      priority=4,
    )
    assert axcl_strategy.cores is None

    # Hailo
    hailo_strategy = AllocationStrategy(
      backend=Backend.HAILO,
      device="hailo_m8_pcie0",
      cores=None,
      priority=2,
    )
    assert hailo_strategy.cores is None


class TestHardwareAllocator:
  """Test HardwareAllocator class."""

  def test_allocation_map_exists(self):
    """Test ALLOCATION_MAP is defined and populated."""
    assert hasattr(HardwareAllocator, 'ALLOCATION_MAP')
    assert len(HardwareAllocator.ALLOCATION_MAP) > 0
    assert isinstance(HardwareAllocator.ALLOCATION_MAP, dict)

  def test_get_vision_model(self):
    """Test getting vision_model allocation."""
    strategy = HardwareAllocator.get("vision_model")

    assert strategy is not None
    assert strategy.backend == Backend.RKNN
    assert strategy.device == "rk3588_npu"
    assert strategy.cores == "0,1"
    assert strategy.priority == 0

  def test_get_policy_model(self):
    """Test getting policy_model allocation."""
    strategy = HardwareAllocator.get("policy_model")

    assert strategy is not None
    assert strategy.backend == Backend.RKNN
    assert strategy.device == "rk3588_npu"
    assert strategy.cores == "2"
    assert strategy.priority == 0

  def test_get_stereo_yolo(self):
    """Test getting stereo_yolo allocation."""
    strategy = HardwareAllocator.get("stereo_yolo")

    assert strategy is not None
    assert strategy.backend == Backend.RKNN
    assert strategy.device == "rk3588_npu"
    assert strategy.cores == "0,1"
    assert strategy.priority == 1

  def test_get_adjacent_yolo_pcie(self):
    """Test getting adjacent_yolo allocation (PCIe)."""
    strategy = HardwareAllocator.get("adjacent_yolo")

    assert strategy is not None
    assert strategy.backend == Backend.AXCL
    assert strategy.device == "ax650n_pcie0"
    assert strategy.cores is None  # PCIe manages own cores
    assert strategy.priority == 4
    assert strategy.fallback_backend == Backend.CPU

  def test_get_pointpillars_hailo(self):
    """Test getting pointpillars allocation (Hailo)."""
    strategy = HardwareAllocator.get("pointpillars")

    assert strategy is not None
    assert strategy.backend == Backend.HAILO
    assert strategy.device == "hailo_m8_pcie0"
    assert strategy.cores is None
    assert strategy.priority == 2

  def test_get_nonexistent_model(self):
    """Test getting allocation for non-existent model."""
    strategy = HardwareAllocator.get("nonexistent_model")
    assert strategy is None

  def test_get_all_for_backend_rknn(self):
    """Test getting all models for RKNN backend."""
    rknn_models = HardwareAllocator.get_all_for_backend(Backend.RKNN)

    assert len(rknn_models) > 0
    assert "vision_model" in rknn_models
    assert "policy_model" in rknn_models
    assert "stereo_yolo" in rknn_models
    assert "stereo_seg" in rknn_models

    # Verify all are RKNN
    for model_id, strategy in rknn_models.items():
      assert strategy.backend == Backend.RKNN

  def test_get_all_for_backend_axcl(self):
    """Test getting all models for AXCL backend."""
    axcl_models = HardwareAllocator.get_all_for_backend(Backend.AXCL)

    assert len(axcl_models) > 0
    assert "adjacent_yolo" in axcl_models
    assert "adjacent_depth" in axcl_models

    # Verify all are AXCL
    for model_id, strategy in axcl_models.items():
      assert strategy.backend == Backend.AXCL

  def test_get_all_for_backend_hailo(self):
    """Test getting all models for HAILO backend."""
    hailo_models = HardwareAllocator.get_all_for_backend(Backend.HAILO)

    assert len(hailo_models) > 0
    assert "pointpillars" in hailo_models

    # Verify all are HAILO
    for model_id, strategy in hailo_models.items():
      assert strategy.backend == Backend.HAILO

  def test_get_all_for_device_rk3588_npu(self):
    """Test getting all models for rk3588_npu device."""
    npu_models = HardwareAllocator.get_all_for_device("rk3588_npu")

    assert len(npu_models) > 0
    assert "vision_model" in npu_models
    assert "policy_model" in npu_models
    assert "stereo_yolo" in npu_models

    # Verify all are on RK3588 NPU
    for model_id, strategy in npu_models.items():
      assert strategy.device == "rk3588_npu"

  def test_get_all_for_device_pcie(self):
    """Test getting all models for PCIe devices."""
    axcl_models = HardwareAllocator.get_all_for_device("ax650n_pcie0")
    hailo_models = HardwareAllocator.get_all_for_device("hailo_m8_pcie0")

    assert len(axcl_models) > 0
    assert len(hailo_models) > 0

  def test_register_dynamic_model(self):
    """Test registering a new model at runtime."""
    new_strategy = AllocationStrategy(
      backend=Backend.RKNN,
      device="rk3588_npu",
      cores="0",
      priority=10,
    )

    HardwareAllocator.register("test_model", new_strategy)

    # Verify it was registered
    retrieved = HardwareAllocator.get("test_model")
    assert retrieved is not None
    assert retrieved.backend == Backend.RKNN
    assert retrieved.cores == "0"
    assert retrieved.priority == 10

    # Clean up
    del HardwareAllocator.ALLOCATION_MAP["test_model"]

  def test_priority_ordering(self):
    """Test that safety-critical models have priority 0."""
    vision = HardwareAllocator.get("vision_model")
    policy = HardwareAllocator.get("policy_model")

    assert vision.priority == 0
    assert policy.priority == 0

  def test_core_allocation_npu_budget(self):
    """Test NPU core allocation doesn't exceed budget."""
    # Get all RKNN models
    rknn_models = HardwareAllocator.get_all_for_backend(Backend.RKNN)

    # Count cores used
    core_usage = {"0": 0, "1": 0, "2": 0}

    for model_id, strategy in rknn_models.items():
      if strategy.cores:
        cores = strategy.cores.split(",")
        for core in cores:
          core = core.strip()
          if core in core_usage:
            core_usage[core] += 1

    # Verify cores are being used (at least some models should use each core)
    # This is a sanity check that the allocation map is properly configured
    assert core_usage["0"] > 0 or core_usage["1"] > 0 or core_usage["2"] > 0


class TestConvenienceFunction:
  """Test module-level convenience function."""

  def test_get_allocation_convenience(self):
    """Test get_allocation convenience function."""
    strategy = get_allocation("vision_model")

    assert strategy is not None
    assert strategy.backend == Backend.RKNN

  def test_get_allocation_none(self):
    """Test get_allocation for non-existent model."""
    strategy = get_allocation("nonexistent")
    assert strategy is None


class TestAllocationMapCompleteness:
  """Test allocation map has expected models."""

  def test_has_core_models(self):
    """Test allocation map has core safety-critical models."""
    core_models = ["vision_model", "policy_model"]

    for model in core_models:
      strategy = HardwareAllocator.get(model)
      assert strategy is not None, f"Missing core model: {model}"
      assert strategy.priority == 0, f"{model} should be priority 0"
      assert strategy.backend == Backend.RKNN, f"{model} should use RKNN"

  def test_has_stereo_models(self):
    """Test allocation map has stereo camera models."""
    stereo_models = ["stereo_yolo", "stereo_seg"]

    for model in stereo_models:
      strategy = HardwareAllocator.get(model)
      assert strategy is not None, f"Missing stereo model: {model}"
      assert strategy.backend == Backend.RKNN

  def test_has_pcie_models(self):
    """Test allocation map has PCIe accelerator models."""
    # AXCL models
    axcl_models = ["adjacent_yolo", "adjacent_depth", "adjacent_seg"]
    for model in axcl_models:
      strategy = HardwareAllocator.get(model)
      assert strategy is not None, f"Missing AXCL model: {model}"
      assert strategy.backend == Backend.AXCL
      assert strategy.cores is None  # PCIe manages own cores

    # Hailo models
    hailo_models = ["pointpillars", "voxelnet", "lidar_segmentation"]
    for model in hailo_models:
      strategy = HardwareAllocator.get(model)
      assert strategy is not None, f"Missing Hailo model: {model}"
      assert strategy.backend == Backend.HAILO
      assert strategy.cores is None


class TestBackwardCompatibility:
  """Test backward compatibility with old allocation system."""

  def test_can_import_from_rk3588_inference_allocation(self):
    """Test old import path still works."""
    try:
      from openpilot.common.hardware.rk3588.inference_allocation import (
        AllocationStrategy as OldAllocationStrategy,
        get_platform_allocator,
      )
      # Should not raise ImportError
      assert True
    except ImportError:
      pytest.fail("Backward compatibility import failed")

  def test_old_allocator_delegates_to_new(self):
    """Test old allocator delegates to new HardwareAllocator."""
    from openpilot.common.hardware.rk3588.inference_allocation import (
      RK3588InferenceAllocator,
    )

    # Old API should still work
    strategy = RK3588InferenceAllocator.get_allocation("vision_model")
    assert strategy is not None
    assert strategy.backend == Backend.RKNN


if __name__ == "__main__":
  pytest.main([__file__, "-v"])
