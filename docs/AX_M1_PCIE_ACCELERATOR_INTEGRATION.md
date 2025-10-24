# Radxa AICore AX-M1 PCIe Accelerator Integration Plan

**Date**: 2025-10-24
**Status**: Planning Phase
**Target**: Offload webcamd/leftd/rightd inference to PCIe 2.0_2
**Future**: Hailo-8 on PCIe 3.0 (lanes 1 & 2 combined, x4)

---

## Executive Summary

The **Radxa AICore AX-M1** is an M.2 2280 PCIe AI accelerator featuring the **AXERA AX8850 SoC** with **24 TOPS INT8** performance. Integration plan targets offloading YOLO inference for blind-spot monitoring (leftd/rightd) and driver monitoring (webcamd/driverd) to free RK3588 NPU cores for main vision processing (modeld).

---

## Hardware Specifications

### Radxa AICore AX-M1

| Specification | Value | Notes |
|---------------|-------|-------|
| **SoC** | AXERA AX8850 | Octa-core ARM Cortex-A55 @ 1.5 GHz |
| **NPU Performance** | 24 TOPS @ INT8 | 33% more than RK3588 NPU (18 TOPS) |
| **Memory** | 8GB LPDDR4X | Dedicated, separate from host |
| **PCIe Interface** | PCIe 2.0 ×2 | ~1 GB/s bidirectional bandwidth |
| **Form Factor** | M.2 2280 M-Key | Standard slot compatibility |
| **Power** | ≤ 8W typical | Low power for edge deployment |
| **VPU** | 8K H.264/H.265 encode/decode | 16-channel 1080p decode |

### RK3588 PCIe Configuration

**Current Setup**:
- PCIe 2.0_2: **Available** (2 lanes, Gen 2.0) → **Target for AX-M1**
- PCIe 3.0 (lanes 1 & 2): **Reserved for future Hailo-8** (4 lanes combined, Gen 3.0)

**Bandwidth**:
- PCIe 2.0 ×2: ~1 GB/s (500 MB/s per lane × 2)
- PCIe 3.0 ×4: ~4 GB/s (1 GB/s per lane × 4)

---

## Performance Comparison

### NPU Comparison

| Platform | TOPS (INT8) | Cores | Use Case |
|----------|-------------|-------|----------|
| **RK3588 NPU** | 18 TOPS | 3× 6 TOPS | modeld (vision + policy) |
| **AX-M1 (AX8850)** | 24 TOPS | Unified | webcamd, leftd, rightd |
| **Hailo-8** (future) | 26 TOPS | 2× 13 TOPS | TBD (additional models) |

### YOLO Inference Latency

**AX8850 Benchmarks** (from M5Stack documentation):
- **YOLOv8s**: ~4.54ms per frame @ 640×640
- **YOLOv5**: Similar performance (4-5ms range)

**Expected vs. Current**:

| Process | Current (RK3588 NPU) | With AX-M1 | Improvement |
|---------|----------------------|------------|-------------|
| leftd YOLO | ~15-20ms | ~4.5ms | **3-4× faster** |
| rightd YOLO | ~15-20ms | ~4.5ms | **3-4× faster** |
| webcamd/driverd | Software (slow) | ~4.5ms | **Hardware accelerated** |

**Total Expected Gain**: Frees 30-40ms of RK3588 NPU time per frame for modeld.

---

## SDK and API

### AXCL API Overview

The AX8850 uses **AXCL** (AXERA Compute Library) API divided into:

1. **Runtime API**
   - **Memory Management**: Allocate/free memory on host and accelerator
   - **Engine API**: NPU initialization, model loading, inference execution

2. **Native API**
   - Low-level access to hardware features
   - Advanced optimization controls

### Key API Components

```c
// Memory allocation on accelerator
axcl_mem_handle_t axcl_mem_alloc(size_t size, axcl_mem_type_t type);
void axcl_mem_free(axcl_mem_handle_t handle);

// Engine initialization
axcl_engine_handle_t axcl_engine_create(const char *model_path);
int axcl_engine_load_model(axcl_engine_handle_t engine);

// Inference execution
int axcl_engine_set_input(axcl_engine_handle_t engine, int index, void *data, size_t size);
int axcl_engine_run(axcl_engine_handle_t engine);
int axcl_engine_get_output(axcl_engine_handle_t engine, int index, void **data, size_t *size);
```

### Model Format

- **Input**: ONNX models
- **Conversion**: Pulsar2 toolchain (converts ONNX → .axmodel)
- **Runtime**: `.axmodel` files loaded by AXCL Engine

---

## Integration Architecture

### Current RK3588 Pipeline

```
┌─────────────┐
│  Camera     │ BGR frames
│  (IMX415)   │────────────┐
└─────────────┘            │
                           ▼
                    ┌──────────────┐
                    │ RGA Hardware │ Resize to 640×640
                    └──────┬───────┘
                           │
                           ▼
                    ┌──────────────┐
                    │  RK3588 NPU  │ YOLO inference
                    │  (18 TOPS)   │ (RKNN runtime)
                    └──────┬───────┘
                           │
                           ▼
                    ┌──────────────┐
                    │  leftd.py    │ Detection processing
                    └──────────────┘
```

### Proposed AX-M1 Pipeline

```
┌─────────────┐
│  Camera     │ BGR frames
│  (IMX415)   │────────────┐
└─────────────┘            │
                           ▼
                    ┌──────────────┐
                    │ RGA Hardware │ Resize to 640×640
                    └──────┬───────┘
                           │
                           ▼
                    ┌──────────────┐
                    │  PCIe DMA    │ Zero-copy transfer
                    └──────┬───────┘
                           │
                           ▼
                    ┌──────────────┐
                    │   AX-M1 NPU  │ YOLO inference
                    │  (24 TOPS)   │ (AXCL runtime)
                    └──────┬───────┘
                           │
                           ▼
                    ┌──────────────┐
                    │  leftd.py    │ Detection processing
                    └──────────────┘
```

**Key Benefit**: RK3588 NPU freed for modeld (vision + policy networks).

---

## Implementation Plan

### Phase 1: Driver and SDK Integration (Week 1)

**Goal**: Get AX-M1 recognized and AXCL SDK working.

#### 1.1 Hardware Setup
```bash
# Verify PCIe detection
lspci | grep -i axera
# Expected: Shows AX8850 device on PCIe 2.0_2

# Check kernel driver
lsmod | grep ax
dmesg | grep -i axera
```

#### 1.2 SDK Installation
```bash
# Install AXCL SDK (from Radxa or AXERA-TECH GitHub)
git clone https://github.com/AXERA-TECH/ax-pipeline
cd ax-pipeline
./install_sdk.sh

# Verify SDK
axcl_run_model --help
```

#### 1.3 Test Inference
```bash
# Download YOLOv8s model
wget https://huggingface.co/AXERA-TECH/yolov8s/resolve/main/yolov8s.axmodel

# Run benchmark
axcl_run_model yolov8s.axmodel --input test.jpg --warmup 10 --loop 100
# Expected: ~4.5ms per inference
```

**Deliverable**: AX-M1 detected, SDK working, YOLO benchmark complete.

---

### Phase 2: Python Wrapper (Week 2)

**Goal**: Create Python API for AXCL to integrate with leftd/rightd/webcamd.

#### 2.1 AXCL Python Bindings

Create `common/axcl_runner.py`:

```python
import ctypes
import numpy as np
from typing import Optional

class AXCLRunner:
    """Python wrapper for AXERA AX8850 NPU inference via AXCL API."""

    def __init__(self, model_path: str, device_id: int = 0):
        self.lib = ctypes.CDLL("libaxcl.so")
        self.model_path = model_path
        self.device_id = device_id
        self.engine = None

    def init_runtime(self):
        """Initialize AXCL runtime and load model."""
        # Call axcl_engine_create()
        self.engine = self.lib.axcl_engine_create(self.model_path.encode())
        if not self.engine:
            raise RuntimeError(f"Failed to load model: {self.model_path}")

        # Load model to NPU
        ret = self.lib.axcl_engine_load_model(self.engine)
        if ret != 0:
            raise RuntimeError("Failed to load model to NPU")

    def infer(self, input_array: np.ndarray) -> np.ndarray:
        """Run inference on input image.

        Args:
            input_array: BGR image, shape (640, 640, 3), dtype uint8

        Returns:
            Detection results (boxes, scores, classes)
        """
        # Set input
        input_ptr = input_array.ctypes.data_as(ctypes.c_void_p)
        self.lib.axcl_engine_set_input(
            self.engine, 0, input_ptr, input_array.nbytes
        )

        # Run inference
        self.lib.axcl_engine_run(self.engine)

        # Get output
        output_ptr = ctypes.c_void_p()
        output_size = ctypes.c_size_t()
        self.lib.axcl_engine_get_output(
            self.engine, 0, ctypes.byref(output_ptr), ctypes.byref(output_size)
        )

        # Convert to numpy
        output = np.ctypeslib.as_array(
            ctypes.cast(output_ptr, ctypes.POINTER(ctypes.c_float)),
            shape=(output_size.value // 4,)  # Assuming float32
        )

        return output

    def __del__(self):
        """Cleanup resources."""
        if self.engine:
            self.lib.axcl_engine_destroy(self.engine)
```

#### 2.2 Model Conversion

Convert existing ONNX models to AX8850 format:

```bash
# Use Pulsar2 toolchain (AXERA's model converter)
pulsar2 convert \
    --input yolov8s.onnx \
    --output yolov8s.axmodel \
    --target ax8850 \
    --precision int8 \
    --calibration calibration_data/
```

**Deliverable**: Python wrapper working, YOLO models converted to .axmodel.

---

### Phase 3: Integration with leftd/rightd (Week 3)

**Goal**: Modify leftd/rightd to use AX-M1 instead of RK3588 NPU.

#### 3.1 Modify leftd.py

```python
# selfdrive/sided/leftd.py

from openpilot.common.axcl_runner import AXCLRunner  # New
from openpilot.common.rga_pool import RGAPool

class LeftBlindSpotDaemon:
    def __init__(self):
        # ... existing code ...

        # Use AX-M1 for YOLO inference instead of RK3588 NPU
        self.use_ax_m1 = os.path.exists("/dev/axera0")  # Check if AX-M1 present

        if self.use_ax_m1:
            self.detector = AXCLRunner(
                model_path="/data/models/yolov8s_blindspot.axmodel",
                device_id=0
            )
        else:
            # Fallback to RK3588 NPU
            self.detector = YoloRKNNDetector(...)

        self.detector.init_runtime()

    def process_frame(self, frame):
        # RGA resize (unchanged)
        yolo_input = self.rga_pool.resize_for_yolo(frame)

        # Inference (now on AX-M1)
        detections = self.detector.infer(yolo_input)

        # ... rest of processing ...
```

**Key Changes**:
- Detection: Use AXCL runner if AX-M1 present, fallback to RKNN
- RGA preprocessing: **Unchanged** (still uses RK3588 RGA hardware)
- CPU affinity: **Unchanged** (still on LITTLE_CORES for preprocessing)

**Deliverable**: leftd/rightd using AX-M1 for inference, validated with test footage.

---

### Phase 4: PCIe DMA Optimization (Week 4)

**Goal**: Implement zero-copy PCIe DMA for maximum performance.

Currently: `memcpy()` from host RAM → PCIe → AX-M1 RAM
Optimized: DMA transfer with zero-copy

```python
class AXCLRunner:
    def infer_zerocopy(self, input_fd: int, size: int) -> np.ndarray:
        """Zero-copy inference using DMA-BUF file descriptor.

        Args:
            input_fd: DMA-BUF fd from RGA output
            size: Buffer size
        """
        # Import DMA-BUF to AX-M1 memory
        ax_mem = self.lib.axcl_mem_import_dmabuf(input_fd, size)

        # Set input (no memcpy!)
        self.lib.axcl_engine_set_input_mem(self.engine, 0, ax_mem)

        # Run inference
        self.lib.axcl_engine_run(self.engine)

        # Get output
        # ... (same as before)
```

**Expected Gain**: Eliminate 1-2ms memcpy overhead.

**Deliverable**: Zero-copy DMA working, latency measured.

---

## Expected Performance Impact

### Before AX-M1

| Process | NPU | Latency | Utilization |
|---------|-----|---------|-------------|
| modeld | RK3588 | 25ms | 50% (vision) + 30% (policy) = **80%** |
| leftd YOLO | RK3588 | 18ms | **10%** |
| rightd YOLO | RK3588 | 18ms | **10%** |
| **Total** | RK3588 | - | **100% (saturated)** |

### After AX-M1

| Process | NPU | Latency | Utilization |
|---------|-----|---------|-------------|
| modeld | RK3588 | 25ms → **20ms** | **80%** (freed from YOLO) |
| leftd YOLO | **AX-M1** | 18ms → **4.5ms** | AX-M1: 20% |
| rightd YOLO | **AX-M1** | 18ms → **4.5ms** | AX-M1: 20% |
| webcamd YOLO | **AX-M1** | N/A → **4.5ms** | AX-M1: 20% |
| **Total** | Both | - | RK3588: 80%, AX-M1: 60% |

**Key Improvements**:
- ✅ **4× faster** blind-spot detection (18ms → 4.5ms)
- ✅ **20% freed** RK3588 NPU capacity for modeld optimization
- ✅ **Hardware-accelerated** driver monitoring (webcamd)
- ✅ **Headroom** for future models on both NPUs

---

## CPU Affinity Strategy

CPU affinity **unchanged** - NPU choice is orthogonal to core assignment:

| Process | Cores | Why |
|---------|-------|-----|
| leftd | LITTLE (A55) | Preprocessing only, inference on AX-M1 |
| rightd | LITTLE (A55) | Preprocessing only, inference on AX-M1 |
| webcamd | LITTLE (A55) | Capture + preprocessing, inference on AX-M1 |
| modeld | BIG (A76) | ADAS critical, uses RK3588 NPU |

**Design Philosophy**: CPU cores handle preprocessing (RGA, data movement), NPUs handle inference. Core assignment based on control criticality, not accelerator choice.

---

## Future: Hailo-8 Integration

### Hailo-8 Specifications

| Specification | Value |
|---------------|-------|
| **NPU Performance** | 26 TOPS @ INT8 |
| **PCIe Interface** | PCIe 3.0 ×4 (requires lane combination) |
| **Power** | ~5W |
| **Latency** | Similar to AX-M1 (~5ms for YOLO) |

### RK3588 PCIe Lane Combination

**Challenge**: RK3588 has PCIe 3.0 lanes 1 & 2 as separate ×1 links.

**Solution**: Use PCIe bifurcation/lane combination (hardware/BIOS setting):
```
PCIe 3.0 Lane 1 + Lane 2 → Combined ×4 link for Hailo-8
```

**Expected Setup**:
- AX-M1: PCIe 2.0_2 (×2, Gen 2)
- Hailo-8: PCIe 3.0 (×4, Gen 3) - combined lanes 1 & 2

### Dual-Accelerator Architecture

```
RK3588 SoC
├─ Built-in NPU (18 TOPS) → modeld (vision + policy)
├─ PCIe 2.0_2 (×2) → AX-M1 (24 TOPS) → leftd, rightd, webcamd
└─ PCIe 3.0 (×4) → Hailo-8 (26 TOPS) → TBD (future models)
```

**Total NPU Capacity**: 18 + 24 + 26 = **68 TOPS** across 3 NPUs!

---

## Resources

### Official Documentation
- Radxa AICore AX-M1: https://docs.radxa.com/en/aicore/ax-m1
- M5Stack AXCL API Reference: https://docs.m5stack.com/en/guide/ai_accelerator/llm-8850/m5_llm_8850_axcl_api
- AXERA GitHub: https://github.com/AXERA-TECH

### Code Examples
- ax-pipeline: https://github.com/AXERA-TECH/ax-pipeline (Image processing + NPU examples)
- AXCL Samples: PCIe accelerator examples for common models

### Model Hub
- AXERA HuggingFace: Pre-converted .axmodel files for YOLOv8, etc.

---

## Risk Assessment

| Risk | Likelihood | Impact | Mitigation |
|------|------------|--------|-----------|
| PCIe driver compatibility | Medium | High | Test on LubanCat board first, contact Radxa support |
| AXCL SDK learning curve | Low | Medium | Well-documented, similar to RKNN API |
| DMA-BUF import issues | Medium | Medium | Fallback to memcpy if zero-copy fails |
| Model accuracy regression | Low | High | Validate on test dataset before deployment |
| Thermal/power issues | Low | Low | AX-M1 ≤8W, within RK3588 thermal budget |

---

## Timeline

| Phase | Duration | Deliverable |
|-------|----------|-------------|
| Phase 1: Driver + SDK | 1 week | AX-M1 detected, YOLO benchmark |
| Phase 2: Python wrapper | 1 week | AXCL API accessible from Python |
| Phase 3: leftd/rightd integration | 1 week | YOLO on AX-M1, validated |
| Phase 4: DMA optimization | 1 week | Zero-copy working, latency measured |
| **Total** | **4 weeks** | AX-M1 fully integrated |

---

## Success Criteria

1. ✅ AX-M1 recognized on PCIe 2.0_2
2. ✅ YOLO inference < 5ms per frame
3. ✅ leftd/rightd latency reduced by 3-4×
4. ✅ RK3588 NPU freed for modeld optimization
5. ✅ System stable under continuous operation
6. ✅ Power consumption within budget (<8W for AX-M1)

---

**Status**: 📋 Ready for Hardware Procurement and Phase 1 Implementation
**Next Step**: Order Radxa AICore AX-M1 module and begin driver integration
