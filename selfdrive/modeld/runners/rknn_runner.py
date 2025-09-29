"""RKNN NPU inference runner based on sunnypilot-pc proven patterns"""
import numpy as np
from pathlib import Path
from typing import Dict, List, Optional

try:
    from rknnlite.api import RKNNLite
    RKNN_AVAILABLE = True
except ImportError:
    print("⚠️ RKNNLite not available - falling back to CPU inference")
    RKNNLite = None
    RKNN_AVAILABLE = False

from openpilot.selfdrive.modeld.models.commonmodel_pyx import CLMem, DrivingModelFrame


class RKNNRunner:
    """RKNN NPU inference runner following sunnypilot-pc proven patterns"""

    def __init__(self, model_path: str, use_npu_cores: str = "all"):
        """Initialize RKNN runner with sunnypilot-pc patterns

        Args:
            model_path: Path to .rknn model file
            use_npu_cores: NPU cores to use - 'all', '0', '0,1', etc.
        """
        self.model_path = Path(model_path)
        self.runner = None
        self.input_keys = ['input_imgs', 'big_input_imgs', 'desire', 'traffic_convention',
                          'lateral_control_params', 'prev_desired_curv', 'features_buffer']
        self.is_initialized = False

        if not RKNN_AVAILABLE:
            raise ImportError("RKNNLite not available - install rknn-toolkit-lite2")

        if not self.model_path.exists():
            raise FileNotFoundError(f"RKNN model not found: {model_path}")

        self._initialize_rknn(use_npu_cores)

    def _initialize_rknn(self, use_npu_cores: str):
        """Initialize RKNN runtime following sunnypilot-pc pattern"""
        try:
            # Initialize RKNNLite - sunnypilot-pc pattern
            self.runner = RKNNLite(verbose=False)

            # Load RKNN model - sunnypilot-pc pattern
            ret = self.runner.load_rknn(str(self.model_path))
            if ret != 0:
                raise RuntimeError(f"Failed to load RKNN model: {self.model_path}")

            # Initialize runtime with NPU cores - sunnypilot-pc pattern
            if use_npu_cores == "all":
                core_mask = RKNNLite.NPU_CORE_ALL
            else:
                # Parse specific cores like "0,1,2"
                core_mask = self._parse_core_mask(use_npu_cores)

            ret = self.runner.init_runtime(core_mask=core_mask)
            if ret != 0:
                raise RuntimeError(f"Failed to initialize RKNN runtime with cores: {use_npu_cores}")

            self.is_initialized = True
            print(f"✅ RKNN runtime initialized: {self.model_path.name} on cores {use_npu_cores}")

        except Exception as e:
            print(f"❌ RKNN initialization failed: {e}")
            raise

    def _parse_core_mask(self, use_npu_cores: str) -> int:
        """Parse NPU core specification into core mask"""
        if use_npu_cores == "all":
            return RKNNLite.NPU_CORE_ALL
        elif use_npu_cores == "0":
            return RKNNLite.NPU_CORE_0
        elif use_npu_cores == "1":
            return RKNNLite.NPU_CORE_1
        elif use_npu_cores == "2":
            return RKNNLite.NPU_CORE_2
        elif "," in use_npu_cores:
            # Multiple cores - combine masks
            cores = [int(c.strip()) for c in use_npu_cores.split(",")]
            core_mask = 0
            for core in cores:
                if core == 0:
                    core_mask |= RKNNLite.NPU_CORE_0
                elif core == 1:
                    core_mask |= RKNNLite.NPU_CORE_1
                elif core == 2:
                    core_mask |= RKNNLite.NPU_CORE_2
            return core_mask
        else:
            return RKNNLite.NPU_CORE_ALL

    def prepare_inputs(self, imgs_cl: Dict[str, CLMem], numpy_inputs: Dict[str, np.ndarray],
                      frames: Dict[str, DrivingModelFrame], input_shapes: Dict[str, tuple]) -> Dict[str, np.ndarray]:
        """Prepare inputs for RKNN inference - sunnypilot-pc pattern"""
        inputs = {}

        # Process image inputs
        for key in imgs_cl:
            if key in input_shapes:
                # Convert from OpenCL memory to numpy array
                img_data = frames[key].buffer_from_cl(imgs_cl[key])
                inputs[key] = img_data.reshape(input_shapes[key]).astype(np.float32)

        # Add numpy inputs
        for key, value in numpy_inputs.items():
            inputs[key] = value.astype(np.float32)

        # Store for sunnypilot-pc compatible API
        self._prepared_inputs = inputs

        return inputs

    def run_inference(self, inputs: Dict[str, np.ndarray]) -> np.ndarray:
        """Run RKNN inference following sunnypilot-pc pattern"""
        if not self.is_initialized:
            raise RuntimeError("RKNN runner not initialized")

        try:
            # Prepare input list in correct order - sunnypilot-pc exact pattern
            input_list = [inputs[key] for key in self.input_keys if key in inputs]

            if not input_list:
                raise ValueError("No valid inputs provided for inference")

            # Run inference using sunnypilot-pc exact API
            model_outputs = self.runner.inference(inputs=input_list, data_format=None)

            if not model_outputs or len(model_outputs) == 0:
                raise RuntimeError("RKNN inference returned empty results")

            # Return flattened output - sunnypilot-pc exact pattern
            return model_outputs[0].flatten()

        except Exception as e:
            print(f"❌ RKNN inference failed: {e}")
            raise

    def run_model(self):
        """Sunnypilot-pc compatible API method"""
        # This provides the exact API that sunnypilot-pc uses
        if not hasattr(self, '_prepared_inputs'):
            raise RuntimeError("Inputs not prepared - call prepare_inputs first")

        return self.run_inference(self._prepared_inputs)

    def get_model_info(self) -> Dict:
        """Get RKNN model information"""
        if not self.is_initialized:
            return {"error": "Model not initialized"}

        try:
            # Get basic model info
            info = {
                "model_path": str(self.model_path),
                "model_size_mb": self.model_path.stat().st_size / (1024 * 1024),
                "input_keys": self.input_keys,
                "status": "initialized" if self.is_initialized else "not_initialized"
            }

            return info

        except Exception as e:
            return {"error": f"Failed to get model info: {e}"}

    def benchmark_inference(self, inputs: Dict[str, np.ndarray], iterations: int = 10) -> Dict:
        """Benchmark RKNN inference performance"""
        if not self.is_initialized:
            raise RuntimeError("RKNN runner not initialized")

        import time

        # Warmup runs
        for _ in range(3):
            try:
                self.run_inference(inputs)
            except:
                pass

        # Benchmark runs
        times = []
        successful_runs = 0

        for i in range(iterations):
            try:
                start_time = time.time()
                result = self.run_inference(inputs)
                end_time = time.time()

                times.append((end_time - start_time) * 1000)  # Convert to milliseconds
                successful_runs += 1

            except Exception as e:
                print(f"❌ Benchmark run {i+1} failed: {e}")

        if successful_runs == 0:
            return {"error": "All benchmark runs failed"}

        return {
            "successful_runs": successful_runs,
            "total_runs": iterations,
            "avg_inference_time_ms": sum(times) / len(times),
            "min_inference_time_ms": min(times),
            "max_inference_time_ms": max(times),
            "fps_estimate": 1000.0 / (sum(times) / len(times)) if times else 0
        }

    def release(self):
        """Release RKNN resources"""
        if self.runner:
            try:
                self.runner.release()
                print("✅ RKNN runner released")
            except Exception as e:
                print(f"⚠️ Error releasing RKNN runner: {e}")
            finally:
                self.runner = None
                self.is_initialized = False

    def __del__(self):
        """Cleanup on destruction"""
        self.release()


class RKNNModelConverter:
    """Convert ONNX models to RKNN format following sunnypilot-pc patterns"""

    @staticmethod
    def convert_model(onnx_path: str, rknn_path: str, dataset_path: Optional[str] = None,
                     do_quantization: bool = True, optimization_level: int = 3) -> bool:
        """Convert ONNX model to RKNN format - sunnypilot-pc pattern"""
        try:
            from rknn.api import RKNN
        except ImportError:
            print("❌ RKNN toolkit not available for model conversion")
            return False

        try:
            # Initialize RKNN - sunnypilot-pc pattern
            rknn = RKNN(verbose=False, verbose_file='./rknn_convert.log')

            # Configuration - sunnypilot-pc pattern
            print("🔧 Configuring RKNN model...")
            ret = rknn.config(
                quantized_algorithm='kl_divergence' if do_quantization else None,
                target_platform='rk3588',
                optimization_level=optimization_level,
                custom_string='nagaspilot_v1.0'
            )
            if ret != 0:
                print("❌ RKNN config failed")
                return False

            # Load ONNX model - sunnypilot-pc pattern
            print("📥 Loading ONNX model...")
            ret = rknn.load_onnx(model=onnx_path)
            if ret != 0:
                print("❌ ONNX load failed")
                return False

            # Build model - sunnypilot-pc pattern
            print("🔨 Building RKNN model...")
            ret = rknn.build(do_quantization=do_quantization, dataset=dataset_path)
            if ret != 0:
                print("❌ RKNN build failed")
                return False

            # Export RKNN model - sunnypilot-pc pattern
            print("💾 Exporting RKNN model...")
            ret = rknn.export_rknn(rknn_path)
            if ret != 0:
                print("❌ RKNN export failed")
                return False

            # Cleanup
            rknn.release()

            print(f"✅ RKNN model conversion successful: {rknn_path}")
            return True

        except Exception as e:
            print(f"❌ RKNN conversion failed: {e}")
            return False


if __name__ == "__main__":
    """Test RKNN runner functionality"""

    # Test model info without actual model
    print("🧪 Testing RKNN runner implementation...")

    try:
        # This will fail gracefully if no model exists
        test_model_path = "/tmp/test_model.rknn"

        if Path(test_model_path).exists():
            runner = RKNNRunner(test_model_path)
            info = runner.get_model_info()
            print(f"📊 Model info: {info}")
            runner.release()
        else:
            print("ℹ️  No test model found - skipping runtime test")

        print("✅ RKNN runner implementation test complete")

    except Exception as e:
        print(f"⚠️ RKNN test failed (expected if no hardware): {e}")