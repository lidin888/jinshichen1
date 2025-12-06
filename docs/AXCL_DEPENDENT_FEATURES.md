# AXCL-Dependent Features - Hardware Tier System

**Date**: 2024-12-06
**Purpose**: Document which features require AXCL accelerator

---

## Hardware Tiers

### Tier 1: Base System (RK3588 Only - No AXCL)

**Hardware**:
- RK3588 SoC with 6 TOPS NPU
- CSI cameras (road + stereo)
- No PCIe accelerators

**Enabled Features**:
- ✅ **modeld** (vision + policy) - RK3588 NPU cores 0,1,2
- ✅ **stereod** (YOLO + segmentation) - RK3588 NPU cores 0,1,2
- ✅ **controlsd** (steering + acceleration control)
- ✅ **plannerd** (path planning)
- ✅ **locationd** (GPS + positioning)
- ✅ **UI** (driver interface)

**Disabled Features**:
- ❌ **leftd** (adjacent lane left camera) - Requires AXCL
- ❌ **rightd** (adjacent lane right camera) - Requires AXCL
- ❌ **voiced** (voice commands) - Requires AXCL

**Use Case**: Budget builds, development systems, base ADAS functionality

---

### Tier 2: Full System (RK3588 + AXCL PCIe)

**Hardware**:
- RK3588 SoC with 6 TOPS NPU
- CSI cameras (road + stereo)
- **AXCL PCIe (AX650N - 3 TOPS)**
- USB cameras (driver-facing, left adjacent, right adjacent)

**Enabled Features**:
- ✅ **All Tier 1 features**
- ✅ **leftd** (adjacent lane left camera) - AXCL PCIe
- ✅ **rightd** (adjacent lane right camera) - AXCL PCIe
- ✅ **voiced** (voice commands) - AXCL PCIe

**Use Case**: Full-featured system with adjacent lane monitoring and voice control

---

## AXCL Resource Allocation by Tier

### Tier 1 (No AXCL)

```
Main NPU (6.0 TOPS):
├─ modeld: 3.5 TOPS (vision 2.5 + policy 1.0)
├─ stereod: 2.5 TOPS (YOLO 1.5 + segmentation 1.0)
└─ TOTAL: 6.0 TOPS (100% utilized)

AXCL PCIe: N/A (not present)
```

### Tier 2 (With AXCL)

```
Main NPU (6.0 TOPS):
├─ modeld: 3.5 TOPS (vision 2.5 + policy 1.0)
├─ stereod: 2.5 TOPS (YOLO 1.5 + segmentation 1.0)
└─ TOTAL: 6.0 TOPS (100% utilized)

AXCL PCIe (3.0 TOPS):
├─ leftd: 1.0 TOPS (adjacent_yolo + adjacent_depth)
├─ rightd: 1.0 TOPS (adjacent_yolo + adjacent_depth)
├─ voiced: 1.0 TOPS (whisper_tiny, on-demand)
└─ TOTAL: 3.0 TOPS (100% utilized)
```

---

## Feature Detection Logic

### Capability Detection (system/hardware/capabilities.py)

```python
def update_capabilities(params: Params):
    # Detect AXCL accelerator
    axcl_available, _ = has_ax_m1_accelerator()
    params.put_bool("HasAXM1Accelerator", axcl_available)

    if axcl_available:
        # TIER 2: Enable AXCL-dependent features

        # leftd/rightd: Requires AXCL + USB cameras + YOLO models
        cameras_available, _ = has_usb_adjacent_cameras()
        yolo_available, _ = has_yolo_models_for_ax_m1()
        enable_adjacent = axcl_available and cameras_available and yolo_available
        params.put_bool("AdjacentLaneMonitoringAvailable", enable_adjacent)

        # voiced: Requires AXCL + webcam + Whisper models
        webcam_available, _ = has_driver_webcam()
        whisper_available, _ = has_whisper_model()
        enable_voice = axcl_available and webcam_available and whisper_available
        params.put_bool("VoiceCommandsAvailable", enable_voice)
    else:
        # TIER 1: Disable all AXCL-dependent features
        params.put_bool("AdjacentLaneMonitoringAvailable", False)
        params.put_bool("VoiceCommandsAvailable", False)
```

### Manager Process Launching (system/manager/manager.py)

```python
# Always launch (Tier 1 base features)
managed_processes = {
    "modeld": modeld,
    "stereod": stereod,
    "controlsd": controlsd,
    "plannerd": plannerd,
}

# Conditional launch (Tier 2 features)
if params.get_bool("AdjacentLaneMonitoringAvailable"):
    managed_processes["leftd"] = leftd
    managed_processes["rightd"] = rightd

if params.get_bool("VoiceCommandsAvailable"):
    managed_processes["voiced"] = voiced
```

---

## Hardware Requirements by Feature

| Feature | AXCL | CSI Cameras | USB Cameras | Webcam | Models | CPU Cores |
|---------|------|-------------|-------------|--------|--------|-----------|
| **modeld** | ❌ No | ✅ Road | ❌ No | ❌ No | vision.rknn | Big (A76) |
| **stereod** | ❌ No | ✅ Stereo | ❌ No | ❌ No | yolo.rknn, seg.rknn | Big (A76) |
| **leftd** | ✅ **YES** | ❌ No | ✅ Left | ❌ No | yolo.axmodel | Little (A55) |
| **rightd** | ✅ **YES** | ❌ No | ✅ Right | ❌ No | yolo.axmodel | Little (A55) |
| **voiced** | ✅ **YES** | ❌ No | ❌ No | ✅ Yes | whisper.axmodel, wake.ppn | Little (A55) |

---

## Model Files Required

### Tier 1 Models (Always Required)

```
/data/models/
├── driving_vision.rknn          # modeld (vision model)
├── driving_policy.rknn          # modeld (policy model)
├── yolov8n_rk3588.rknn         # stereod (vehicle detection)
└── pp_liteseg_rk3588.rknn      # stereod (road segmentation)
```

### Tier 2 Models (AXCL Required)

```
/data/models/
├── yolov8s_adjacent.axmodel     # leftd/rightd (adjacent lane YOLO)
├── depth_anything_ax650n.axmodel # leftd/rightd (depth estimation)
├── whisper_tiny_ax650n.axmodel  # voiced (speech-to-text)
└── hello_pilot.ppn              # voiced (wake word detection)
```

---

## Platform Allocation Updates

### inference_allocation.py

```python
class RK3588InferenceAllocator:
    ALLOCATION_MAP = {
        # Always enabled (Tier 1)
        "vision_model": AllocationStrategy(
            backend=Backend.RKNN,
            device="main_npu",
            cores="0,1",
        ),
        "policy_model": AllocationStrategy(
            backend=Backend.RKNN,
            device="main_npu",
            cores="2",
        ),
        "stereo_yolo": AllocationStrategy(
            backend=Backend.RKNN,
            device="main_npu",
            cores="0,1",
        ),
        "stereo_seg": AllocationStrategy(
            backend=Backend.RKNN,
            device="main_npu",
            cores="2",
        ),

        # AXCL-dependent (Tier 2)
        # These are only loaded if HasAXM1Accelerator=True
        "adjacent_yolo": AllocationStrategy(
            backend=Backend.AXCL,
            device="pcie_axcl",
            cores=None,
        ),
        "adjacent_depth": AllocationStrategy(
            backend=Backend.AXCL,
            device="pcie_axcl",
            cores=None,
        ),
        "whisper_tiny": AllocationStrategy(
            backend=Backend.AXCL,
            device="pcie_axcl",
            cores=None,
        ),
    }
```

---

## Expected Behavior

### On System Startup (Tier 1 - No AXCL)

```
Hardware Capabilities Detection
============================================================
AXCL Accelerator: ❌ Not detected
Adjacent Lane Cameras: Skipped (AXCL not available)
Driver Webcam: Skipped (AXCL not available)
YOLO Models: Skipped (AXCL not available)
Whisper Models: Skipped (AXCL not available)
------------------------------------------------------------
✅ Base ADAS: ENABLED (modeld, stereod, controlsd)
⚠️  Adjacent Lane Monitoring: DISABLED (missing: AXCL)
⚠️  Voice Commands: DISABLED (missing: AXCL)
============================================================

Launching processes:
✅ modeld (RK3588 NPU)
✅ stereod (RK3588 NPU)
✅ controlsd
✅ plannerd
```

### On System Startup (Tier 2 - With AXCL)

```
Hardware Capabilities Detection
============================================================
AXCL Accelerator: ✅ Healthy (AX650N PCIe, 3.0 TOPS)
Adjacent Lane Cameras: ✅ Left (/dev/video2), Right (/dev/video3)
Driver Webcam: ✅ Driver webcam detected (/dev/video4)
YOLO Models: ✅ yolov8s_adjacent.axmodel
Whisper Models: ✅ whisper_tiny_ax650n.axmodel, hello_pilot.ppn
------------------------------------------------------------
✅ Base ADAS: ENABLED (modeld, stereod, controlsd)
✅ Adjacent Lane Monitoring: ENABLED (leftd, rightd on AXCL)
✅ Voice Commands: ENABLED (voiced on AXCL)
============================================================

Launching processes:
✅ modeld (RK3588 NPU)
✅ stereod (RK3588 NPU)
✅ leftd (AXCL PCIe)
✅ rightd (AXCL PCIe)
✅ voiced (AXCL PCIe + little core)
✅ controlsd
✅ plannerd
```

---

## Budget Allocation Summary

### Tier 1 (RK3588 Only)

| Resource | Allocation | Usage |
|----------|------------|-------|
| **Main NPU** | 6.0 TOPS | 100% (modeld + stereod) |
| **AXCL PCIe** | N/A | Not present |
| **Big Cores (A76)** | 4 cores | controlsd, modeld coordination, UI |
| **Little Cores (A55)** | 4 cores | loggerd, boardd, locationd |

### Tier 2 (RK3588 + AXCL)

| Resource | Allocation | Usage |
|----------|------------|-------|
| **Main NPU** | 6.0 TOPS | 100% (modeld + stereod) |
| **AXCL PCIe** | 3.0 TOPS | 100% (leftd + rightd + voiced) |
| **Big Cores (A76)** | 4 cores | controlsd, modeld coordination, UI |
| **Little Cores (A55)** | 4 cores | loggerd, boardd, locationd, **voiced** |

**Key Insight**: AXCL enables 3 additional features without impacting base ADAS!

---

## Conclusion

**AXCL-Dependent Features**:
1. ✅ **leftd** (adjacent lane left) - disabled without AXCL
2. ✅ **rightd** (adjacent lane right) - disabled without AXCL
3. ✅ **voiced** (voice commands) - disabled without AXCL

**Hardware Tier System**:
- **Tier 1 (Base)**: RK3588 only - core ADAS functionality
- **Tier 2 (Full)**: RK3588 + AXCL - advanced features

**No Code Changes Needed**:
- Platform allocator only loads AXCL models if accelerator present
- Manager only launches daemons if `*Available` params are True
- Graceful degradation: system works perfectly without AXCL

**Perfect for**:
- Budget builds: Tier 1 (skip AXCL PCIe card)
- Full builds: Tier 2 (add AXCL for ~$100)
