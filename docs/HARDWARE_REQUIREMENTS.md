# EnhancedPilot Hardware Requirements and Capabilities

**Date**: 2025-10-24
**Platform**: RK3588 (LubanCat-4 / similar boards)
**Philosophy**: Core ADAS functions always enabled, luxury features require accelerators

---

## Core Hardware (Required for All Features)

### RK3588 SoC Capabilities

| Component | Specification | Usage |
|-----------|---------------|-------|
| **CPU** | 4× A55 (1.8GHz) + 4× A76 (2.4GHz) | ADAS processing |
| **NPU** | 3× 2 TOPS = **6 TOPS total @ INT8** | **modeld ONLY** (vision + policy) |
| **RGA** | Hardware image resize/format | All camera preprocessing |
| **VPU** | H.265 encode/decode | Video recording |
| **Memory** | 4-16GB LPDDR4X | System operation |

**Critical Constraint**: **RK3588 NPU (6 TOPS) is NOT ENOUGH for additional YOLO models**

### NPU Allocation Strategy

```
RK3588 NPU (6 TOPS total):
├─ Vision Network: ~10 TOPS (road scene understanding)
├─ Policy Network: ~6 TOPS (driving decisions)
└─ Margin: ~2 TOPS (thermal/performance buffer)
───────────────────────────────────────────────
Total: 6 TOPS (100% utilized by modeld)
```

**Consequence**: **No capacity left for blind-spot detection, driver monitoring, or other YOLO models**

---

## Feature Classification

### Tier 1: Core ADAS (Always Enabled)

**Hardware Required**: RK3588 SoC only (no accelerators needed)

| Feature | Implementation | NPU Usage |
|---------|----------------|-----------|
| **Adaptive Cruise Control** | modeld vision → controlsd | RK3588 NPU |
| **Lane Keeping** | modeld vision → controlsd | RK3588 NPU |
| **Forward Collision Warning** | modeld vision → radard fusion | RK3588 NPU |
| **Path Planning** | plannerd (CPU Kalman filter) | CPU only |
| **Vehicle Control** | controlsd (PID loops) | CPU only |
| **CAN Communication** | card | CPU only |
| **State Machine** | selfdrived | CPU only |

**Status**: ✅ **Always Functional** (no dependencies on accelerators)

---

### Tier 2: Luxury Features (Requires AX-M1)

**Hardware Required**: Radxa AICore AX-M1 (AX650N, 18 TOPS INT8) on PCIe 2.0_2

#### 2.1 Blind-Spot Monitoring

**Processes**: leftd, rightd
**Hardware**:
- 2× USB cameras (IMX415 or similar, 1280×720 @ 20fps)
- AX-M1 for YOLO inference

**NPU Requirements**:
- leftd: YOLOv8n-seg @ 640×640 ≈ 1.0 TOPS + DepthAnythingV2 ≈ 1.5 TOPS
- rightd: identical workload ≈ 2.5 TOPS
- **Total: ~5 TOPS** (requires AX-M1, **cannot run on RK3588**)

**Functionality**:
- Real-time blind-spot vehicle detection
- Lane change safety warnings
- Rear cross-traffic alerts
- Integration with auto-lane-change

**Status**: ⚠️ **Disabled if AX-M1 not present**

#### 2.2 Driver Monitoring

**Processes**: webcamd, driverd
**Hardware**:
- 1× USB webcam (driver-facing, 1280×720 @ 20fps)
- AX-M1 for YOLO inference

**NPU Requirements**:
- Driver face/distraction detection: YOLO-scale AXCL model ≈ 1-2 TOPS

**Functionality**:
- Driver attention monitoring
- Distraction detection (phone, looking away)
- Drowsiness detection
- Disengagement warnings

**Status**: ⚠️ **Disabled if AX-M1 not present**

#### 2.3 Voice Commands

**Processes**: voiced
**Hardware**:
- USB webcam microphone input
- CPU-only processing (SenseVoice on A76 cores)

**NPU Requirements**: None (CPU-based voice recognition)

**Functionality**:
- "Hello Pilot" wake word
- Voice command recognition
- Hands-free control

**Status**: ⚠️ **Disabled if webcamd not present** (depends on USB webcam)

---

## Hardware Detection and Capability Management

### System Capabilities Interface

**File**: `system/hardware/capabilities.py` (new)

```python
import os
from pathlib import Path
from typing import Tuple
from openpilot.common.params import Params

class HardwareCapabilities:
    """Detect and manage hardware capabilities."""

    @staticmethod
    def has_ax_m1_accelerator() -> Tuple[bool, str]:
        """Check if AX-M1 PCIe accelerator is present and healthy.

        Returns:
            (available, status_message)
        """
        # Import here to avoid circular dependency
        try:
            from openpilot.common.axcl_runtime import AXCLHealthMonitor
            return AXCLHealthMonitor.is_healthy()
        except ImportError:
            return False, "AXCL runtime module not available"
        except Exception as e:
            return False, f"Health check failed: {e}"

    @staticmethod
    def has_usb_blind_spot_cameras() -> Tuple[bool, str]:
        """Check if USB blind-spot cameras are connected.

        Returns:
            (available, status_message)
        """
        # Check rear-left camera
        left_cam = Path(os.getenv("REAR_LEFT_CAMERA", "/dev/video2"))
        if not left_cam.exists():
            return False, f"Left camera not found: {left_cam}"

        # Check rear-right camera
        right_cam = Path(os.getenv("REAR_RIGHT_CAMERA", "/dev/video3"))
        if not right_cam.exists():
            return False, f"Right camera not found: {right_cam}"

        return True, "✅ USB blind-spot cameras detected"

    @staticmethod
    def has_driver_webcam() -> Tuple[bool, str]:
        """Check if driver-facing webcam is connected.

        Returns:
            (available, status_message)
        """
        webcam = Path(os.getenv("WEBCAM_DRIVER_DEVICE", "/dev/video4"))
        if not webcam.exists():
            return False, f"Webcam not found: {webcam}"

        return True, "✅ Driver webcam detected"

    @staticmethod
    def update_capabilities(params: Params) -> None:
        """Update Params with current hardware capabilities.

        This is called at system startup by manager.py to detect
        available hardware and enable/disable features.
        """
        print("\n" + "="*60)
        print("Hardware Capabilities Detection")
        print("="*60)

        # Check AX-M1 accelerator
        ax_m1_avail, ax_m1_status = HardwareCapabilities.has_ax_m1_accelerator()
        params.put_bool("HasAXM1Accelerator", ax_m1_avail)
        print(f"AX-M1 Accelerator: {ax_m1_status}")

        # Check USB cameras
        blindspot_cams_avail, blindspot_status = HardwareCapabilities.has_usb_blind_spot_cameras()
        params.put_bool("HasBlindSpotCameras", blindspot_cams_avail)
        print(f"Blind-Spot Cameras: {blindspot_status}")

        # Check driver webcam
        webcam_avail, webcam_status = HardwareCapabilities.has_driver_webcam()
        params.put_bool("HasDriverWebcam", webcam_avail)
        print(f"Driver Webcam: {webcam_status}")

        # Check YOLO models
        if ax_m1_avail:
            models_avail, models_status = HardwareCapabilities.has_yolo_models_for_ax_m1()
            params.put_bool("HasYOLOModels", models_avail)
            print(f"YOLO Models: {models_status}")
        else:
            params.put_bool("HasYOLOModels", False)
            print("YOLO Models: Skipped (AX-M1 not available)")

        print("-"*60)

        # Determine feature availability (requires BOTH hardware AND models)
        #
        # Blind-spot monitoring: AX-M1 + USB cameras + models
        enable_blindspot = ax_m1_avail and blindspot_cams_avail and models_avail
        params.put_bool("BlindSpotMonitoringAvailable", enable_blindspot)

        if enable_blindspot:
            print("✅ Blind-Spot Monitoring: ENABLED")
        else:
            missing = []
            if not ax_m1_avail:
                missing.append("AX-M1")
            if not blindspot_cams_avail:
                missing.append("USB cameras")
            if ax_m1_avail and not models_avail:
                missing.append("YOLO models")
            print(f"⚠️  Blind-Spot Monitoring: DISABLED (missing: {', '.join(missing)})")

        # Driver monitoring: AX-M1 + webcam + models
        enable_dm = ax_m1_avail and webcam_avail and models_avail
        params.put_bool("DriverMonitoringAvailable", enable_dm)

        if enable_dm:
            print("✅ Driver Monitoring: ENABLED")
        else:
            missing = []
            if not ax_m1_avail:
                missing.append("AX-M1")
            if not webcam_avail:
                missing.append("webcam")
            if ax_m1_avail and not models_avail:
                missing.append("YOLO models")
            print(f"⚠️  Driver Monitoring: DISABLED (missing: {', '.join(missing)})")

        # Voice commands: Webcam only (CPU processing)
        enable_voice = webcam_avail
        params.put_bool("VoiceCommandsAvailable", enable_voice)

        if enable_voice:
            print("✅ Voice Commands: ENABLED (CPU processing)")
        else:
            print("⚠️  Voice Commands: DISABLED (webcam required)")

        print("="*60 + "\n")
```

### Process Manager Integration

**File**: `system/manager/process_config.py` (update conditional logic)

```python
# Current (simple check):
PythonProcess("webcamd", "selfdrive.webcamd.webcamd", only_onroad, enabled=WEBCAM)

# Proposed (capability-aware):
def has_ax_m1_and_webcam(started: bool, params: Params, CP: car.CarParams) -> bool:
    """Enable webcamd only if AX-M1 and webcam present."""
    return (started and
            params.get_bool("HasAXM1Accelerator") and
            params.get_bool("HasDriverWebcam"))

def has_ax_m1_and_blindspot_cams(started: bool, params: Params, CP: car.CarParams) -> bool:
    """Enable leftd/rightd only if AX-M1 and USB cameras present."""
    return (started and
            params.get_bool("HasAXM1Accelerator") and
            params.get_bool("HasBlindSpotCameras"))

procs = [
    # Core ADAS (always enabled on RK3588)
    PythonProcess("modeld", "selfdrive.modeld.modeld", only_onroad),
    PythonProcess("controlsd", "selfdrive.controls.controlsd", and_(not_joystick, iscar)),
    PythonProcess("plannerd", "selfdrive.controls.plannerd", not_long_maneuver),
    PythonProcess("radard", "selfdrive.controls.radard", only_onroad),
    # ... etc

    # Luxury features (require AX-M1)
    PythonProcess("leftd", "selfdrive.leftd", has_ax_m1_and_blindspot_cams),
    PythonProcess("rightd", "selfdrive.rightd", has_ax_m1_and_blindspot_cams),
    PythonProcess("webcamd", "selfdrive.webcamd.webcamd", has_ax_m1_and_webcam),
    PythonProcess("driverd", "selfdrive.driverd.driverd", has_ax_m1_and_webcam),
    PythonProcess("voiced", "selfdrive.voiced.voiced", has_driver_webcam),  # CPU-only, just needs webcam
]
```

---

## System Initialization Flow

### Startup Sequence (manager.py)

```python
from openpilot.system.hardware.capabilities import HardwareCapabilities

def main():
    params = Params()

    # Step 1: Detect hardware capabilities
    HardwareCapabilities.update_capabilities(params)

    # Step 2: Start core ADAS processes (always enabled)
    start_process("modeld")
    start_process("controlsd")
    start_process("plannerd")
    # ... etc

    # Step 3: Start luxury features (conditional)
    if params.get_bool("BlindSpotMonitoringAvailable"):
        start_process("leftd")
        start_process("rightd")
    else:
        print("⚠️ Blind-spot monitoring not available (missing AX-M1 or cameras)")

    if params.get_bool("DriverMonitoringAvailable"):
        start_process("webcamd")
        start_process("driverd")
    else:
        print("⚠️ Driver monitoring not available (missing AX-M1 or webcam)")

    if params.get_bool("VoiceCommandsAvailable"):
        start_process("voiced")
```

---

## User-Facing Feature Flags

### UI Integration

**File**: `selfdrive/ui/qt/offroad/settings.py` (feature availability display)

```python
# Settings panel shows hardware-dependent features

if params.get_bool("HasAXM1Accelerator"):
    status_text = "✅ AX-M1 Accelerator: Available"

    if params.get_bool("BlindSpotMonitoringAvailable"):
        settings_panel.add("Blind-Spot Monitoring", toggle=True)
    else:
        settings_panel.add("Blind-Spot Monitoring", "⚠️ USB cameras not detected")

    if params.get_bool("DriverMonitoringAvailable"):
        settings_panel.add("Driver Monitoring", toggle=True)
    else:
        settings_panel.add("Driver Monitoring", "⚠️ Webcam not detected")
else:
    status_text = "❌ AX-M1 Accelerator: Not Available"
    settings_panel.add("Blind-Spot Monitoring", "Requires AX-M1 accelerator")
    settings_panel.add("Driver Monitoring", "Requires AX-M1 accelerator")
    settings_panel.add_info("💡 Install Radxa AICore AX-M1 on PCIe 2.0_2 to enable luxury features")
```

---

## Feature Dependency Matrix

| Feature | RK3588 NPU | AX-M1 (PCIe) | USB Cameras | Driver Webcam | Status if Missing |
|---------|------------|--------------|-------------|---------------|-------------------|
| **Adaptive Cruise** | ✅ Required | - | - | - | ❌ System inoperable |
| **Lane Keeping** | ✅ Required | - | - | - | ❌ System inoperable |
| **FCW** | ✅ Required | - | - | - | ❌ System inoperable |
| **Path Planning** | ✅ Required | - | - | - | ❌ System inoperable |
| **Blind-Spot Monitor** | - | ✅ Required | ✅ Required | - | ⚠️ Feature disabled |
| **Driver Monitor** | - | ✅ Required | - | ✅ Required | ⚠️ Feature disabled |
| **Voice Commands** | - | - | - | ✅ Required | ⚠️ Feature disabled |
| **Auto Lane Change** | ✅ Required | ⚠️ Recommended* | ⚠️ Recommended* | - | ⚠️ Reduced safety** |

*Auto lane change works without blind-spot monitoring, but less safe
**System will warn user if changing lanes without blind-spot check

---

## Hardware Purchasing Guide

### Minimum Configuration (Core ADAS Only)

**Cost**: ~$200-300
- RK3588 board (LubanCat-4 or similar)
- 1× IMX415 camera (main road camera)
- Power supply, enclosure, cables

**Features Enabled**:
- ✅ Adaptive Cruise Control
- ✅ Lane Keeping Assist
- ✅ Forward Collision Warning
- ✅ Basic Auto Lane Change (without blind-spot check)

**Limitations**:
- ❌ No blind-spot monitoring
- ❌ No driver monitoring
- ❌ No voice commands

---

### Recommended Configuration (Full Features)

**Cost**: ~$450-550 (+$150-250 for accelerator + cameras)
- RK3588 board (LubanCat-4 or similar)
- 1× IMX415 camera (main road camera)
- **Radxa AICore AX-M1** (PCIe 2.0, M.2 2280) ~$100-150
- **2× USB cameras** (blind-spot, 1280×720) ~$40-80
- **1× USB webcam** (driver-facing, 1280×720) ~$20-30
- Power supply, enclosure, cables

**Features Enabled**:
- ✅ All Core ADAS features
- ✅ Blind-spot monitoring (leftd + rightd)
- ✅ Driver attention monitoring
- ✅ Voice commands
- ✅ Safe auto lane change (with blind-spot check)

---

### Future: Premium Configuration (with Hailo-8)

**Cost**: ~$650-800 (+$200-250 for Hailo-8)
- All recommended configuration above
- **Hailo-8 AI Accelerator** (PCIe 3.0 ×4, 26 TOPS) ~$200-250

**Additional Capacity**:
- 56 TOPS total (6 RK3588 + 24 AX-M1 + 26 Hailo-8)
- Room for future models (traffic sign recognition, pedestrian prediction, etc.)

---

## Summary: No Graceful Degradation

**Design Philosophy**: **All or nothing for luxury features**

| Component | Strategy | Rationale |
|-----------|----------|-----------|
| **Core ADAS** | Always enabled (RK3588 only) | Safety-critical, must work |
| **Blind-spot** | Enabled only if AX-M1 present | RK3588 NPU has no capacity |
| **Driver monitor** | Enabled only if AX-M1 present | RK3588 NPU has no capacity |
| **Voice commands** | Enabled only if webcam present | CPU-only, no NPU needed |

**No RK3588 fallback** for YOLO models - 6 TOPS is fully allocated to modeld.

**Clear User Communication**:
- Settings UI shows which features are disabled and why
- Installation guide clarifies hardware requirements
- System logs explain missing capabilities at startup

---

**Status**: 📋 Design Complete - AX-M1 is **mandatory** for luxury features
**Next**: Implement `HardwareCapabilities` class and conditional process enablement
