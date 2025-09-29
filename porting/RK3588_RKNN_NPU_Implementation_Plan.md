# RK3588 RKNN/NPU Implementation Plan
**Step-by-Step NPU Acceleration Integration**

---

## 🎯 **EXECUTIVE SUMMARY**

**Objective**: Implement RKNN (Rockchip Neural Network) acceleration for RK3588 NPU to achieve real-time vision processing performance comparable to TICI hardware.

**Based on**: sunnypilot-pc master-rknn branch analysis
**Target Performance**: >20 FPS vision processing with NPU acceleration
**Implementation Timeline**: 1-2 weeks

---

## 📋 **ARCHITECTURE OVERVIEW**

### **Current State vs Target**
```
CURRENT: Camera → CPU Vision Processing → Control
TARGET:  Camera → NPU Vision Processing → Control
                    ↑
              5-10x Performance Improvement
```

### **NPU Integration Architecture**
```
┌─────────────────┐    ┌──────────────┐    ┌─────────────────┐
│   Camera Feed   │───→│ RKNN Runtime │───→│ Vision Pipeline │
│  (1928x1208)    │    │   (NPU 0,1,2) │    │   (openpilot)   │
└─────────────────┘    └──────────────┘    └─────────────────┘
                              │
                       ┌──────────────┐
                       │ Model Cache  │
                       │ (.rknn files) │
                       └──────────────┘
```

---

## 🔧 **PHASE 1: RKNN RUNTIME INTEGRATION**

### **Step 1.1: Dependencies and Build System**
**Duration**: 1 day

**Required Libraries**:
```bash
# Add to build dependencies
librknnrt-dev     # RKNN runtime library
librknn-api-dev   # RKNN Python/C++ API
```

**Build System Changes**:
```python
# Add to SConstruct or requirements
RKNN_LIBS = ['rknnrt', 'rknn_api']
if RK3588:
    env.Append(LIBS=RKNN_LIBS)
```

**File to Create**: `system/hardware/rk3588/dependencies.py`
```python
"""RK3588-specific dependency management"""
import subprocess
import os

def check_rknn_dependencies():
    """Verify RKNN runtime is available"""
    try:
        import rknn.api
        return True
    except ImportError:
        return False

def install_rknn_runtime():
    """Install RKNN runtime if not present"""
    if not check_rknn_dependencies():
        # Installation logic
        pass
```

### **Step 1.2: RKNN Runner Implementation**
**Duration**: 2 days

**File to Create**: `selfdrive/modeld/runners/rknn_runner.py`
```python
"""RKNN NPU Runner for RK3588"""
import numpy as np
from rknn.api import RKNN
import threading
import queue
from typing import Optional, Dict, Any

class RKNNRunner:
    """RKNN NPU inference runner based on sunnypilot-pc patterns"""

    def __init__(self, model_path: str, use_npu_cores: str = "0,1,2"):
        self.model_path = model_path
        self.npu_cores = use_npu_cores
        self.rknn = None
        self.input_queue = queue.Queue(maxsize=10)
        self.output_queue = queue.Queue(maxsize=10)
        self._running = False
        self._thread = None

    def initialize(self):
        """Initialize RKNN runtime with NPU cores"""
        try:
            self.rknn = RKNN(verbose=False)

            # Load RKNN model
            ret = self.rknn.load_rknn(self.model_path)
            if ret != 0:
                raise RuntimeError(f"Failed to load RKNN model: {self.model_path}")

            # Initialize runtime with specific NPU cores
            ret = self.rknn.init_runtime(core_mask=self._parse_core_mask())
            if ret != 0:
                raise RuntimeError("Failed to initialize RKNN runtime")

            print(f"✅ RKNN initialized: {self.model_path} on cores {self.npu_cores}")
            return True

        except Exception as e:
            print(f"❌ RKNN initialization failed: {e}")
            return False

    def _parse_core_mask(self) -> int:
        """Convert core string to mask (e.g., "0,1,2" → 7)"""
        cores = [int(c) for c in self.npu_cores.split(',')]
        return sum(1 << core for core in cores)

    def start_inference_thread(self):
        """Start background inference thread"""
        self._running = True
        self._thread = threading.Thread(target=self._inference_loop, daemon=True)
        self._thread.start()

    def _inference_loop(self):
        """Background inference processing"""
        while self._running:
            try:
                # Get input from queue (blocking with timeout)
                input_data = self.input_queue.get(timeout=0.1)

                # Run inference on NPU
                outputs = self.rknn.inference(inputs=input_data)

                # Put result in output queue
                if not self.output_queue.full():
                    self.output_queue.put(outputs)
                else:
                    # Drop oldest result if queue full
                    try:
                        self.output_queue.get_nowait()
                        self.output_queue.put(outputs)
                    except queue.Empty:
                        pass

            except queue.Empty:
                continue
            except Exception as e:
                print(f"❌ RKNN inference error: {e}")

    def predict(self, input_data: np.ndarray, timeout: float = 0.05) -> Optional[np.ndarray]:
        """Async prediction with timeout"""
        try:
            # Add input to queue (non-blocking)
            if not self.input_queue.full():
                self.input_queue.put_nowait(input_data)

            # Try to get result (non-blocking)
            return self.output_queue.get(timeout=timeout)

        except queue.Empty:
            return None
        except Exception as e:
            print(f"❌ RKNN predict error: {e}")
            return None

    def cleanup(self):
        """Cleanup RKNN resources"""
        self._running = False
        if self._thread:
            self._thread.join(timeout=1.0)
        if self.rknn:
            self.rknn.release()
```

### **Step 1.3: Model Management System**
**Duration**: 1 day

**File to Create**: `selfdrive/modeld/models/rk3588_models.py`
```python
"""RK3588 RKNN Model Management"""
import os
from pathlib import Path
from typing import Dict, Optional

class RK3588ModelManager:
    """Manage RKNN models for RK3588"""

    MODEL_PATHS = {
        'supercombo': './models/supercombo_rk3588.rknn',
        'dmonitoring': './models/dmonitoring_rk3588.rknn',
    }

    def __init__(self, model_dir: str = "./models"):
        self.model_dir = Path(model_dir)
        self.available_models = self._scan_models()

    def _scan_models(self) -> Dict[str, str]:
        """Scan for available RKNN models"""
        models = {}
        for model_name, relative_path in self.MODEL_PATHS.items():
            full_path = self.model_dir / Path(relative_path).name
            if full_path.exists():
                models[model_name] = str(full_path)
                print(f"✅ Found RKNN model: {model_name} → {full_path}")
            else:
                print(f"⚠️ Missing RKNN model: {model_name} → {full_path}")
        return models

    def get_model_path(self, model_name: str) -> Optional[str]:
        """Get path for specific model"""
        return self.available_models.get(model_name)

    def model_exists(self, model_name: str) -> bool:
        """Check if model exists"""
        return model_name in self.available_models
```

---

## ⚡ **PHASE 2: VISION PIPELINE INTEGRATION**

### **Step 2.1: Modify Model Processing**
**Duration**: 2 days

**File to Modify**: `selfdrive/modeld/modeld.py`
```python
"""Enhanced modeld with RKNN support"""
from selfdrive.modeld.runners.rknn_runner import RKNNRunner
from selfdrive.modeld.models.rk3588_models import RK3588ModelManager
from openpilot.system.hardware import RK3588

def main():
    """Main modeld entry point with RKNN support"""

    if RK3588:
        # Initialize RKNN system
        model_manager = RK3588ModelManager()

        if model_manager.model_exists('supercombo'):
            runner = RKNNRunner(
                model_path=model_manager.get_model_path('supercombo'),
                use_npu_cores="0,1,2"  # Use all 3 NPU cores
            )

            if runner.initialize():
                runner.start_inference_thread()
                print("✅ RKNN NPU acceleration enabled")
            else:
                print("⚠️ Falling back to CPU processing")
                runner = None
        else:
            print("⚠️ No RKNN models found, using CPU")
            runner = None
    else:
        runner = None  # Use default CPU runner

    # Main processing loop
    while True:
        # Get camera frame
        frame = get_camera_frame()

        if runner and RK3588:
            # NPU processing
            outputs = runner.predict(frame)
        else:
            # CPU processing (fallback)
            outputs = process_frame_cpu(frame)

        # Continue with standard openpilot pipeline
        publish_results(outputs)
```

### **Step 2.2: Frame Format Optimization**
**Duration**: 1 day

**File to Create**: `selfdrive/modeld/preprocessing/rk3588_preprocessing.py`
```python
"""RK3588-specific preprocessing optimizations"""
import numpy as np
import cv2

class RK3588Preprocessor:
    """Optimized preprocessing for RK3588 NPU"""

    def __init__(self, input_shape=(384, 512, 3)):
        self.input_shape = input_shape
        self.yuv_buffer = None

    def preprocess_for_npu(self, frame: np.ndarray) -> np.ndarray:
        """Preprocess frame for NPU inference"""
        # Resize to model input size
        if frame.shape[:2] != self.input_shape[:2]:
            frame = cv2.resize(frame, (self.input_shape[1], self.input_shape[0]))

        # Normalize for NPU (0-255 → 0-1)
        if frame.dtype == np.uint8:
            frame = frame.astype(np.float32) / 255.0

        # Add batch dimension
        frame = np.expand_dims(frame, axis=0)

        return frame

    def optimize_memory_layout(self, frame: np.ndarray) -> np.ndarray:
        """Optimize memory layout for NPU"""
        # Ensure contiguous memory layout
        if not frame.flags['C_CONTIGUOUS']:
            frame = np.ascontiguousarray(frame)
        return frame
```

---

## 🚀 **PHASE 3: PERFORMANCE OPTIMIZATION**

### **Step 3.1: Multi-Core NPU Utilization**
**Duration**: 2 days

**Enhanced RKNN Runner** with core balancing:
```python
class MultiCoreRKNNRunner:
    """Advanced multi-core NPU utilization"""

    def __init__(self, model_path: str):
        # Create separate runners for each NPU core
        self.core_runners = {
            0: RKNNRunner(model_path, use_npu_cores="0"),
            1: RKNNRunner(model_path, use_npu_cores="1"),
            2: RKNNRunner(model_path, use_npu_cores="2")
        }
        self.core_usage = {0: 0, 1: 0, 2: 0}  # Load balancing

    def get_optimal_core(self) -> int:
        """Get least loaded NPU core"""
        return min(self.core_usage, key=self.core_usage.get)

    def predict_balanced(self, input_data: np.ndarray):
        """Load-balanced prediction across cores"""
        core = self.get_optimal_core()
        self.core_usage[core] += 1

        try:
            result = self.core_runners[core].predict(input_data)
            return result
        finally:
            self.core_usage[core] -= 1
```

### **Step 3.2: Model Quantization Optimization**
**Duration**: 1 day

**File to Create**: `tools/rknn/quantization_optimizer.py`
```python
"""RKNN Model Quantization Optimization"""
from rknn.api import RKNN
import numpy as np

class RKNNQuantizationOptimizer:
    """Optimize RKNN model quantization for better performance"""

    def __init__(self, onnx_path: str, dataset_path: str):
        self.onnx_path = onnx_path
        self.dataset_path = dataset_path

    def optimize_for_rk3588(self, output_path: str):
        """Create optimized RKNN model for RK3588"""
        rknn = RKNN(verbose=True)

        # Configuration optimized for RK3588
        config = {
            'channel_mean_value': '123.675 116.28 103.53 58.395',
            'reorder_channel': '0 1 2',
            'need_horizontal_merge': True,
            'batch_size': 1,
        }

        # Load ONNX model
        ret = rknn.load_onnx(
            model=self.onnx_path,
            inputs=['input'],
            input_size_list=[[1, 3, 384, 512]]
        )

        # Build with optimization
        ret = rknn.build(
            do_quantization=True,
            dataset=self.dataset_path,
            rknn_batch_size=1,
            **config
        )

        # Export optimized model
        ret = rknn.export_rknn(output_path)
        rknn.release()

        return ret == 0
```

---

## 📊 **PHASE 4: INTEGRATION & VALIDATION**

### **Step 4.1: Performance Monitoring**
**Duration**: 1 day

**File to Create**: `selfdrive/modeld/performance/rk3588_monitor.py`
```python
"""RK3588 NPU Performance Monitoring"""
import time
import psutil
from typing import Dict, List

class RK3588PerformanceMonitor:
    """Monitor NPU and system performance"""

    def __init__(self):
        self.metrics = {
            'npu_utilization': [],
            'inference_times': [],
            'frame_rates': [],
            'memory_usage': [],
            'cpu_temps': []
        }

    def log_inference_time(self, start_time: float, end_time: float):
        """Log NPU inference time"""
        inference_time = end_time - start_time
        self.metrics['inference_times'].append(inference_time)

    def get_npu_utilization(self) -> float:
        """Get current NPU utilization"""
        try:
            with open('/sys/class/devfreq/fdab0000.npu/load') as f:
                return float(f.read().strip())
        except:
            return 0.0

    def get_system_stats(self) -> Dict:
        """Get comprehensive system stats"""
        return {
            'npu_util': self.get_npu_utilization(),
            'cpu_percent': psutil.cpu_percent(),
            'memory_percent': psutil.virtual_memory().percent,
            'avg_inference_ms': np.mean(self.metrics['inference_times'][-100:]) * 1000
        }
```

### **Step 4.2: Validation Testing**
**Duration**: 2 days

**File to Create**: `test_rk3588_npu_integration.py`
```python
"""Comprehensive RK3588 NPU integration tests"""
import pytest
import numpy as np
import time
from selfdrive.modeld.runners.rknn_runner import RKNNRunner

class TestRK3588NPUIntegration:

    def test_rknn_initialization(self):
        """Test RKNN runner initialization"""
        if not os.path.exists('./models/supercombo_rk3588.rknn'):
            pytest.skip("RKNN model not found")

        runner = RKNNRunner('./models/supercombo_rk3588.rknn')
        assert runner.initialize() == True
        runner.cleanup()

    def test_npu_inference_performance(self):
        """Test NPU inference performance vs CPU"""
        # Test data
        test_frame = np.random.random((1, 3, 384, 512)).astype(np.float32)

        # NPU inference timing
        runner = RKNNRunner('./models/supercombo_rk3588.rknn')
        runner.initialize()

        start_time = time.time()
        for _ in range(100):
            result = runner.predict(test_frame)
        npu_time = time.time() - start_time

        print(f"NPU: 100 inferences in {npu_time:.2f}s ({100/npu_time:.1f} FPS)")

        # Verify performance improvement
        assert 100/npu_time > 20, "NPU should achieve >20 FPS"

        runner.cleanup()

    def test_multi_core_utilization(self):
        """Test multi-core NPU utilization"""
        runners = [
            RKNNRunner('./models/supercombo_rk3588.rknn', use_npu_cores="0"),
            RKNNRunner('./models/supercombo_rk3588.rknn', use_npu_cores="1"),
            RKNNRunner('./models/supercombo_rk3588.rknn', use_npu_cores="2")
        ]

        for runner in runners:
            assert runner.initialize() == True

        # Test concurrent inference
        test_frame = np.random.random((1, 3, 384, 512)).astype(np.float32)

        import concurrent.futures
        with concurrent.futures.ThreadPoolExecutor() as executor:
            futures = [executor.submit(runner.predict, test_frame) for runner in runners]
            results = [f.result() for f in futures]

        assert all(r is not None for r in results)

        for runner in runners:
            runner.cleanup()
```

---

## 📦 **MODEL PREPARATION**

### **Converting Models to RKNN Format**
```bash
# Example conversion script
python tools/rknn/convert_models.py \
    --onnx models/supercombo.onnx \
    --output models/supercombo_rk3588.rknn \
    --target_platform rk3588 \
    --optimize_for_speed
```

### **Required Model Files**
```
models/
├── supercombo_rk3588.rknn          # Main driving model
├── dmonitoring_rk3588.rknn         # Driver monitoring
├── calibration_dataset/             # For quantization
│   ├── frame_001.jpg
│   ├── frame_002.jpg
│   └── ...
└── README.md                        # Model documentation
```

---

## 🎯 **SUCCESS CRITERIA**

### **Performance Targets**
- **Inference Speed**: >20 FPS on RK3588 NPU
- **Latency**: <50ms camera-to-control
- **CPU Usage**: <30% (vs >80% CPU-only)
- **Memory Usage**: <2GB total system
- **Power Efficiency**: <15W total system power

### **Quality Targets**
- **Accuracy**: Within 2% of CPU baseline
- **Stability**: 24+ hours continuous operation
- **Temperature**: <85°C sustained operation

---

## 🚀 **DEPLOYMENT CHECKLIST**

### **Pre-Deployment**
- [ ] RKNN runtime installed and tested
- [ ] Model files converted and validated
- [ ] Performance benchmarks meet targets
- [ ] Integration tests pass
- [ ] Memory usage optimized

### **Hardware Testing**
- [ ] NPU utilization >80% during inference
- [ ] Temperature monitoring stable
- [ ] Frame processing pipeline functional
- [ ] No frame drops under normal load

### **Integration Testing**
- [ ] Vision pipeline outputs match expectations
- [ ] Control system responds correctly
- [ ] Error handling works under stress
- [ ] Graceful fallback to CPU if NPU fails

---

*Implementation Plan v1.0 - December 2024*
*Estimated Timeline: 1-2 weeks for complete integration*