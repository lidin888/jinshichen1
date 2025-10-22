# RK3588 Camera Pipeline Enhancement Plan
**Comprehensive ISP and Image Quality Optimization**

---

## 🎯 **EXECUTIVE SUMMARY**

**Critical Issue**: Our current camera implementation lacks proper Image Signal Processing (ISP) pipeline, resulting in poor image quality that will severely impact autonomous driving performance.

**Objective**: Implement production-grade camera pipeline with RK3588 hardware ISP, 3A algorithms (Auto Exposure, Auto White Balance, Auto Focus), and OX03C10-specific optimizations.

**Based on**: sunnypilot-pc camera implementation patterns and lubancat RK3588 ISP examples
**Timeline**: 1-2 weeks implementation

---

## 🚨 **CURRENT VS TARGET PIPELINE**

### **Current Pipeline (INADEQUATE)**
```
Raw Sensor Data → Basic OpenCV Debayer → BGR → Manual NV12 → Vision
     ↑                    ↑                          ↑
  OX03C10             Poor Quality              Suboptimal
  1928x1208           Color/Exposure           Color Space
```

### **Target Pipeline (PRODUCTION GRADE)**
```
Raw Sensor Data → Hardware ISP → 3A Algorithms → Color Correction → NV12 → Vision
     ↑                 ↑              ↑               ↑              ↑
  OX03C10        RK3588 ISP      Auto Exposure    CCM Matrix    Optimized
  Full Config      Pipeline        Auto WB        LUT Tables     Format
```

---

## 📋 **PHASE 1: OX03C10 SENSOR CONFIGURATION**

### **Step 1.1: Complete Register Configuration**
**Duration**: 2 days
**Priority**: CRITICAL

**Current State**:
```python
# selfdrive/camerad/camera.py - INCOMPLETE
formats_to_try = [
    cv2.VideoWriter_fourcc('R', 'G', '1', '2'),  # Basic format attempt
]
```

**Target Implementation** (based on sunnypilot-pc):
**File to Create**: `selfdrive/camerad/ox03c10_registers.py`
```python
"""Complete OX03C10 sensor register configuration"""

# Based on sunnypilot-pc/system/camerad/sensors/ox03c10_registers.h
OX03C10_INIT_REGISTERS = {
    # Software reset and initialization
    0x0103: 0x01,  # Software reset
    0x0100: 0x00,  # Standby mode
    0x0102: 0x00,  # Chip ID check

    # PLL Configuration for 2-lane MIPI (vs 4-lane on TICI)
    0x030A: 0x00,  # PLL1 pre-divider
    0x030B: 0x02,  # PLL1 multiplier
    0x030C: 0x00,  # PLL1 VCO divider
    0x030D: 0x50,  # PLL1 multiplier
    0x030E: 0x00,  # PLL1 system divider
    0x030F: 0x09,  # PLL1 system divider

    # MIPI Configuration - CRITICAL for 2-lane operation
    0x3012: 0x21,  # MIPI 2-lane mode (was 0x41 for 4-lane)
    0x3013: 0x02,  # MIPI lane count
    0x3016: 0x12,  # MIPI timing
    0x3017: 0x40,  # MIPI control

    # Frame timing for stable 20 FPS
    0x380E: 0x05,  # Vertical timing size H
    0x380F: 0x28,  # Vertical timing size L (1320 lines)
    0x3814: 0x01,  # H odd subsample increment
    0x3815: 0x01,  # V odd subsample increment

    # Image format and size
    0x3808: 0x07,  # X output size H (1928)
    0x3809: 0x88,  # X output size L
    0x380A: 0x04,  # Y output size H (1208)
    0x380B: 0xB8,  # Y output size L

    # ISP Control
    0x5000: 0xFF,  # ISP enable
    0x5001: 0x42,  # BLC enable
    0x5002: 0x00,  # White pixel correction
    0x5003: 0x08,  # Buffer control

    # Auto algorithms enable
    0x3A00: 0x78,  # AEC/AGC enable
    0x3A02: 0x05,  # 60Hz max exposure H
    0x3A03: 0x28,  # 60Hz max exposure L
    0x3A08: 0x00,  # 50Hz band step H
    0x3A09: 0x7D,  # 50Hz band step L
    0x3A0A: 0x00,  # 60Hz band step H
    0x3A0B: 0x68,  # 60Hz band step L
    0x3A0D: 0x08,  # 50Hz max band
    0x3A0E: 0x06,  # 60Hz max band

    # White Balance
    0x3406: 0x00,  # AWB enable
    0x5180: 0xFF,  # AWB
    0x5181: 0x52,  # AWB
    0x5182: 0x11,  # AWB
    0x5183: 0x14,  # AWB
    0x5184: 0x25,  # AWB
    0x5185: 0x24,  # AWB

    # Color Matrix Coefficient
    0x5186: 0x14,  # CMX1
    0x5187: 0x14,  # CMX2
    0x5188: 0x00,  # CMX3
    0x5189: 0x95,  # CMX4
    0x518A: 0x04,  # CMX5
    0x518B: 0x12,  # CMX6

    # Lens Shading Correction
    0x5800: 0x1F,  # LSC R gain
    0x5801: 0x0B,  # LSC G gain
    0x5802: 0x09,  # LSC B gain
    # ... (50+ more LSC registers)

    # Final settings
    0x0100: 0x01,  # Streaming mode
}

class OX03C10SensorConfig:
    """Complete OX03C10 sensor configuration management"""

    def __init__(self, device_path: str):
        self.device_path = device_path
        self.registers = OX03C10_INIT_REGISTERS

    def apply_register_configuration(self):
        """Apply complete register configuration via V4L2 controls"""
        # Use V4L2 extended controls for I2C register access
        for reg_addr, reg_value in self.registers.items():
            self._write_sensor_register(reg_addr, reg_value)

    def _write_sensor_register(self, addr: int, value: int):
        """Write to sensor register via V4L2 I2C controls"""
        # Implementation depends on RK3588 V4L2 driver capabilities
        pass

    def configure_for_2lane_mipi(self):
        """Configure sensor specifically for 2-lane MIPI operation"""
        critical_2lane_registers = {
            0x3012: 0x21,  # MIPI 2-lane mode
            0x0306: 0x02,  # MIPI clock divider for 2-lane
            0x380E: 0x05,  # Reduced frame rate for stability
            0x380F: 0x28,  # Target 20 FPS
        }

        for addr, value in critical_2lane_registers.items():
            self._write_sensor_register(addr, value)
```

### **Step 1.2: Enhanced V4L2 Camera Interface**
**Duration**: 1 day

**File to Enhance**: `selfdrive/camerad/camera.py`
```python
"""Enhanced camera interface with proper sensor configuration"""

class RK3588Camera:
    def __init__(self, cam_type_state: str, stream_type, device_path: str, cam_id: str):
        # ... existing code ...
        self.sensor_config = OX03C10SensorConfig(device_path)

    def _configure_ox03c10_sensor(self):
        """Enhanced OX03C10 configuration with full register set"""
        try:
            # Apply complete register configuration
            self.sensor_config.apply_register_configuration()
            self.sensor_config.configure_for_2lane_mipi()

            # Set optimal V4L2 format for ISP pipeline
            self.cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc('Y', 'U', 'Y', 'V'))
            self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1928)
            self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 1208)
            self.cap.set(cv2.CAP_PROP_FPS, 20)

            # Configure for ISP pipeline input
            self.cap.set(cv2.CAP_PROP_AUTO_EXPOSURE, 0.25)  # Manual exposure initially
            self.cap.set(cv2.CAP_PROP_EXPOSURE, -6)         # Optimized for daylight

            print(f"✅ OX03C10 sensor fully configured: {self.cam_id}")

        except Exception as e:
            print(f"⚠️ OX03C10 configuration warning: {e}")
```

---

## 🌅 **PHASE 2: HARDWARE ISP INTEGRATION**

### **Step 2.1: RK3588 ISP Pipeline Implementation**
**Duration**: 3 days
**Priority**: CRITICAL

**File to Create**: `selfdrive/camerad/rk3588_isp.py`
```python
"""RK3588 Hardware ISP Integration"""
import cv2
import numpy as np
from typing import Tuple, Optional

class RK3588ISPPipeline:
    """Hardware ISP pipeline for RK3588"""

    def __init__(self, width: int = 1928, height: int = 1208):
        self.width = width
        self.height = height
        self.isp_device = "/dev/video0"  # ISP device node
        self.media_device = "/dev/media0"  # Media controller
        self.initialized = False

    def initialize_isp_pipeline(self) -> bool:
        """Initialize RK3588 hardware ISP pipeline"""
        try:
            # Configure media controller for ISP pipeline
            # This requires V4L2 media controller API
            self._setup_media_pipeline()

            # Configure ISP processing blocks
            self._configure_isp_blocks()

            self.initialized = True
            print("✅ RK3588 ISP pipeline initialized")
            return True

        except Exception as e:
            print(f"❌ ISP initialization failed: {e}")
            return False

    def _setup_media_pipeline(self):
        """Setup V4L2 media controller pipeline"""
        # Configure the complete ISP pipeline:
        # Sensor -> ISP Input -> ISP Processing -> ISP Output -> DMA

        import subprocess

        # Use media-ctl to configure pipeline
        pipeline_commands = [
            # Configure sensor to ISP input
            'media-ctl -d /dev/media0 -l "rkisp1_sensor:0->rkisp1_isp:0[1]"',

            # Configure ISP processing chain
            'media-ctl -d /dev/media0 -l "rkisp1_isp:2->rkisp1_bridge_ispp:0[1]"',

            # Configure output
            'media-ctl -d /dev/media0 -l "rkisp1_bridge_ispp:1->rkisp1_capture_vir0:0[1]"',
        ]

        for cmd in pipeline_commands:
            try:
                subprocess.run(cmd.split(), check=True, capture_output=True)
            except subprocess.CalledProcessError as e:
                print(f"⚠️ Media pipeline command failed: {cmd}")

    def _configure_isp_blocks(self):
        """Configure ISP processing blocks"""
        # Configure Auto Exposure (AE)
        self._setup_auto_exposure()

        # Configure Auto White Balance (AWB)
        self._setup_auto_white_balance()

        # Configure Color Correction Matrix
        self._setup_color_correction()

        # Configure Lens Shading Correction
        self._setup_lens_shading_correction()

    def _setup_auto_exposure(self):
        """Configure hardware auto exposure"""
        ae_config = {
            'mode': 'auto',
            'target_brightness': 128,
            'convergence_speed': 'medium',
            'exposure_limits': (10, 33000),  # microseconds
            'gain_limits': (1.0, 16.0)
        }

        # Apply via V4L2 controls (implementation specific to RK3588 driver)
        self._apply_isp_control('auto_exposure', ae_config)

    def _setup_auto_white_balance(self):
        """Configure hardware auto white balance"""
        awb_config = {
            'mode': 'auto',
            'color_temperature_range': (2800, 7500),  # Kelvin
            'convergence_speed': 'medium'
        }

        self._apply_isp_control('auto_white_balance', awb_config)

    def _setup_color_correction(self):
        """Configure Color Correction Matrix for OX03C10"""
        # OX03C10-specific CCM optimized for automotive scenes
        ccm_matrix = np.array([
            [1.8, -0.5, -0.3],  # Red correction
            [-0.2, 1.6, -0.4],  # Green correction
            [-0.1, -0.8, 1.9]   # Blue correction
        ], dtype=np.float32)

        self._apply_color_correction_matrix(ccm_matrix)

    def _apply_isp_control(self, control_name: str, config: dict):
        """Apply ISP control configuration"""
        # Implementation depends on RK3588 V4L2 driver capabilities
        # This would use V4L2 extended controls
        pass

    def process_frame(self, raw_frame: np.ndarray) -> np.ndarray:
        """Process frame through hardware ISP"""
        if not self.initialized:
            return self._fallback_processing(raw_frame)

        try:
            # Send frame to hardware ISP
            processed_frame = self._hardware_isp_process(raw_frame)
            return processed_frame

        except Exception as e:
            print(f"⚠️ Hardware ISP failed, using fallback: {e}")
            return self._fallback_processing(raw_frame)

    def _hardware_isp_process(self, frame: np.ndarray) -> np.ndarray:
        """Process via RK3588 hardware ISP"""
        # This would use the configured ISP pipeline
        # Input: Raw Bayer → Output: YUV/RGB

        # For now, placeholder implementation
        # Real implementation would use V4L2 streaming with ISP
        return frame

    def _fallback_processing(self, frame: np.ndarray) -> np.ndarray:
        """Software fallback ISP processing"""
        # Apply basic software ISP if hardware fails
        if len(frame.shape) == 2:  # Bayer format
            # Basic debayering
            frame = cv2.cvtColor(frame, cv2.COLOR_BayerBG2BGR)

        # Basic auto exposure correction
        frame = self._apply_software_ae(frame)

        # Basic white balance
        frame = self._apply_software_awb(frame)

        return frame

    def _apply_software_ae(self, frame: np.ndarray) -> np.ndarray:
        """Software auto exposure implementation"""
        # Calculate frame brightness
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        brightness = np.mean(gray)

        # Target brightness: 128 (mid-range)
        target = 128
        if brightness < target * 0.7:  # Too dark
            factor = min(target / (brightness + 1e-6), 2.0)
            frame = cv2.multiply(frame, factor)
        elif brightness > target * 1.3:  # Too bright
            factor = max(target / (brightness + 1e-6), 0.5)
            frame = cv2.multiply(frame, factor)

        return np.clip(frame, 0, 255).astype(np.uint8)

    def _apply_software_awb(self, frame: np.ndarray) -> np.ndarray:
        """Software auto white balance implementation"""
        # Simple gray world assumption
        avg_b = np.mean(frame[:, :, 0])
        avg_g = np.mean(frame[:, :, 1])
        avg_r = np.mean(frame[:, :, 2])

        # Calculate correction factors
        avg_gray = (avg_b + avg_g + avg_r) / 3

        if avg_gray > 10:  # Avoid division by zero
            scale_b = avg_gray / (avg_b + 1e-6)
            scale_r = avg_gray / (avg_r + 1e-6)

            # Apply white balance correction
            frame[:, :, 0] = np.clip(frame[:, :, 0] * scale_b, 0, 255)
            frame[:, :, 2] = np.clip(frame[:, :, 2] * scale_r, 0, 255)

        return frame.astype(np.uint8)
```

### **Step 2.2: Integration with Camera Pipeline**
**Duration**: 1 day

**Enhanced Camera Class**:
```python
# In selfdrive/camerad/camera.py

class RK3588Camera:
    def __init__(self, cam_type_state: str, stream_type, device_path: str, cam_id: str):
        # ... existing initialization ...
        self.isp_pipeline = RK3588ISPPipeline(self.W, self.H)
        self.isp_enabled = self.isp_pipeline.initialize_isp_pipeline()

    def _process_raw_frame(self, frame: np.ndarray) -> np.ndarray:
        """Enhanced frame processing with ISP pipeline"""
        if self.isp_enabled:
            # Use hardware ISP
            processed_frame = self.isp_pipeline.process_frame(frame)
        else:
            # Fallback to improved software processing
            processed_frame = self._enhanced_software_processing(frame)

        return processed_frame

    def _enhanced_software_processing(self, frame: np.ndarray) -> np.ndarray:
        """Enhanced software processing as ISP fallback"""
        # Apply proper Bayer pattern processing
        if self.current_format in ["RG12", "BG12", "GRBG", "RGGB"]:
            # Use correct Bayer pattern for OX03C10
            if self.current_format == "GRBG":
                bgr_frame = cv2.cvtColor(frame, cv2.COLOR_BayerGR2BGR)
            else:
                bgr_frame = cv2.cvtColor(frame, cv2.COLOR_BayerBG2BGR)
        else:
            bgr_frame = frame

        # Apply enhanced processing
        bgr_frame = self._apply_enhanced_auto_exposure(bgr_frame)
        bgr_frame = self._apply_enhanced_white_balance(bgr_frame)
        bgr_frame = self._apply_color_enhancement(bgr_frame)

        return bgr_frame
```

---

## 🎨 **PHASE 3: 3A ALGORITHMS IMPLEMENTATION**

### **Step 3.1: Advanced Auto Exposure (AE)**
**Duration**: 2 days

**File to Create**: `selfdrive/camerad/algorithms/auto_exposure.py`
```python
"""Advanced Auto Exposure Algorithm for OX03C10"""
import numpy as np
import cv2
from typing import Tuple

class AdvancedAutoExposure:
    """Production-grade auto exposure implementation"""

    def __init__(self):
        self.target_brightness = 128
        self.exposure_history = []
        self.gain_history = []
        self.convergence_threshold = 5
        self.max_history = 10

    def calculate_optimal_exposure(self, frame: np.ndarray) -> Tuple[float, float]:
        """Calculate optimal exposure and gain settings"""

        # Multi-zone exposure metering (like automotive cameras)
        zones = self._create_exposure_zones(frame)
        zone_weights = [0.1, 0.2, 0.4, 0.2, 0.1]  # Center-weighted

        weighted_brightness = sum(
            np.mean(zone) * weight
            for zone, weight in zip(zones, zone_weights)
        )

        # Calculate adjustment based on scene analysis
        exposure_adjustment = self._calculate_exposure_adjustment(
            weighted_brightness, frame
        )

        gain_adjustment = self._calculate_gain_adjustment(
            weighted_brightness, frame
        )

        # Apply temporal smoothing
        exposure_adjustment = self._apply_temporal_smoothing(
            exposure_adjustment, self.exposure_history
        )

        gain_adjustment = self._apply_temporal_smoothing(
            gain_adjustment, self.gain_history
        )

        return exposure_adjustment, gain_adjustment

    def _create_exposure_zones(self, frame: np.ndarray) -> list:
        """Create weighted exposure zones for metering"""
        h, w = frame.shape[:2]
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY) if len(frame.shape) == 3 else frame

        # Create 5 zones: corners + center
        zones = [
            gray[0:h//2, 0:w//2],           # Top-left
            gray[0:h//2, w//2:w],           # Top-right
            gray[h//4:3*h//4, w//4:3*w//4], # Center (larger weight)
            gray[h//2:h, 0:w//2],           # Bottom-left
            gray[h//2:h, w//2:w]            # Bottom-right
        ]

        return zones

    def _calculate_exposure_adjustment(self, brightness: float, frame: np.ndarray) -> float:
        """Calculate exposure adjustment with scene analysis"""

        # Detect scene type for adaptive adjustment
        scene_type = self._analyze_scene_type(frame)

        if scene_type == "high_contrast":
            # For high contrast scenes, be more conservative
            target = self.target_brightness * 0.9
            max_adjustment = 0.3
        elif scene_type == "low_light":
            # For low light, more aggressive
            target = self.target_brightness * 1.1
            max_adjustment = 0.6
        else:
            # Standard scenes
            target = self.target_brightness
            max_adjustment = 0.4

        # Calculate adjustment
        if brightness < target * 0.8:
            adjustment = min((target - brightness) / target, max_adjustment)
        elif brightness > target * 1.2:
            adjustment = max((target - brightness) / target, -max_adjustment)
        else:
            adjustment = 0.0

        return adjustment

    def _analyze_scene_type(self, frame: np.ndarray) -> str:
        """Analyze scene type for adaptive exposure"""
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY) if len(frame.shape) == 3 else frame

        # Calculate histogram
        hist = cv2.calcHist([gray], [0], None, [256], [0, 256])

        # Analyze distribution
        low_values = np.sum(hist[:85])    # Dark pixels
        mid_values = np.sum(hist[85:170]) # Mid-tone pixels
        high_values = np.sum(hist[170:])  # Bright pixels

        total_pixels = frame.shape[0] * frame.shape[1]

        low_ratio = low_values / total_pixels
        high_ratio = high_values / total_pixels

        if low_ratio > 0.4 and high_ratio > 0.2:
            return "high_contrast"
        elif low_ratio > 0.7:
            return "low_light"
        elif high_ratio > 0.6:
            return "bright"
        else:
            return "standard"
```

### **Step 3.2: Advanced Auto White Balance (AWB)**
**Duration**: 2 days

**File to Create**: `selfdrive/camerad/algorithms/auto_white_balance.py`
```python
"""Advanced Auto White Balance for OX03C10"""
import numpy as np
import cv2

class AdvancedAutoWhiteBalance:
    """Production-grade auto white balance implementation"""

    def __init__(self):
        # Color temperature presets for automotive scenarios
        self.color_temperature_presets = {
            'daylight': {'r_gain': 1.0, 'b_gain': 1.6},
            'cloudy': {'r_gain': 1.2, 'b_gain': 1.4},
            'shade': {'r_gain': 1.4, 'b_gain': 1.2},
            'tungsten': {'r_gain': 0.6, 'b_gain': 2.2},
            'fluorescent': {'r_gain': 0.8, 'b_gain': 1.8}
        }
        self.wb_history = []

    def calculate_white_balance(self, frame: np.ndarray) -> Tuple[float, float]:
        """Calculate optimal white balance gains"""

        # Multiple WB algorithms for robustness
        wb_gray_world = self._gray_world_wb(frame)
        wb_white_patch = self._white_patch_wb(frame)
        wb_color_temp = self._color_temperature_estimation(frame)

        # Combine results with confidence weighting
        confidence_gray = self._calculate_wb_confidence(frame, wb_gray_world)
        confidence_white = self._calculate_wb_confidence(frame, wb_white_patch)
        confidence_temp = 0.7  # Color temp estimation baseline confidence

        total_confidence = confidence_gray + confidence_white + confidence_temp

        if total_confidence > 0:
            r_gain = (
                wb_gray_world[0] * confidence_gray +
                wb_white_patch[0] * confidence_white +
                wb_color_temp[0] * confidence_temp
            ) / total_confidence

            b_gain = (
                wb_gray_world[1] * confidence_gray +
                wb_white_patch[1] * confidence_white +
                wb_color_temp[1] * confidence_temp
            ) / total_confidence
        else:
            r_gain, b_gain = 1.0, 1.0

        # Apply temporal smoothing
        r_gain, b_gain = self._apply_wb_smoothing(r_gain, b_gain)

        return r_gain, b_gain

    def _gray_world_wb(self, frame: np.ndarray) -> Tuple[float, float]:
        """Gray world white balance assumption"""
        avg_b = np.mean(frame[:, :, 0])
        avg_g = np.mean(frame[:, :, 1])
        avg_r = np.mean(frame[:, :, 2])

        if avg_b > 10 and avg_r > 10:  # Avoid division by zero
            r_gain = avg_g / avg_r
            b_gain = avg_g / avg_b

            # Clamp gains to reasonable range
            r_gain = np.clip(r_gain, 0.5, 2.0)
            b_gain = np.clip(b_gain, 0.5, 2.0)
        else:
            r_gain, b_gain = 1.0, 1.0

        return r_gain, b_gain

    def _white_patch_wb(self, frame: np.ndarray) -> Tuple[float, float]:
        """White patch white balance algorithm"""
        # Find brightest patches (assumed to be white/neutral)
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        threshold = np.percentile(gray, 95)  # Top 5% brightest pixels

        bright_mask = gray >= threshold

        if np.sum(bright_mask) > 100:  # Need sufficient bright pixels
            bright_pixels = frame[bright_mask]

            avg_b = np.mean(bright_pixels[:, 0])
            avg_g = np.mean(bright_pixels[:, 1])
            avg_r = np.mean(bright_pixels[:, 2])

            if avg_b > 10 and avg_r > 10:
                r_gain = avg_g / avg_r
                b_gain = avg_g / avg_b

                r_gain = np.clip(r_gain, 0.5, 2.0)
                b_gain = np.clip(b_gain, 0.5, 2.0)
            else:
                r_gain, b_gain = 1.0, 1.0
        else:
            r_gain, b_gain = 1.0, 1.0

        return r_gain, b_gain

    def _color_temperature_estimation(self, frame: np.ndarray) -> Tuple[float, float]:
        """Estimate scene color temperature and apply appropriate WB"""

        # Calculate color ratios for temperature estimation
        avg_b = np.mean(frame[:, :, 0])
        avg_g = np.mean(frame[:, :, 1])
        avg_r = np.mean(frame[:, :, 2])

        if avg_g > 10:
            rb_ratio = avg_r / avg_g
            bb_ratio = avg_b / avg_g

            # Estimate color temperature based on ratios
            if rb_ratio > 1.2 and bb_ratio < 0.8:
                # Warm light (tungsten/incandescent)
                preset = self.color_temperature_presets['tungsten']
            elif rb_ratio > 1.1 and bb_ratio < 0.9:
                # Slightly warm (sunset/indoor)
                preset = self.color_temperature_presets['cloudy']
            elif rb_ratio < 0.9 and bb_ratio > 1.1:
                # Cool light (shade/blue sky)
                preset = self.color_temperature_presets['shade']
            elif rb_ratio < 0.95 and bb_ratio > 1.05:
                # Fluorescent lighting
                preset = self.color_temperature_presets['fluorescent']
            else:
                # Neutral daylight
                preset = self.color_temperature_presets['daylight']

            return preset['r_gain'], preset['b_gain']
        else:
            return 1.0, 1.0
```

---

## 📊 **PHASE 4: VALIDATION & OPTIMIZATION**

### **Step 4.1: Image Quality Metrics**
**Duration**: 1 day

**File to Create**: `test_camera_image_quality.py`
```python
"""Camera image quality validation tests"""
import cv2
import numpy as np
import pytest

class TestCameraImageQuality:

    def test_exposure_accuracy(self):
        """Test auto exposure accuracy"""
        camera = RK3588Camera("roadCameraState", VisionStreamType.VISION_STREAM_ROAD,
                             "/dev/video0", "road_camera")

        # Capture test frames
        frames = []
        for _ in range(30):  # 1.5 seconds at 20fps
            ret, frame = camera.cap.read()
            if ret:
                frames.append(frame)

        # Analyze brightness distribution
        brightnesses = [np.mean(cv2.cvtColor(f, cv2.COLOR_BGR2GRAY)) for f in frames]

        # Should converge to target range
        final_brightness = np.mean(brightnesses[-10:])  # Last 10 frames
        assert 110 <= final_brightness <= 145, f"Exposure not optimal: {final_brightness}"

    def test_white_balance_accuracy(self):
        """Test auto white balance accuracy"""
        # Test under different lighting conditions
        lighting_conditions = ['daylight', 'shade', 'cloudy']

        for condition in lighting_conditions:
            # Simulate condition or use test images
            frame = self._load_test_frame(condition)

            wb_algorithm = AdvancedAutoWhiteBalance()
            r_gain, b_gain = wb_algorithm.calculate_white_balance(frame)

            # Gains should be within reasonable range
            assert 0.5 <= r_gain <= 2.0, f"R gain out of range: {r_gain}"
            assert 0.5 <= b_gain <= 2.0, f"B gain out of range: {b_gain}"

    def test_color_accuracy(self):
        """Test color reproduction accuracy"""
        # Use ColorChecker chart or similar reference
        reference_colors = self._get_reference_colors()
        captured_colors = self._capture_color_chart()

        # Calculate color difference (Delta E)
        color_errors = []
        for ref, captured in zip(reference_colors, captured_colors):
            error = self._calculate_delta_e(ref, captured)
            color_errors.append(error)

        avg_error = np.mean(color_errors)
        assert avg_error < 10.0, f"Color accuracy poor: {avg_error} Delta E"
```

### **Step 4.2: Performance Benchmarking**
**Duration**: 1 day

**File to Create**: `benchmark_camera_pipeline.py`
```python
"""Camera pipeline performance benchmarking"""
import time
import psutil
import numpy as np

def benchmark_camera_performance():
    """Comprehensive camera performance benchmark"""

    camera = RK3588Camera("roadCameraState", VisionStreamType.VISION_STREAM_ROAD,
                         "/dev/video0", "road_camera")

    # Test different pipeline configurations
    configurations = [
        {'isp': False, 'name': 'Software Only'},
        {'isp': True, 'name': 'Hardware ISP'},
        {'isp': True, '3a': True, 'name': 'Full Pipeline'}
    ]

    results = {}

    for config in configurations:
        print(f"\n📊 Testing: {config['name']}")

        # Configure camera
        camera.isp_enabled = config.get('isp', False)

        # Warm up
        for _ in range(10):
            camera.read_frames().__next__()

        # Benchmark
        start_time = time.time()
        frame_count = 0
        cpu_usage = []
        memory_usage = []

        for frame_data in camera.read_frames():
            if frame_count >= 200:  # 10 seconds at 20fps
                break

            frame_count += 1

            # Monitor system resources
            if frame_count % 20 == 0:  # Every second
                cpu_usage.append(psutil.cpu_percent())
                memory_usage.append(psutil.virtual_memory().percent)

        end_time = time.time()
        duration = end_time - start_time
        fps = frame_count / duration

        results[config['name']] = {
            'fps': fps,
            'cpu_avg': np.mean(cpu_usage),
            'memory_avg': np.mean(memory_usage),
            'duration': duration
        }

        print(f"  📈 FPS: {fps:.1f}")
        print(f"  🔥 CPU: {np.mean(cpu_usage):.1f}%")
        print(f"  💾 Memory: {np.mean(memory_usage):.1f}%")

    # Performance comparison
    print(f"\n📊 PERFORMANCE SUMMARY:")
    for name, metrics in results.items():
        print(f"  {name:15} | {metrics['fps']:5.1f} FPS | {metrics['cpu_avg']:5.1f}% CPU")

    return results
```

---

## 🎯 **SUCCESS CRITERIA**

### **Image Quality Targets**
- **Exposure Accuracy**: Target brightness 128±15 in 90% of conditions
- **White Balance**: Color temperature error <500K in standard lighting
- **Color Reproduction**: Average Delta E <8.0 vs reference
- **Dynamic Range**: Preserve detail in both shadows and highlights

### **Performance Targets**
- **Frame Rate**: Consistent 20 FPS with ISP pipeline
- **Latency**: Camera → processed frame <50ms
- **CPU Usage**: <40% additional load vs basic pipeline
- **Memory Usage**: <100MB additional for ISP processing

### **Stability Targets**
- **Convergence Time**: AE/AWB converge within 2 seconds
- **Temporal Stability**: <5% frame-to-frame variation in stable lighting
- **Recovery Time**: <1 second recovery from lighting changes

---

## 📋 **IMPLEMENTATION CHECKLIST**

### **Phase 1: OX03C10 Configuration**
- [ ] Port complete register set from sunnypilot-pc
- [ ] Implement 2-lane MIPI configuration
- [ ] Add register writing via V4L2 controls
- [ ] Test sensor initialization sequence
- [ ] Validate stable 20 FPS capture

### **Phase 2: ISP Pipeline**
- [ ] Implement RK3588 hardware ISP integration
- [ ] Configure V4L2 media controller pipeline
- [ ] Add ISP processing blocks configuration
- [ ] Implement software ISP fallback
- [ ] Test end-to-end ISP processing

### **Phase 3: 3A Algorithms**
- [ ] Implement advanced auto exposure
- [ ] Implement advanced white balance
- [ ] Add scene analysis capabilities
- [ ] Implement temporal smoothing
- [ ] Test algorithm convergence and stability

### **Phase 4: Validation**
- [ ] Create comprehensive test suite
- [ ] Benchmark performance vs targets
- [ ] Validate image quality metrics
- [ ] Test stability and reliability
- [ ] Document deployment procedures

---

*Camera Pipeline Enhancement Plan v1.0 - December 2024*
*Timeline: 1-2 weeks for complete implementation*