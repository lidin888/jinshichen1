#!/usr/bin/env python3
"""Hailo M8 PCIe Accelerator Runtime.

Platform-agnostic interface to Hailo M8 PCIe NPU (26 TOPS).
Primarily used for LiDAR point cloud processing (PointPillars, VoxelNet).

Installation:
    pip install hailo-platform

Dependencies:
    - hailo_platform Python package
    - Hailo Runtime driver
    - PCIe Hailo M8 card installed

Usage:
    adapter = HailoAdapter()
    adapter.load(model_spec)
    result = adapter.infer(point_cloud_data)
    adapter.release()
"""

from pathlib import Path
from typing import Any, List

try:
  import hailo_platform as hailo

  HAILO_AVAILABLE = True
except ImportError:
  HAILO_AVAILABLE = False
  hailo = None

from openpilot.common.inference.adapters.base import InferenceAdapter
from openpilot.common.inference.types import Backend, Detection, InferenceResult, ModelSpec


class HailoAdapter(InferenceAdapter):
  """Hailo HEF model inference adapter.

  Supports Hailo M8 PCIe accelerator for running HEF (Hailo Executable Format)
  models, primarily for lidar point cloud processing.

  HEF models are compiled from ONNX using Hailo Dataflow Compiler.
  """

  def __init__(self):
    if not HAILO_AVAILABLE:
      raise RuntimeError("hailo_platform not available - install hailo-platform package")

    self.device = None
    self.network_group = None
    self.input_vstreams = None
    self.output_vstreams = None
    self.model_id = None
    self.spec = None

  def load(self, spec: ModelSpec) -> bool:
    """Load Hailo HEF model.

    Args:
      spec: Model specification with path to .hef file

    Returns:
      True if model loaded successfully

    Raises:
      FileNotFoundError: If model file not found
      RuntimeError: If Hailo device not found or model loading fails
    """
    if not spec.model_path.exists():
      raise FileNotFoundError(f"Hailo model not found: {spec.model_path}")

    self.spec = spec
    self.model_id = spec.model_id

    # Initialize Hailo device
    devices = hailo.Device.scan()
    if not devices:
      raise RuntimeError("No Hailo devices found")

    self.device = hailo.Device(devices[0])
    print(f"📡 Hailo device found: {devices[0]}")

    # Load HEF (Hailo Executable Format)
    hef = hailo.HEF(str(spec.model_path))

    # Configure network group
    configure_params = self.device.create_configure_params(hef)
    network_groups = self.device.configure(hef, configure_params)
    if not network_groups:
      raise RuntimeError(f"Failed to configure Hailo network for {spec.model_path}")

    self.network_group = network_groups[0]

    # Create input/output virtual streams
    input_vstreams_params = hailo.InputVStreamParams.make_from_network_group(self.network_group, quantized=False, format_type=hailo.FormatType.UINT8)
    output_vstreams_params = hailo.OutputVStreamParams.make_from_network_group(self.network_group, quantized=False, format_type=hailo.FormatType.UINT8)

    self.input_vstreams = hailo.InputVStreams(self.network_group, input_vstreams_params)
    self.output_vstreams = hailo.OutputVStreams(self.network_group, output_vstreams_params)

    print(f"✅ Hailo model loaded: {spec.model_path.name}")
    return True

  def infer(self, inputs: Any) -> InferenceResult:
    """Run inference on Hailo.

    Args:
      inputs: Input data (format depends on model - point cloud for lidar models)

    Returns:
      InferenceResult with detections and metadata
    """
    import time

    start = time.perf_counter()

    if self.input_vstreams is None or self.output_vstreams is None:
      raise RuntimeError("Hailo model not loaded - call load() first")

    # Send input to Hailo
    # Note: Input format depends on model (e.g., voxelized point cloud for PointPillars)
    self.input_vstreams.send(inputs)

    # Receive output from Hailo
    outputs = self.output_vstreams.recv()

    processing_time = (time.perf_counter() - start) * 1000

    # Parse Hailo output (model-specific format)
    detections = self._parse_hailo_output(outputs)

    return InferenceResult(
      model_id=self.model_id,
      backend_used=Backend.HAILO,
      detections=detections,
      processing_time_ms=processing_time,
      raw_output=outputs,
    )

  def _parse_hailo_output(self, outputs: Any) -> List[Detection]:
    """Parse Hailo output to Detection format.

    The output format depends on the model:
    - PointPillars: 3D bounding boxes (x, y, z, w, h, l, rotation)
    - VoxelNet: 3D bounding boxes
    - Lidar segmentation: Point-wise class labels

    This is a placeholder - actual parsing depends on model architecture.

    Args:
      outputs: Raw Hailo output

    Returns:
      List of Detection objects
    """
    # TODO: Implement model-specific output parsing
    # This will be implemented when voxeld daemon is added

    # For now, return empty list as a placeholder
    detections = []

    # Example parsing for PointPillars (not yet implemented):
    # for box in outputs['boxes']:
    #   detections.append(Detection(
    #     class_id=box['class_id'],
    #     class_name=LIDAR_CLASSES[box['class_id']],
    #     confidence=box['score'],
    #     bbox=(box['x'], box['y'], box['w'], box['h']),  # 2D projection
    #     depth=box['z'],
    #   ))

    return detections

  def release(self):
    """Release Hailo resources."""
    if self.network_group:
      self.network_group.release()
    if self.device:
      self.device.release()
    self.input_vstreams = None
    self.output_vstreams = None
    print(f"🧹 Hailo resources released for {self.model_id}")

  def __del__(self):
    """Cleanup on deletion."""
    self.release()


__all__ = ['HailoAdapter', 'HAILO_AVAILABLE']
