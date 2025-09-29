import random
import os
import subprocess

from cereal import log
from openpilot.system.hardware.base import HardwareBase, LPABase

NetworkType = log.DeviceState.NetworkType
NetworkStrength = log.DeviceState.NetworkStrength

class RK3588Hardware(HardwareBase):
    """RK3588 hardware platform - V4L2 camera interface"""

    def get_os_version(self):
        return None

    def get_device_type(self):
        return "rk3588"

    def reboot(self, reason=None):
        print("REBOOT!")

    def uninstall(self):
        print("uninstall")

    def get_imei(self, slot):
        return f"{random.randint(0, 1 << 32):015d}"

    def get_serial(self):
        return "rk3588_lubancat"

    def get_network_info(self):
        return None

    def get_network_type(self):
        return NetworkType.wifi

    def get_sim_info(self):
        return {
            'sim_id': '',
            'mcc_mnc': None,
            'network_type': ["Unknown"],
            'sim_state': ["ABSENT"],
            'data_connected': False
        }

    def get_sim_lpa(self) -> LPABase:
        raise NotImplementedError("SIM LPA not implemented for RK3588")

    def get_network_strength(self, network_type):
        return NetworkStrength.unknown

    def get_current_power_draw(self):
        return 0

    def get_som_power_draw(self):
        return 0

    def shutdown(self):
        print("SHUTDOWN!")

    def set_screen_brightness(self, percentage):
        pass

    def get_screen_brightness(self):
        return 0

    def set_power_save(self, powersave_enabled):
        pass

    def get_gpu_usage_percent(self):
        return 0

    def get_modem_temperatures(self):
        return []

    def initialize_hardware(self):
        """Initialize RK3588 hardware configuration"""
        self._configure_cpu_affinity()
        self._initialize_can_interfaces()

    def _configure_cpu_affinity(self):
        """Configure RK3588 CPU affinity for optimal performance

        RK3588 Architecture:
        - A55 cores (0-3): Energy-efficient cores for real-time tasks
        - A76 cores (4-7): High-performance cores for compute tasks
        """
        try:
            # Get current process PID
            pid = os.getpid()

            # Set A55 cores (0-3) for real-time processes like CAN communication
            # Set A76 cores (4-7) for compute-intensive tasks like neural networks
            # For now, use all cores for main process, specific processes will be pinned later
            subprocess.run(['taskset', '-cp', '0-7', str(pid)], check=True, capture_output=True)

            print("✅ RK3588 CPU affinity configured: A55(0-3) + A76(4-7)")
        except Exception as e:
            print(f"⚠️ CPU affinity configuration failed: {e}")

    def _initialize_can_interfaces(self):
        """Initialize RK3588 CAN controllers using lubancat method

        RK3588 CAN Controllers:
        - can0: 0xfe570000 (Primary CAN interface)
        - can1: 0xfe580000 (Secondary CAN interface)
        """
        can_interfaces = ['can0', 'can1']

        for interface in can_interfaces:
            try:
                # Initialize CAN interface using lubancat-validated commands
                # Set bitrate to 500kbps with FD disabled (standard automotive CAN)
                subprocess.run(['ip', 'link', 'set', interface, 'down'],
                             check=False, capture_output=True)
                subprocess.run(['ip', 'link', 'set', interface, 'type', 'can',
                               'bitrate', '500000', 'fd', 'off'],
                             check=True, capture_output=True)
                subprocess.run(['ip', 'link', 'set', interface, 'up'],
                             check=True, capture_output=True)

                print(f"✅ {interface} initialized: 500kbps, FD disabled")
            except subprocess.CalledProcessError as e:
                print(f"⚠️ Failed to initialize {interface}: {e}")
            except Exception as e:
                print(f"⚠️ Unexpected error initializing {interface}: {e}")

    def get_networks(self):
        return None

    def get_camera_config(self):
        """RK3588 dual camera configuration"""
        return {
            'road_camera': {
                'device_path': '/dev/video0',
                'sensor': 'OX03C10',
                'i2c_addr': 0x6C,
                'mipi_lanes': 2,
                'mclk': 'MCLK0',
                'csi_port': 0
            },
            'wide_camera': {
                'device_path': '/dev/video1',
                'sensor': 'OX03C10',
                'i2c_addr': 0x20,
                'mipi_lanes': 2,
                'mclk': 'MCLK1',
                'csi_port': 0
            }
        }