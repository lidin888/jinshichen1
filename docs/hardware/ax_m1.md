# AX-M1 Accelerator Integration

EnhancedOpenpilot supports the Radxa AICore AX-M1 PCIe accelerator for blind-spot and driver monitoring workloads. This note consolidates the previous AX-M1 planning guides into one reference that tracks what already works, how the accelerator is wired into the perception stack, and the remaining gaps before production deployment.

## Accelerator Profile

| Attribute | Value | Notes |
|-----------|-------|-------|
| SoC | AXERA AX8850 | 24 INT8 TOPS, octa-core Cortex-A55 |
| Interface | PCIe 2.0 ×2 (M.2 2280 M-key) | Targets RK3588 PCIe 2.0_2 slot |
| Memory | 8 GB LPDDR4X | Dedicated to the accelerator |
| Power | ≤ 8 W typical | Passive heatsink recommended |
| Runtime | AXCL (AXERA Compute Library) | Accessed via `pyaxengine` bindings |

The RK3588 keeps modeld on the on-board NPU while offloading blind-spot left/right and driver-monitoring detectors to the AX-M1. Future work can repurpose PCIe 3.0 lanes for additional accelerators such as Hailo-8.

## Pipeline Integration

```
USB / CSI Cameras ─┐
                   ├─┬─ leftd  ─╮
                   │ │         ├─ AXCL runtime → YOLOv8n-seg (axmodel)
                   │ │         ╰─ Depth-Anything V2 (axmodel)
                   │ │
                   │ └─ rightd ─┬─ AXCL runtime → YOLOv8n-seg (axmodel)
                   │            ╰─ Depth-Anything V2 (axmodel)
                   │
                   └─ webcamd → driverd → optional AXCL integration (future)

modeld + stereod remain on the RKNN runtime (RK3588 NPU cores).
```

## Software Stack & Tooling

- **Runtime bindings**: `openpilot.common.axcl_runtime` wraps `libaxcl.so` for Python clients and exposes health telemetry via `axcl-smi`.
- **Detector wrappers**: `selfdrive/modeld/vision/{yolo_axcl.py, depth_anything_axcl.py}` load `.axmodel` networks and select AXCL at runtime when `/dev/axcl` is present.
- **Model conversion**: `tools/axcl/convert_yolov8_to_axmodel.sh` and `convert_depth_anything_to_axmodel.sh` wrap Pulsar2 Docker flows (ONNX → AX model). Run conversions on x86 hosts with the official Pulsar2 SDK.
- **Deployment expectations**:
  ```bash
  wget https://github.com/AXERA-TECH/pyaxengine/releases/download/0.1.3.rc1/axengine-0.1.3-py3-none-any.whl
  pip install axengine-0.1.3-py3-none-any.whl
  sudo install axcl-smi  # packaged with the Radxa AXCL SDK
  ```

## Current Status

| Area | State | Notes |
|------|-------|-------|
| AXCL runtime wrapper | ✅ Implemented | `common/axcl_runtime.py` loads models, handles DMA-BUF import, performs cleanup |
| Blind-spot YOLO integration | ✅ Online | `leftd` / `rightd` select AXCL models when present |
| Depth estimation models | ✅ Online | Depth-Anything-V2 runs on AX-M1 |
| Driver monitoring offload | ⏳ Planned | Plumbing prepared; gating on validation |
| Shared calibration / configs | ✅ Documented | Environment variables control model paths and thresholds |

## Validation & Monitoring

1. **Device discovery**
   ```bash
   ls /dev/axcl
   axcl-smi info
   ```
2. **Runtime diagnostics** (via `AXCLHealthMonitor`)
   - `axcl-smi info --npu` – check utilization and thermals
   - `axcl-smi info --temp` – confirm thermal headroom (value / 1000 = °C)
3. **Functional smoke test**
   ```python
   from openpilot.common.axcl_runtime import create_axcl_runtime
   runtime = create_axcl_runtime()
   runtime.run_model("/data/models/yolov8n_seg.axmodel", input_blob)
   ```

## Outstanding Work

- End-to-end soak testing with dual USB cameras and driver monitoring simultaneously active.
- Packaging the AXCL wheel and utilities in the standard `tools/op.sh setup` flow.
- Recording benchmark traces (latency, utilization, power) for regression alerts.
- Documenting recovery steps for PCIe hot-unplug or driver resets.

This document replaces `AX_M1_ADAS_PIPELINE_INTEGRATION.md`, `AX_M1_AXCL_INTEGRATION.md`, and `AX_M1_PCIE_ACCELERATOR_INTEGRATION.md`. Update references to point here when mentioning AX-M1 support.
