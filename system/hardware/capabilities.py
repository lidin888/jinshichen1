#!/usr/bin/env python3
"""Hardware capabilities detection and management for EnhancedPilot.

Detects available accelerators (AX-M1, Hailo-8) and USB devices,
then enables/disables features accordingly.

Core ADAS (always enabled):
- modeld, controlsd, plannerd, radard → RK3588 NPU (6 TOPS)

Luxury features (require AX-M1):
- leftd, rightd → Blind-spot monitoring
- webcamd, monitoringd → Driver monitoring
- monitoringd → Driver monitoring (camera-only, needs webcam)
"""

import os
import subprocess
from pathlib import Path
from typing import Dict, Tuple
from openpilot.common.params import Params


class HardwareCapabilities:
    """Detect and manage hardware capabilities."""

    @staticmethod
    def _resolve_device_path(raw_path: str) -> Path:
        """Expand ~, directories, or globs to a concrete device path."""
        base = Path(os.path.expanduser(raw_path))
        if "*" in raw_path:
          matches = sorted(base.parent.glob(base.name))
          if matches:
            return matches[0]
        if base.is_dir():
          matches = sorted(base.glob("*video*"))
          if matches:
            return matches[0]
        return base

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
        if os.getenv("USE_RADAR_BLINDSPOT", "1") != "0":
          return True, "✅ Radar-based blind spot (no rear cameras required)"

        params = Params()
        side_radar_enabled = params.get_bool("EPSideRadarEnabled")
        if side_radar_enabled:
          return True, "✅ Side radar enabled (camera optional)"

        left_param = params.get("EPLeftCameraDevicePath", return_default=True)
        right_param = params.get("EPRightCameraDevicePath", return_default=True)
        # Check rear-left camera
        left_raw = os.getenv("FRONT_LEFT_CAMERA", os.getenv("REAR_LEFT_CAMERA", left_param or "/dev/video2"))
        left_cam = HardwareCapabilities._resolve_device_path(left_raw)
        if not left_cam.exists():
            return False, f"Left camera not found: {left_cam}"

        # Check rear-right camera
        right_raw = os.getenv("FRONT_RIGHT_CAMERA", os.getenv("REAR_RIGHT_CAMERA", right_param or "/dev/video3"))
        right_cam = HardwareCapabilities._resolve_device_path(right_raw)
        if not right_cam.exists():
            return False, f"Right camera not found: {right_cam}"

        return True, "✅ USB blind-spot cameras detected"

    @staticmethod
    def has_driver_webcam() -> Tuple[bool, str]:
        """Check if driver-facing webcam is connected.

        Returns:
            (available, status_message)
        """
        params = Params()
        webcam_param = params.get("EPWebcamDevice", return_default=True)
        webcam_raw = os.getenv("WEBCAM_DRIVER_DEVICE", webcam_param or "/dev/video4")
        webcam = HardwareCapabilities._resolve_device_path(webcam_raw)
        if not webcam.exists():
            return False, f"Webcam not found: {webcam}"

        return True, "✅ Driver webcam detected"

    @staticmethod
    def has_yolo_models_for_ax_m1() -> Tuple[bool, str]:
        """Check if YOLO .axmodel files are present.

        Returns:
            (available, status_message)
        """
        # Check blind-spot model
        blindspot_model = Path(os.getenv("SIDE_YOLO_MODEL", "/data/models/yolov8s_blindspot.axmodel"))
        if not blindspot_model.exists():
            return False, f"Blind-spot model not found: {blindspot_model}"

        # Driver monitoring model (optional, may not exist yet)
        driver_model = Path(os.getenv("DRIVER_YOLO_MODEL", "/data/models/yolov8n_driver.axmodel"))
        # Don't fail if driver model missing, just note it

        return True, f"✅ YOLO models found: {blindspot_model.name}"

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
        models_avail = False
        models_status = "Skipped (AX-M1 not available)"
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

        # Store detailed status for UI
        status_dict = {
            "ax_m1": ax_m1_status,
            "blindspot_cams": blindspot_status,
            "webcam": webcam_status,
            "models": models_status if ax_m1_avail else "N/A",
            "blindspot_enabled": enable_blindspot,
            "driver_monitoring_enabled": enable_dm,
            "voice_enabled": enable_voice,
        }
        params.put("HardwareCapabilitiesStatus", str(status_dict))

    @staticmethod
    def get_npu_allocation() -> Dict[str, float]:
        """Get NPU TOPS allocation across devices.

        Returns:
            Dict with NPU allocation per device
        """
        allocation = {
            "rk3588_npu": {
                "total_tops": 6.0,  # 3 cores × 2 TOPS each
                "allocated": {
                    "modeld": 6.0,  # All 6 TOPS for main vision + policy
                },
                "available": 0.0,  # No capacity left
            }
        }

        # Check if AX-M1 present
        from openpilot.common.params import Params
        params = Params()

        if params.get_bool("HasAXM1Accelerator"):
            allocation["ax_m1"] = {
                "total_tops": 24.0,
                "allocated": {},
                "available": 24.0,
            }

            # Allocate if features enabled
            if params.get_bool("BlindSpotMonitoringAvailable"):
                allocation["ax_m1"]["allocated"]["leftd"] = 10.0  # YOLOv8s
                allocation["ax_m1"]["allocated"]["rightd"] = 10.0  # YOLOv8s
                allocation["ax_m1"]["available"] -= 20.0

            if params.get_bool("DriverMonitoringAvailable"):
                allocation["ax_m1"]["allocated"]["driverd"] = 4.0  # YOLOv8n
                allocation["ax_m1"]["available"] -= 4.0

        return allocation

    @staticmethod
    def print_npu_allocation() -> None:
        """Print NPU allocation summary."""
        allocation = HardwareCapabilities.get_npu_allocation()

        print("\n" + "="*60)
        print("NPU Allocation")
        print("="*60)

        # RK3588 NPU
        rk3588 = allocation["rk3588_npu"]
        print(f"RK3588 NPU: {rk3588['total_tops']:.1f} TOPS total")
        for proc, tops in rk3588["allocated"].items():
            print(f"  - {proc}: {tops:.1f} TOPS")
        print(f"  Available: {rk3588['available']:.1f} TOPS")

        # AX-M1 (if present)
        if "ax_m1" in allocation:
            print()
            ax_m1 = allocation["ax_m1"]
            print(f"AX-M1 PCIe: {ax_m1['total_tops']:.1f} TOPS total")
            if ax_m1["allocated"]:
                for proc, tops in ax_m1["allocated"].items():
                    print(f"  - {proc}: {tops:.1f} TOPS")
            else:
                print("  (No processes allocated)")
            print(f"  Available: {ax_m1['available']:.1f} TOPS")

        print("="*60 + "\n")
