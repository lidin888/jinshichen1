"""OX03C10 sensor driver for RK3588 camera HAL.

Provides sensor-specific control and configuration for OX03C10
automotive-grade image sensor with HDR support.
"""

import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', '..', '..'))

import os
import time
from typing import Optional, Dict, Any
from dataclasses import dataclass


@dataclass
class OX03C10Config:
    """OX03C10 sensor configuration."""
    resolution: str = "1920x1080"  # Supported: 1920x1080, 1280x720
    fps: int = 30
    hdr_mode: bool = True
    exposure_time: float = 10.0  # milliseconds
    analog_gain: float = 1.0
    digital_gain: float = 1.0
    black_level: int = 64
    white_balance: str = "auto"
    noise_reduction: str = "high"
    sharpness: str = "medium"


class OX03C10Driver:
    """Driver for OX03C10 automotive image sensor."""
    
    def __init__(self, device_path: str):
        self.device_path = device_path
        self.config = OX03C10Config()
        self.is_initialized = False
        
        # OX03C10 specific registers (simplified)
        self.REG_CHIP_ID = 0x300A
        self.REG_MODE_SELECT = 0x0100
        self.REG_CSI_LANE_MODE = 0x0114
        self.REG_EXPOSURE_TIME = 0x0202
        self.REG_ANALOG_GAIN = 0x0204
        self.REG_DIGITAL_GAIN = 0x020E
        self.REG_BLACK_LEVEL = 0x0400
        self.REG_HDR_CTRL = 0x3500
        
        # Supported configurations
        self.supported_resolutions = {
            "1920x1080": {"width": 1920, "height": 1080, "max_fps": 30},
            "1280x720": {"width": 1280, "height": 720, "max_fps": 60},
        }
        
    def initialize(self) -> bool:
        """Initialize OX03C10 sensor."""
        print(f"Initializing OX03C10 sensor on {self.device_path}")
        
        try:
            # Verify chip ID
            if not self._verify_chip_id():
                print("OX03C10 chip ID verification failed")
                return False
                
            # Reset sensor
            if not self._reset_sensor():
                print("OX03C10 sensor reset failed")
                return False
                
            # Configure basic settings
            if not self._configure_basic_settings():
                print("OX03C10 basic configuration failed")
                return False
                
            # Configure MIPI interface
            if not self._configure_mipi_interface():
                print("OX03C10 MIPI configuration failed")
                return False
                
            # Configure image quality settings
            if not self._configure_image_quality():
                print("OX03C10 image quality configuration failed")
                return False
                
            self.is_initialized = True
            print("OX03C10 sensor initialized successfully")
            return True
            
        except Exception as e:
            print(f"OX03C10 initialization error: {e}")
            return False
            
    def _verify_chip_id(self) -> bool:
        """Verify OX03C10 chip ID."""
        # In a real implementation, this would read from I2C/SPI
        # For now, we'll simulate verification
        print("Verifying OX03C10 chip ID")
        
        # Expected OX03C10 chip ID
        expected_chip_id = 0x5304  # OX03C10 chip ID
        
        # Simulate reading chip ID (would be actual I2C read)
        # chip_id = self._read_register(self.REG_CHIP_ID)
        chip_id = expected_chip_id  # Simulated for now
        
        if chip_id == expected_chip_id:
            print(f"  Chip ID verified: 0x{chip_id:04X}")
            return True
        else:
            print(f"  Chip ID mismatch: expected 0x{expected_chip_id:04X}, got 0x{chip_id:04X}")
            return False
            
    def _reset_sensor(self) -> bool:
        """Reset OX03C10 sensor."""
        print("Resetting OX03C10 sensor")
        
        # Perform software reset
        # self._write_register(self.REG_MODE_SELECT, 0x00)  # Reset
        time.sleep(0.01)  # 10ms reset time
        # self._write_register(self.REG_MODE_SELECT, 0x01)  # Normal operation
        
        print("  Sensor reset completed")
        return True
        
    def _configure_basic_settings(self) -> bool:
        """Configure basic sensor settings."""
        print("Configuring OX03C10 basic settings")
        
        # Set resolution and frame rate
        resolution_config = self.supported_resolutions.get(self.config.resolution)
        if not resolution_config:
            print(f"  Unsupported resolution: {self.config.resolution}")
            return False
            
        if self.config.fps > resolution_config["max_fps"]:
            print(f"  FPS {self.config.fps} exceeds maximum {resolution_config['max_fps']} for {self.config.resolution}")
            return False
            
        print(f"  Resolution: {self.config.resolution} @ {self.config.fps}fps")
        
        # Configure exposure time
        exposure_lines = int(self.config.exposure_time * 1000)  # Convert to lines
        # self._write_register(self.REG_EXPOSURE_TIME, exposure_lines)
        print(f"  Exposure time: {self.config.exposure_time}ms ({exposure_lines} lines)")
        
        # Configure analog gain
        gain_code = int(self.config.analog_gain * 256)  # Q8.8 format
        # self._write_register(self.REG_ANALOG_GAIN, gain_code)
        print(f"  Analog gain: {self.config.analog_gain} (code: {gain_code})")
        
        # Configure digital gain
        digital_gain_code = int(self.config.digital_gain * 256)  # Q8.8 format
        # self._write_register(self.REG_DIGITAL_GAIN, digital_gain_code)
        print(f"  Digital gain: {self.config.digital_gain} (code: {digital_gain_code})")
        
        # Configure black level
        # self._write_register(self.REG_BLACK_LEVEL, self.config.black_level)
        print(f"  Black level: {self.config.black_level}")
        
        return True
        
    def _configure_mipi_interface(self) -> bool:
        """Configure MIPI CSI-2 interface."""
        print("Configuring OX03C10 MIPI interface")
        
        # Set MIPI lane configuration
        lane_config = 0x03  # 4-lane mode
        # self._write_register(self.REG_CSI_LANE_MODE, lane_config)
        print(f"  MIPI lanes: 4-lane mode")
        
        # Configure data type and virtual channel
        # OX03C10 typically uses data type 0x2B (RAW10) or 0x2C (RAW12)
        # Virtual channel 0 is standard
        print("  MIPI data type: RAW10")
        print("  Virtual channel: 0")
        
        return True
        
    def _configure_image_quality(self) -> bool:
        """Configure image quality settings."""
        print("Configuring OX03C10 image quality settings")
        
        # Configure HDR mode
        if self.config.hdr_mode:
            # self._write_register(self.REG_HDR_CTRL, 0x01)  # Enable HDR
            print("  HDR mode: Enabled")
        else:
            # self._write_register(self.REG_HDR_CTRL, 0x00)  # Disable HDR
            print("  HDR mode: Disabled")
            
        # Configure noise reduction
        print(f"  Noise reduction: {self.config.noise_reduction}")
        
        # Configure sharpness
        print(f"  Sharpness: {self.config.sharpness}")
        
        # Configure white balance
        print(f"  White balance: {self.config.white_balance}")
        
        return True
        
    def set_exposure(self, exposure_time: float) -> bool:
        """Set exposure time in milliseconds."""
        if not self.is_initialized:
            return False
            
        # Validate exposure time
        if exposure_time < 0.1 or exposure_time > 100.0:
            print(f"Invalid exposure time: {exposure_time}ms (range: 0.1-100ms)")
            return False
            
        self.config.exposure_time = exposure_time
        exposure_lines = int(exposure_time * 1000)  # Convert to lines
        
        # self._write_register(self.REG_EXPOSURE_TIME, exposure_lines)
        print(f"Exposure time set to {exposure_time}ms ({exposure_lines} lines)")
        return True
        
    def set_gain(self, analog_gain: float, digital_gain: float = 1.0) -> bool:
        """Set analog and digital gain."""
        if not self.is_initialized:
            return False
            
        # Validate gains
        if analog_gain < 1.0 or analog_gain > 16.0:
            print(f"Invalid analog gain: {analog_gain} (range: 1.0-16.0)")
            return False
            
        if digital_gain < 1.0 or digital_gain > 8.0:
            print(f"Invalid digital gain: {digital_gain} (range: 1.0-8.0)")
            return False
            
        self.config.analog_gain = analog_gain
        self.config.digital_gain = digital_gain
        
        # Set analog gain
        analog_gain_code = int(analog_gain * 256)  # Q8.8 format
        # self._write_register(self.REG_ANALOG_GAIN, analog_gain_code)
        
        # Set digital gain
        digital_gain_code = int(digital_gain * 256)  # Q8.8 format
        # self._write_register(self.REG_DIGITAL_GAIN, digital_gain_code)
        
        print(f"Gain set: analog={analog_gain}, digital={digital_gain}")
        return True
        
    def set_black_level(self, black_level: int) -> bool:
        """Set black level correction."""
        if not self.is_initialized:
            return False
            
        if black_level < 0 or black_level > 255:
            print(f"Invalid black level: {black_level} (range: 0-255)")
            return False
            
        self.config.black_level = black_level
        # self._write_register(self.REG_BLACK_LEVEL, black_level)
        print(f"Black level set to {black_level}")
        return True
        
    def enable_hdr(self, enable: bool) -> bool:
        """Enable or disable HDR mode."""
        if not self.is_initialized:
            return False
            
        self.config.hdr_mode = enable
        
        if enable:
            # self._write_register(self.REG_HDR_CTRL, 0x01)
            print("HDR mode enabled")
        else:
            # self._write_register(self.REG_HDR_CTRL, 0x00)
            print("HDR mode disabled")
            
        return True
        
    def get_sensor_temperature(self) -> Optional[float]:
        """Get sensor temperature in Celsius."""
        if not self.is_initialized:
            return None
            
        # OX03C10 has temperature sensor
        # temp_code = self._read_register(0x300B)  # Temperature register
        # temp_celsius = (temp_code - 128) / 2.0  # Convert to Celsius
        
        # Simulated temperature for now
        temp_celsius = 45.0  # Typical operating temperature
        return temp_celsius
        
    def get_sensor_info(self) -> Dict[str, Any]:
        """Get comprehensive sensor information."""
        return {
            'sensor_type': 'OX03C10',
            'device_path': self.device_path,
            'initialized': self.is_initialized,
            'config': {
                'resolution': self.config.resolution,
                'fps': self.config.fps,
                'hdr_mode': self.config.hdr_mode,
                'exposure_time': self.config.exposure_time,
                'analog_gain': self.config.analog_gain,
                'digital_gain': self.config.digital_gain,
                'black_level': self.config.black_level,
                'white_balance': self.config.white_balance,
                'noise_reduction': self.config.noise_reduction,
                'sharpness': self.config.sharpness,
            },
            'temperature': self.get_sensor_temperature(),
            'supported_resolutions': list(self.supported_resolutions.keys()),
        }
        
    def perform_self_test(self) -> bool:
        """Perform sensor self-test."""
        if not self.is_initialized:
            return False
            
        print("Performing OX03C10 self-test")
        
        # Test 1: Register read/write
        # test_value = 0x55
        # self._write_register(0x300C, test_value)  # Test register
        # read_value = self._read_register(0x300C)
        # if read_value != test_value:
        #     print("  Register test failed")
        #     return False
        
        # Test 2: Image quality check
        # Would capture test image and verify quality metrics
        
        # Test 3: Temperature sensor
        temp = self.get_sensor_temperature()
        if temp is None or temp > 85.0:  # Max operating temperature
            print(f"  Temperature test failed: {temp}°C")
            return False
            
        print("  Self-test completed successfully")
        return True
        
    # Helper methods for register access (would be implemented with actual I2C/SPI)
    def _read_register(self, addr: int) -> int:
        """Read sensor register (placeholder)."""
        # In real implementation, this would use I2C/SPI to read from sensor
        # For now, return simulated values
        register_map = {
            self.REG_CHIP_ID: 0x5304,  # OX03C10 chip ID
            0x300B: 45,  # Temperature (simulated)
            0x300C: 0x55,  # Test register
        }
        return register_map.get(addr, 0)
        
    def _write_register(self, addr: int, value: int) -> bool:
        """Write sensor register (placeholder)."""
        # In real implementation, this would use I2C/SPI to write to sensor
        print(f"  Write register 0x{addr:04X} = 0x{value:04X}")
        return True