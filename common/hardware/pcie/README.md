# Platform-Agnostic PCIe Hardware

PCIe accelerators that work on ANY platform.

## Files
- `axcl.py` - AXERA AX650N PCIe NPU (15.7 TOPS, vision models)
- `hailo.py` - Hailo M8 PCIe NPU (26 TOPS, lidar models)

## Usage
```python
from openpilot.common.hardware.pcie.axcl import AXCLRuntime
from openpilot.common.hardware.pcie.hailo import HailoAdapter

# AXCL for vision models
axcl_runtime = AXCLRuntime(device_id=0)

# Hailo for lidar models
hailo_adapter = HailoAdapter()
```
