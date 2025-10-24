#!/usr/bin/env python3
"""AXCL Runtime wrapper for AX-M1 PCIe accelerator.

Provides Python interface to AXERA AX8850 NPU via libaxcl.so from
the AXCL driver .deb package.

Installation:
    sudo dpkg -i axcl-driver-arm64_3.6.5.deb

Dependencies:
    - /usr/lib/libaxcl.so (from AXCL driver package)
    - /dev/axera0 (PCIe device)
    - axcl-smi tool (for health monitoring)

Usage:
    runtime = AXCLRuntime(device_id=0)
    runtime.init()

    engine = runtime.load_model("/path/to/model.axmodel")
    output = engine.infer(input_array)

    runtime.cleanup()
"""

import ctypes
import os
import subprocess
from pathlib import Path
from typing import Optional, List, Tuple
import numpy as np

# AXCL error codes (from AXCL SDK documentation)
AXCL_SUCCESS = 0
AXCL_ERR_INIT_FAILED = -1
AXCL_ERR_DEVICE_NOT_FOUND = -2
AXCL_ERR_LOAD_MODEL_FAILED = -3
AXCL_ERR_INFERENCE_FAILED = -4
AXCL_ERR_OUT_OF_MEMORY = -5

# AXCL memory types
AXCL_MEM_MALLOC_NORMAL = 0
AXCL_MEM_MALLOC_CACHED = 1

# AXCL NPU core masks (for multi-core inference)
AXCL_NPU_CORE_0 = 1
AXCL_NPU_CORE_1 = 2
AXCL_NPU_CORE_2 = 4
AXCL_NPU_CORE_ALL = 7  # 0b111


class AXCLMemory:
    """AXCL device memory handle."""

    def __init__(self, ptr: int, size: int, device_id: int):
        self.ptr = ptr
        self.size = size
        self.device_id = device_id
        self.freed = False


class AXCLEngine:
    """AXCL inference engine for a loaded model."""

    def __init__(self, handle: int, lib: ctypes.CDLL, device_id: int):
        self.handle = handle
        self.lib = lib
        self.device_id = device_id
        self.destroyed = False

    def set_input(self, index: int, data: np.ndarray) -> None:
        """Set input tensor data.

        Args:
            index: Input tensor index (0 for single input)
            data: Numpy array (contiguous, uint8 or float32)
        """
        if self.destroyed:
            raise RuntimeError("Engine already destroyed")

        # Ensure contiguous array
        data = np.ascontiguousarray(data)

        # Get pointer and size
        data_ptr = data.ctypes.data_as(ctypes.c_void_p)
        data_size = data.nbytes

        # Call AXCL API: axcl_engine_set_input
        ret = self.lib.axcl_engine_set_input(
            self.handle,
            ctypes.c_int(index),
            data_ptr,
            ctypes.c_size_t(data_size)
        )

        if ret != AXCL_SUCCESS:
            raise RuntimeError(f"Failed to set input {index}: error code {ret}")

    def run(self) -> None:
        """Execute inference on NPU."""
        if self.destroyed:
            raise RuntimeError("Engine already destroyed")

        # Call AXCL API: axcl_engine_run
        ret = self.lib.axcl_engine_run(self.handle)

        if ret != AXCL_SUCCESS:
            raise RuntimeError(f"Inference failed: error code {ret}")

    def get_output(self, index: int) -> np.ndarray:
        """Get output tensor data.

        Args:
            index: Output tensor index (0 for single output)

        Returns:
            Numpy array with output data
        """
        if self.destroyed:
            raise RuntimeError("Engine already destroyed")

        # Prepare pointers for output
        output_ptr = ctypes.c_void_p()
        output_size = ctypes.c_size_t()

        # Call AXCL API: axcl_engine_get_output
        ret = self.lib.axcl_engine_get_output(
            self.handle,
            ctypes.c_int(index),
            ctypes.byref(output_ptr),
            ctypes.byref(output_size)
        )

        if ret != AXCL_SUCCESS:
            raise RuntimeError(f"Failed to get output {index}: error code {ret}")

        # Convert to numpy array (assume float32)
        output = np.ctypeslib.as_array(
            ctypes.cast(output_ptr, ctypes.POINTER(ctypes.c_float)),
            shape=(output_size.value // 4,)  # Divide by sizeof(float)
        )

        # Copy to avoid memory issues (AXCL might reuse buffer)
        return output.copy()

    def infer(self, input_array: np.ndarray) -> np.ndarray:
        """Convenience method: set input, run, get output.

        Args:
            input_array: Input numpy array

        Returns:
            Output numpy array
        """
        self.set_input(0, input_array)
        self.run()
        return self.get_output(0)

    def destroy(self) -> None:
        """Destroy engine and release resources."""
        if not self.destroyed:
            self.lib.axcl_engine_destroy(self.handle)
            self.destroyed = True

    def __del__(self):
        """Destructor."""
        self.destroy()


class AXCLRuntime:
    """AXCL runtime for AX-M1 PCIe accelerator."""

    def __init__(self, device_id: int = 0):
        """Initialize AXCL runtime.

        Args:
            device_id: PCIe device ID (0 for first AX-M1, 1 for second, etc.)
        """
        self.device_id = device_id
        self.lib: Optional[ctypes.CDLL] = None
        self.initialized = False

        # Check prerequisites
        self._check_prerequisites()

        # Load library
        self._load_library()

    def _check_prerequisites(self) -> None:
        """Check if AXCL driver and hardware are available."""
        # Check device file
        device_path = f"/dev/axera{self.device_id}"
        if not Path(device_path).exists():
            raise RuntimeError(
                f"AX-M1 device not found: {device_path}\n"
                f"Check PCIe connection and driver installation:\n"
                f"  sudo dpkg -i axcl-driver-arm64_*.deb\n"
                f"  sudo modprobe axcl"
            )

        # Check library
        lib_path = "/usr/lib/libaxcl.so"
        if not Path(lib_path).exists():
            raise RuntimeError(
                f"AXCL library not found: {lib_path}\n"
                f"Install AXCL driver package:\n"
                f"  sudo dpkg -i axcl-driver-arm64_*.deb"
            )

        # Check axcl-smi tool (for health monitoring)
        if not Path("/usr/bin/axcl-smi").exists():
            print("⚠️ axcl-smi tool not found (optional, for monitoring)")

    def _load_library(self) -> None:
        """Load libaxcl.so shared library."""
        try:
            self.lib = ctypes.CDLL("/usr/lib/libaxcl.so")
        except OSError as e:
            raise RuntimeError(f"Failed to load libaxcl.so: {e}")

        # Define function signatures (based on AXCL SDK docs)

        # int axcl_init(int device_id)
        self.lib.axcl_init.argtypes = [ctypes.c_int]
        self.lib.axcl_init.restype = ctypes.c_int

        # int axcl_finalize(int device_id)
        self.lib.axcl_finalize.argtypes = [ctypes.c_int]
        self.lib.axcl_finalize.restype = ctypes.c_int

        # engine_handle_t axcl_engine_create(const char* model_path)
        self.lib.axcl_engine_create.argtypes = [ctypes.c_char_p]
        self.lib.axcl_engine_create.restype = ctypes.c_void_p

        # int axcl_engine_load_model(engine_handle_t engine)
        self.lib.axcl_engine_load_model.argtypes = [ctypes.c_void_p]
        self.lib.axcl_engine_load_model.restype = ctypes.c_int

        # int axcl_engine_set_input(engine_handle_t, int index, void* data, size_t size)
        self.lib.axcl_engine_set_input.argtypes = [
            ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_size_t
        ]
        self.lib.axcl_engine_set_input.restype = ctypes.c_int

        # int axcl_engine_run(engine_handle_t engine)
        self.lib.axcl_engine_run.argtypes = [ctypes.c_void_p]
        self.lib.axcl_engine_run.restype = ctypes.c_int

        # int axcl_engine_get_output(engine_handle_t, int index, void** data, size_t* size)
        self.lib.axcl_engine_get_output.argtypes = [
            ctypes.c_void_p, ctypes.c_int,
            ctypes.POINTER(ctypes.c_void_p),
            ctypes.POINTER(ctypes.c_size_t)
        ]
        self.lib.axcl_engine_get_output.restype = ctypes.c_int

        # int axcl_engine_destroy(engine_handle_t engine)
        self.lib.axcl_engine_destroy.argtypes = [ctypes.c_void_p]
        self.lib.axcl_engine_destroy.restype = ctypes.c_int

    def init(self) -> None:
        """Initialize AXCL device."""
        if self.initialized:
            return

        ret = self.lib.axcl_init(self.device_id)

        if ret != AXCL_SUCCESS:
            raise RuntimeError(
                f"Failed to initialize AXCL device {self.device_id}: error {ret}\n"
                f"Check PCIe connection and driver status:\n"
                f"  lspci | grep -i axera\n"
                f"  axcl-smi info"
            )

        self.initialized = True
        print(f"✅ AXCL runtime initialized: device {self.device_id}")

    def load_model(self, model_path: str) -> AXCLEngine:
        """Load .axmodel file and create inference engine.

        Args:
            model_path: Path to .axmodel file (converted via Pulsar2)

        Returns:
            AXCLEngine instance for inference
        """
        if not self.initialized:
            raise RuntimeError("Runtime not initialized. Call init() first.")

        # Check model file exists
        if not Path(model_path).exists():
            raise FileNotFoundError(f"Model not found: {model_path}")

        # Create engine
        model_path_bytes = model_path.encode('utf-8')
        engine_handle = self.lib.axcl_engine_create(model_path_bytes)

        if not engine_handle:
            raise RuntimeError(f"Failed to create engine for {model_path}")

        # Load model to NPU
        ret = self.lib.axcl_engine_load_model(engine_handle)

        if ret != AXCL_SUCCESS:
            self.lib.axcl_engine_destroy(engine_handle)
            raise RuntimeError(f"Failed to load model to NPU: error {ret}")

        print(f"✅ Model loaded: {model_path}")

        return AXCLEngine(engine_handle, self.lib, self.device_id)

    def cleanup(self) -> None:
        """Cleanup AXCL runtime and release device."""
        if self.initialized:
            self.lib.axcl_finalize(self.device_id)
            self.initialized = False
            print(f"✅ AXCL runtime cleaned up: device {self.device_id}")

    def __del__(self):
        """Destructor."""
        self.cleanup()


class AXCLHealthMonitor:
    """Health monitoring for AX-M1 accelerator using axcl-smi."""

    @staticmethod
    def check_availability() -> bool:
        """Check if AX-M1 is available and healthy.

        Returns:
            True if device is present and functional
        """
        # Check device file
        if not Path("/dev/axera0").exists():
            return False

        # Check driver loaded
        try:
            result = subprocess.run(
                ["lsmod"],
                capture_output=True,
                text=True,
                timeout=2
            )
            if "axcl" not in result.stdout:
                return False
        except:
            return False

        # Check axcl-smi responds
        try:
            result = subprocess.run(
                ["axcl-smi", "info"],
                capture_output=True,
                text=True,
                timeout=5
            )
            return result.returncode == 0
        except:
            return False

    @staticmethod
    def get_device_info() -> dict:
        """Get device information via axcl-smi.

        Returns:
            Dict with temperature, utilization, memory stats
        """
        try:
            result = subprocess.run(
                ["axcl-smi", "info"],
                capture_output=True,
                text=True,
                timeout=5
            )

            if result.returncode != 0:
                return {"error": "axcl-smi failed"}

            # Parse output (example format, adjust based on actual output)
            info = {}
            for line in result.stdout.split('\n'):
                if 'Temperature' in line:
                    # Extract: "Temperature: 45°C"
                    temp_str = line.split(':')[1].strip().replace('°C', '')
                    info['temperature_c'] = float(temp_str)
                elif 'NPU Utilization' in line:
                    # Extract: "NPU Utilization: 23%"
                    util_str = line.split(':')[1].strip().replace('%', '')
                    info['npu_utilization_pct'] = float(util_str)
                elif 'Memory Used' in line:
                    # Extract: "Memory Used: 1024MB / 8192MB"
                    mem_parts = line.split(':')[1].strip().split('/')
                    info['memory_used_mb'] = float(mem_parts[0].strip().replace('MB', ''))
                    info['memory_total_mb'] = float(mem_parts[1].strip().replace('MB', ''))

            return info

        except Exception as e:
            return {"error": str(e)}

    @staticmethod
    def is_healthy() -> Tuple[bool, str]:
        """Check if device is healthy and ready for inference.

        Returns:
            (is_healthy, status_message)
        """
        # Check availability
        if not AXCLHealthMonitor.check_availability():
            return False, "AX-M1 device not available"

        # Get device info
        info = AXCLHealthMonitor.get_device_info()

        if "error" in info:
            return False, f"Health check failed: {info['error']}"

        # Check temperature
        temp = info.get('temperature_c', 0)
        if temp > 85:
            return False, f"Temperature too high: {temp}°C (thermal throttling)"

        # Check memory
        mem_used = info.get('memory_used_mb', 0)
        mem_total = info.get('memory_total_mb', 8192)
        mem_usage_pct = (mem_used / mem_total) * 100

        if mem_usage_pct > 95:
            return False, f"Memory almost full: {mem_usage_pct:.1f}%"

        # All checks passed
        status = (
            f"✅ Healthy (Temp: {temp:.1f}°C, "
            f"NPU: {info.get('npu_utilization_pct', 0):.0f}%, "
            f"Mem: {mem_usage_pct:.1f}%)"
        )
        return True, status


# Convenience function for simple usage
def create_axcl_runtime(device_id: int = 0) -> Optional[AXCLRuntime]:
    """Create and initialize AXCL runtime if available.

    Args:
        device_id: PCIe device ID

    Returns:
        Initialized AXCLRuntime or None if not available
    """
    if not AXCLHealthMonitor.check_availability():
        print("ℹ️ AX-M1 not available")
        return None

    try:
        runtime = AXCLRuntime(device_id)
        runtime.init()
        return runtime
    except Exception as e:
        print(f"⚠️ Failed to initialize AX-M1: {e}")
        return None
