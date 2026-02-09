import random
import os
import subprocess
from functools import lru_cache
from pathlib import Path
from typing import List, Dict, TYPE_CHECKING

from cereal import log
from openpilot.system.hardware.base import HardwareBase, LPABase

if TYPE_CHECKING:
  from openpilot.common.params import Params


@lru_cache()
def _cloudlog():
  from openpilot.common.swaglog import cloudlog as _cloudlog

  return _cloudlog


NetworkType = log.DeviceState.NetworkType
NetworkStrength = log.DeviceState.NetworkStrength


class RK3588Hardware(HardwareBase):
  """RK3588 hardware platform with lubancat optimizations"""

  def __init__(self, detected: bool | None = None):
    super().__init__()
    variant = self._detect_rk3588_variant()
    self.detected = detected if detected is not None else variant != 'Unknown'
    self.device_variant = variant
    self.hardware_capabilities = self._probe_hardware_capabilities()
    self._can_bitrate = int(os.getenv("RK3588_CAN_BITRATE", "500000"))
    can_env = os.getenv("RK3588_CAN_INTERFACES", "can0,can1")
    self._can_interface_hints = [iface.strip() for iface in can_env.split(',') if iface.strip()]
    self._sensor_i2c_bus = int(os.getenv("RK3588_SENSOR_I2C_BUS", "0"))
    self._camera_defaults: List[Dict[str, str]] = [
      {
        "msg": "roadCameraState",
        "stream": "road",
        "device": os.getenv("RK3588_ROAD_CAM", "/dev/video0"),
        "id": "road_camera",
        "sensor": os.getenv("RK3588_ROAD_SENSOR", "OX03C10"),
        "mipi_lanes": int(os.getenv("RK3588_ROAD_MIPI_LANES", "2")),
        "dphy": int(os.getenv("RK3588_ROAD_DPHY", "0")),
      },
      {
        "msg": "wideRoadCameraState",
        "stream": "wide_road",
        "device": os.getenv("RK3588_WIDE_CAM", "/dev/video1"),
        "id": "wide_camera",
        "sensor": os.getenv("RK3588_WIDE_SENSOR", "OX03C10"),
        "mipi_lanes": int(os.getenv("RK3588_WIDE_MIPI_LANES", "2")),
        "dphy": int(os.getenv("RK3588_WIDE_DPHY", "0")),
      },
      {
        "msg": "stereoCameraState",
        "stream": "stereo",
        "device": os.getenv("RK3588_STEREO_LEFT_CAM", "/dev/video2"),
        "id": "stereo_left_camera",
        "sensor": os.getenv("RK3588_STEREO_SENSOR", "IMX415"),
        "mipi_lanes": int(os.getenv("RK3588_STEREO_LANES", "4")),
        "dphy": int(os.getenv("RK3588_STEREO_DPHY", "0")),
        "baseline_mm": float(os.getenv("RK3588_STEREO_BASELINE_MM", "80")),
        "lens_focal_mm": float(os.getenv("RK3588_STEREO_FOCAL_MM", "2.8")),
      },
      {
        "msg": "stereoCameraStateRight",
        "stream": "stereo_right",
        "device": os.getenv("RK3588_STEREO_RIGHT_CAM", "/dev/video3"),
        "id": "stereo_right_camera",
        "sensor": os.getenv("RK3588_STEREO_SENSOR", "IMX415"),
        "mipi_lanes": int(os.getenv("RK3588_STEREO_LANES", "4")),
        "dphy": int(os.getenv("RK3588_STEREO_DPHY_RIGHT", "1")),
        "baseline_mm": float(os.getenv("RK3588_STEREO_BASELINE_MM", "80")),
        "lens_focal_mm": float(os.getenv("RK3588_STEREO_FOCAL_MM", "2.8")),
      },
    ]
    self._backlight_base: Path | None = None
    self._backlight_max: int | None = None
    self._touch_env_configured = False

    # PWM fan control state
    self._pwm_chip = int(os.getenv("RK3588_FAN_PWM_CHIP", "0"))
    self._pwm_channel = int(os.getenv("RK3588_FAN_PWM_CHANNEL", "0"))
    self._pwm_period_ns = 25000  # 40 kHz
    self._pwm_initialized = False
    self._last_fan_speed = -1

  def get_os_version(self):
    return None

  def get_device_type(self):
    return "rk3588"

  def reboot(self, reason=None):
    """Reboot the RK3588 device."""
    import subprocess

    _cloudlog().info(f"Initiating reboot (reason: {reason})")
    try:
      subprocess.run(["sudo", "reboot"], check=False)
    except Exception as e:
      _cloudlog().error(f"Reboot failed: {e}")

  def uninstall(self):
    print("uninstall")

  def get_imei(self, slot):
    return f"{random.randint(0, 1 << 32):015d}"

  def get_serial(self):
    return f"rk3588_{self.device_variant.lower().replace('-', '_')}"

  def get_network_info(self):
    return None

  def get_network_type(self):
    return NetworkType.wifi

  def get_sim_info(self):
    return {'sim_id': '', 'mcc_mnc': None, 'network_type': ["Unknown"], 'sim_state': ["ABSENT"], 'data_connected': False}

  def get_sim_lpa(self) -> LPABase:
    raise NotImplementedError("SIM LPA not implemented for RK3588")

  def get_network_strength(self, network_type):
    return NetworkStrength.unknown

  def get_current_power_draw(self):
    return 0

  def get_som_power_draw(self):
    return 0

  def shutdown(self):
    """Shutdown the RK3588 device."""
    import subprocess

    _cloudlog().info("Initiating system shutdown")
    try:
      subprocess.run(["sudo", "shutdown", "-h", "now"], check=False)
    except Exception as e:
      _cloudlog().error(f"Shutdown failed: {e}")

  def set_screen_brightness(self, percentage):
    info = self._resolve_backlight()
    if info is None:
      return

    brightness_path, max_value = info
    try:
      pct = max(0, min(int(percentage), 100))
    except (TypeError, ValueError):
      pct = 0

    target = round((pct / 100.0) * max_value)
    try:
      with brightness_path.open("w") as f:
        f.write(f"{target}\n")
    except OSError as e:
      _cloudlog().warning(f"Failed to write screen brightness: {e}")

  def get_screen_brightness(self):
    info = self._resolve_backlight()
    if info is None:
      return 0

    brightness_path, max_value = info
    try:
      current = int(brightness_path.read_text().strip())
      return max(0, min(100, round((current / max_value) * 100)))
    except (OSError, ValueError) as e:
      _cloudlog().warning(f"Failed to read screen brightness: {e}")
      return 0

  def set_power_save(self, powersave_enabled):
    """Set RK3588 power mode via CPU governors and GPU frequency.

    Args:
      powersave_enabled: If True, switch to powersave mode (lower performance, less heat)
                         If False, switch to performance mode (full speed)
    """
    # CPU governor: performance for full speed, schedutil/powersave for power saving
    governor = "powersave" if powersave_enabled else "performance"
    cpu_paths = list(Path("/sys/devices/system/cpu/").glob("cpu[0-7]/cpufreq/scaling_governor"))

    for gov_path in cpu_paths:
      try:
        gov_path.write_text(governor)
      except OSError as e:
        _cloudlog().debug(f"Failed to set CPU governor on {gov_path}: {e}")

    # GPU governor: simple_ondemand for power save, performance for full speed
    gpu_gov_path = Path("/sys/class/devfreq/fb000000.gpu/governor")
    gpu_governor = "simple_ondemand" if powersave_enabled else "performance"
    try:
      if gpu_gov_path.exists():
        gpu_gov_path.write_text(gpu_governor)
    except OSError as e:
      _cloudlog().debug(f"Failed to set GPU governor: {e}")

    # NPU: Keep at full performance when not in powersave, let driver manage otherwise
    # NPU doesn't have userspace governors, managed by driver

    _cloudlog().debug(f"Power mode: {'powersave' if powersave_enabled else 'performance'}")

  def get_gpu_usage_percent(self):
    return 0

  def get_modem_temperatures(self):
    return []

  def set_fan_power(self, percentage: float) -> bool:
    """Set PWM fan speed using sysfs interface.

    Args:
        percentage: Fan speed percentage (0-100)

    Returns:
        True if successful, False otherwise
    """
    try:
      # Clamp percentage
      percentage = max(0.0, min(100.0, percentage))

      # Skip if same as last command (avoid redundant writes)
      if percentage == self._last_fan_speed:
        return True

      pwm_base = Path(f"/sys/class/pwm/pwmchip{self._pwm_chip}")
      pwm_path = pwm_base / f"pwm{self._pwm_channel}"

      # Initialize PWM on first use
      if not self._pwm_initialized:
        # Export PWM channel if not already exported
        if not pwm_path.exists():
          try:
            (pwm_base / "export").write_text(str(self._pwm_channel))
            # Give kernel time to create sysfs entries
            import time

            time.sleep(0.1)
          except Exception:
            pass  # May already be exported

        # Set period (40 kHz = 25000 ns)
        if pwm_path.exists():
          (pwm_path / "period").write_text(str(self._pwm_period_ns))
          self._pwm_initialized = True
        else:
          _cloudlog().warning(f"PWM channel {self._pwm_channel} not available")
          return False

      if not pwm_path.exists():
        return False

      # Calculate duty cycle (in nanoseconds)
      duty_cycle_ns = int(self._pwm_period_ns * percentage / 100.0)

      # Write duty cycle
      (pwm_path / "duty_cycle").write_text(str(duty_cycle_ns))

      # Enable PWM if not already enabled (or disable if 0%)
      enable_path = pwm_path / "enable"
      current_enable = enable_path.read_text().strip()

      if percentage > 0 and current_enable != "1":
        enable_path.write_text("1")
      elif percentage == 0 and current_enable != "0":
        enable_path.write_text("0")

      self._last_fan_speed = percentage
      return True

    except Exception as e:
      _cloudlog().warning(f"Failed to set fan power: {e}")
      return False

  def get_thermal_config(self):
    """Get RK3588 thermal configuration - lubancat proven pattern"""
    from openpilot.system.hardware.base import ThermalConfig, ThermalZone

    # RK3588 thermal zones based on lubancat rk3588s-lubancat-4.dts analysis
    # Primary zones from tsadc: soc-thermal (CPU), gpu-thermal (GPU)
    # RK806 PMIC: hotdie threshold 115C, shutdown 160C

    # CPU thermal zones - try RK3588 specific names first
    cpu_zone_names = ["soc-thermal", "bigcore0-thermal", "bigcore1-thermal", "littlecore-thermal", "cpu", "cpu-thermal"]
    cpu_zones = []
    for name in cpu_zone_names:
      if self._thermal_zone_exists(name):
        cpu_zones.append(ThermalZone(name, scale=1000.0))
    if not cpu_zones:
      cpu_zones = [ThermalZone("soc-thermal", scale=1000.0)]

    # GPU thermal zones
    gpu_zone_names = ["gpu-thermal", "gpu"]
    gpu_zones = []
    for name in gpu_zone_names:
      if self._thermal_zone_exists(name):
        gpu_zones.append(ThermalZone(name, scale=1000.0))
    if not gpu_zones:
      gpu_zones = [ThermalZone("gpu-thermal", scale=1000.0)]

    # PMIC thermal zone (RK806 on RK3588)
    pmic_zone_names = ["rk806-thermal", "pmic-thermal", "pmic"]
    pmic_zones = []
    for name in pmic_zone_names:
      if self._thermal_zone_exists(name):
        pmic_zones.append(ThermalZone(name, scale=1000.0))

    # Memory/Center thermal zone (NPU and DDR share center thermal)
    memory_zone = None
    memory_zone_names = ["center-thermal", "ddr-thermal", "npu-thermal", "ddr"]
    for name in memory_zone_names:
      if self._thermal_zone_exists(name):
        memory_zone = ThermalZone(name, scale=1000.0)
        break

    # NPU thermal zone (separate from memory if available)
    npu_zone = None
    npu_zone_names = ["npu-thermal", "npu"]
    for name in npu_zone_names:
      if self._thermal_zone_exists(name):
        npu_zone = ThermalZone(name, scale=1000.0)
        break

    return ThermalConfig(
      cpu=cpu_zones if cpu_zones else None,
      gpu=gpu_zones if gpu_zones else None,
      pmic=pmic_zones if pmic_zones else None,
      memory=memory_zone,
      dsp=npu_zone,  # NPU temp via dsp field
    )

  def _thermal_zone_exists(self, zone_name: str) -> bool:
    """Check if thermal zone exists - lubancat verification pattern"""
    import os

    try:
      for zone_dir in os.listdir("/sys/devices/virtual/thermal"):
        if not zone_dir.startswith("thermal_zone"):
          continue
        type_path = f"/sys/devices/virtual/thermal/{zone_dir}/type"
        if os.path.exists(type_path):
          with open(type_path) as f:
            if f.read().strip() == zone_name:
              return True
      return False
    except Exception:
      return False

  def _detect_rk3588_variant(self) -> str:
    """Detect specific RK3588 variant - lubancat pattern"""
    try:
      # Primary detection via device tree
      compatible_path = Path('/proc/device-tree/compatible')
      if compatible_path.exists():
        compatible = compatible_path.read_text().strip()

        # Detect specific variants following lubancat pattern
        if 'lubancat' in compatible and 'rk3588s' in compatible:
          return 'RK3588S-LubanCat-4'  # Embedfire LubanCat-4 board
        elif 'lubancat' in compatible and 'rk3588' in compatible:
          return 'RK3588-LubanCat'
        elif 'rk3588s' in compatible:
          return 'RK3588S-Generic'
        elif 'rk3588' in compatible:
          return 'RK3588-Generic'

      # Fallback detection via CPU info
      cpuinfo_path = Path('/proc/cpuinfo')
      if cpuinfo_path.exists():
        cpu_info = cpuinfo_path.read_text()
        if 'rk3588' in cpu_info.lower():
          return 'RK3588-Unknown'

      return 'Unknown'

    except Exception as e:
      _cloudlog().warning(f"RK3588 variant detection failed: {e!r}")
      return 'Unknown'

  def ensure_touchscreen_env(self) -> None:
    """Configure Qt/Raylib touch environment for the GT911 controller when available."""
    if self._touch_env_configured:
      return

    if os.getenv("QT_QPA_EVDEV_TOUCHSCREEN_PARAMETERS"):
      self._touch_env_configured = True
      return

    from openpilot.common.params import Params  # pylint: disable=import-error

    params = Params()
    cached = params.get("EOPTouchEventNode")
    event_path: str | None = None
    if cached:
      try:
        candidate = cached.decode()
      except AttributeError:
        candidate = str(cached)
      if candidate and Path(candidate).exists():
        event_path = candidate

    if event_path is None:
      event_path = self._discover_touchscreen_event()
      if event_path:
        params.put("EOPTouchEventNode", event_path)

    if event_path:
      os.environ.setdefault("QT_QPA_EVDEV_TOUCHSCREEN_PARAMETERS", f"{event_path}:rotate=0")
      os.environ.setdefault("QT_QPA_GENERIC_PLUGINS", f"tslib:{event_path}")
      os.environ.setdefault("TSLIB_TSDEVICE", event_path)
      _cloudlog().info(f"Configured Goodix touchscreen device at {event_path}")
    else:
      _cloudlog().warning("Unable to locate Goodix touchscreen event node")

    self._touch_env_configured = True

  def _resolve_backlight(self):
    if self._backlight_base is None or self._backlight_max in (None, 0):
      base = Path("/sys/class/backlight")
      try:
        for entry in sorted(base.iterdir()):
          brightness = entry / "brightness"
          max_brightness = entry / "max_brightness"
          if brightness.exists() and max_brightness.exists():
            try:
              max_value = int(max_brightness.read_text().strip())
            except (OSError, ValueError):
              continue
            self._backlight_base = entry
            self._backlight_max = max_value
            break
      except FileNotFoundError:
        return None

    if self._backlight_base is None or self._backlight_max in (None, 0):
      return None
    return self._backlight_base / "brightness", self._backlight_max

  def _discover_touchscreen_event(self) -> str | None:
    search_paths = [
      Path("/dev/input/by-name"),
      Path("/dev/input"),
    ]

    for base in search_paths:
      if not base.exists():
        continue

      for entry in sorted(base.iterdir()):
        if self._is_goodix_identifier(entry.name):
          if base.name == "by-name":
            try:
              resolved = entry.resolve(strict=True)
              return str(resolved)
            except OSError:
              continue
          if entry.name.startswith("event"):
            return f"/dev/input/{entry.name}"

    sys_input = Path("/sys/class/input")
    if sys_input.exists():
      for event_dir in sorted(sys_input.glob("event*")):
        name_path = event_dir / "device/name"
        try:
          name = name_path.read_text().strip()
        except (OSError, ValueError):
          continue
        if self._is_goodix_identifier(name):
          return f"/dev/input/{event_dir.name}"

    return None

  @staticmethod
  def _is_goodix_identifier(name: str) -> bool:
    lowered = name.lower()
    return any(key in lowered for key in ("goodix", "gt911", "imx6ul touchscreen controller"))

  def _probe_hardware_capabilities(self) -> dict:
    """Probe available hardware capabilities - lubancat pattern"""
    capabilities = {
      'npu_available': False,
      'gpu_available': False,
      'isp_available': False,
      'vpu_available': False,
      'cpu_cores': {'a55': 4, 'a76': 4},
      'memory_gb': self._detect_memory_size(),
      'pcie_available': 'RK3588S' not in self.device_variant,  # RK3588 has PCIe, RK3588S doesn't
    }

    # Check NPU availability
    npu_paths = [Path('/sys/class/devfreq/fdab0000.npu'), Path('/dev/rknpu')]
    capabilities['npu_available'] = any(p.exists() for p in npu_paths)

    # Check GPU (Mali-G610)
    gpu_paths = [Path('/sys/class/devfreq/fb000000.gpu'), Path('/dev/mali0')]
    capabilities['gpu_available'] = any(p.exists() for p in gpu_paths)

    # Check ISP
    isp_paths = [Path('/dev/video0'), Path('/sys/class/video4linux')]
    capabilities['isp_available'] = any(p.exists() for p in isp_paths)

    # Check VPU
    vpu_paths = [Path('/dev/mpp_service'), Path('/sys/class/devfreq/fdb50000.vpu')]
    capabilities['vpu_available'] = any(p.exists() for p in vpu_paths)

    return capabilities

  def _detect_memory_size(self) -> float:
    """Detect actual memory size - lubancat can have 4GB to 16GB"""
    try:
      # Get memory info from /proc/meminfo
      meminfo_path = Path('/proc/meminfo')
      if meminfo_path.exists():
        with open(meminfo_path) as f:
          for line in f:
            if line.startswith('MemTotal:'):
              # Extract memory size in KB and convert to GB
              mem_kb = int(line.split()[1])
              mem_gb = round(mem_kb / (1024 * 1024), 1)
              return mem_gb

      # Fallback: assume 4GB for our target configuration
      return 4.0
    except Exception:
      return 4.0

  def _format_capabilities(self) -> str:
    """Format capabilities for display"""
    caps = self.hardware_capabilities
    status = []
    status.append(f"NPU: {'✅' if caps['npu_available'] else '❌'}")
    status.append(f"GPU: {'✅' if caps['gpu_available'] else '❌'}")
    status.append(f"ISP: {'✅' if caps['isp_available'] else '❌'}")
    status.append(f"VPU: {'✅' if caps['vpu_available'] else '❌'}")
    status.append(f"RAM: {caps['memory_gb']}GB")
    status.append(f"PCIe: {'✅' if caps['pcie_available'] else '❌'}")
    return " | ".join(status)

  def initialize_hardware(self):
    """Initialize RK3588 hardware with lubancat optimization patterns"""
    print(f"🔧 Initializing {self.device_variant} hardware...")

    # Step 1: CPU optimization (lubancat pattern)
    self._optimize_cpu_performance()

    # Step 2: Memory optimization
    self._optimize_memory_performance()

    # Step 3: Power management
    self._configure_power_management()

    # Step 4: Device-specific optimizations
    self._apply_device_optimizations()

    # Step 5: Legacy initialization
    self._configure_cpu_affinity()
    self._initialize_can_interfaces()

    print("✅ RK3588 hardware initialization complete")

  def _optimize_cpu_performance(self):
    """CPU optimization following lubancat proven patterns"""
    try:
      # RK3588 has 3 CPU policies - lubancat proven pattern
      cpu_policies = [
        {'policy': 0, 'governor': 'userspace', 'freq': '1800000'},  # A55 little cores
        {'policy': 4, 'governor': 'userspace', 'freq': '2256000'},  # A76 big cores
        {'policy': 6, 'governor': 'userspace', 'freq': '2256000'},  # A76 big cores
      ]

      for policy in cpu_policies:
        # Set governor - lubancat pattern
        governor_path = f'/sys/devices/system/cpu/cpufreq/policy{policy["policy"]}/scaling_governor'
        self._write_sys_file(governor_path, policy['governor'])

        # Set frequency - lubancat pattern
        freq_path = f'/sys/devices/system/cpu/cpufreq/policy{policy["policy"]}/scaling_setspeed'
        self._write_sys_file(freq_path, policy['freq'])

      print("✅ CPU performance optimization applied (lubancat pattern)")

    except Exception as e:
      print(f"⚠️ CPU optimization warning: {e}")

  def _optimize_memory_performance(self):
    """Memory optimization following lubancat patterns"""
    try:
      # DDR frequency optimization - lubancat proven pattern
      ddr_devfreq_path = Path('/sys/class/devfreq/dmc/governor')
      if ddr_devfreq_path.exists():
        # Use lubancat exact pattern: userspace governor + set_freq
        self._write_sys_file(str(ddr_devfreq_path), 'userspace')

        # Set DDR frequency using lubancat method
        ddr_setfreq_path = Path('/sys/class/devfreq/dmc/userspace/set_freq')
        if ddr_setfreq_path.exists():
          self._write_sys_file(str(ddr_setfreq_path), '2112000000')  # 2.112GHz

      # Memory management optimization - adjust based on available memory
      memory_gb = self.hardware_capabilities['memory_gb']

      if memory_gb <= 4.0:
        # Conservative settings for 4GB configuration
        vm_optimizations = {
          '/proc/sys/vm/swappiness': '5',  # Very low swap usage
          '/proc/sys/vm/dirty_ratio': '10',  # Lower dirty page ratio
          '/proc/sys/vm/dirty_background_ratio': '3',  # Earlier background writeback
          '/proc/sys/vm/vfs_cache_pressure': '60',  # Slightly higher cache pressure
        }
        print(f"✅ Applying conservative memory settings for {memory_gb}GB RAM")
      else:
        # Standard settings for larger memory configurations
        vm_optimizations = {
          '/proc/sys/vm/swappiness': '10',  # Reduce swap usage
          '/proc/sys/vm/dirty_ratio': '15',  # Reduce dirty page ratio
          '/proc/sys/vm/dirty_background_ratio': '5',  # Background writeback
          '/proc/sys/vm/vfs_cache_pressure': '50',  # Cache pressure
        }
        print(f"✅ Applying standard memory settings for {memory_gb}GB RAM")

      for path, value in vm_optimizations.items():
        if Path(path).exists():
          self._write_sys_file(path, value)

      print("✅ Memory performance optimization applied")

    except Exception as e:
      print(f"⚠️ Memory optimization warning: {e}")

  def _configure_power_management(self):
    """Power management configuration - lubancat pattern"""
    try:
      # GPU frequency scaling
      gpu_devfreq_path = Path('/sys/class/devfreq/fb000000.gpu/governor')
      if gpu_devfreq_path.exists():
        self._write_sys_file(str(gpu_devfreq_path), 'simple_ondemand')

      # NPU frequency optimization - lubancat proven pattern
      if self.hardware_capabilities['npu_available']:
        npu_devfreq_path = Path('/sys/class/devfreq/fdab0000.npu/governor')
        if npu_devfreq_path.exists():
          # Use lubancat exact pattern: userspace governor + set_freq
          self._write_sys_file(str(npu_devfreq_path), 'userspace')

          # Set NPU frequency using lubancat method
          npu_setfreq_path = Path('/sys/class/devfreq/fdab0000.npu/userspace/set_freq')
          if npu_setfreq_path.exists():
            self._write_sys_file(str(npu_setfreq_path), '1000000000')  # 1GHz

      print("✅ Power management configured")

    except Exception as e:
      print(f"⚠️ Power management warning: {e}")

  def _apply_device_optimizations(self):
    """Device-specific optimizations based on variant"""
    if 'LubanCat' in self.device_variant:
      self._apply_lubancat_optimizations()
    else:
      self._apply_generic_rk3588_optimizations()

  def _apply_lubancat_optimizations(self):
    """LubanCat-specific optimizations"""
    try:
      # Optimize for camera and peripheral performance
      self._optimize_io_performance()

      # Configure thermal management for LubanCat board layout
      self._configure_thermal_management()

      print("✅ LubanCat-specific optimizations applied")

    except Exception as e:
      print(f"⚠️ LubanCat optimization warning: {e}")

  def _apply_generic_rk3588_optimizations(self):
    """Generic RK3588 optimizations"""
    try:
      # Basic I/O optimization
      self._optimize_io_performance()
      print("✅ Generic RK3588 optimizations applied")

    except Exception as e:
      print(f"⚠️ Generic RK3588 optimization warning: {e}")

  def _optimize_io_performance(self):
    """I/O performance optimization for camera and peripherals"""
    try:
      # Optimize I2C bus frequency for camera sensors
      i2c_configs = ['/sys/bus/i2c/devices/i2c-3/of_node/clock-frequency', '/sys/bus/i2c/devices/i2c-4/of_node/clock-frequency']

      for i2c_config in i2c_configs:
        if Path(i2c_config).exists():
          # Set to 400KHz for OX03C10 sensors
          self._write_sys_file(i2c_config, '400000')

      print("✅ I/O performance optimized for camera")

    except Exception as e:
      print(f"⚠️ I/O optimization warning: {e}")

  def _configure_thermal_management(self):
    """Configure thermal management for sustained performance"""
    try:
      # Set thermal trip points for graceful throttling
      thermal_zones = ['/sys/class/thermal/thermal_zone0', '/sys/class/thermal/thermal_zone1', '/sys/class/thermal/thermal_zone2']

      for zone_path in thermal_zones:
        zone = Path(zone_path)
        if zone.exists():
          # Set reasonable trip points for automotive use
          trip_point_0 = zone / 'trip_point_0_temp'
          if trip_point_0.exists():
            self._write_sys_file(str(trip_point_0), '75000')  # 75°C warning

      print("✅ Thermal management configured")

    except Exception as e:
      print(f"⚠️ Thermal management warning: {e}")

  def _write_sys_file(self, path: str, value: str):
    """Safely write to system files with error handling"""
    try:
      with open(path, 'w') as f:
        f.write(value)
    except (OSError, IOError):
      # Some files may not be writable, continue silently
      pass
    except Exception as e:
      # Log unexpected errors but continue
      pass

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
    """Initialize RK3588 CAN controllers using hardware helpers."""
    interfaces = self.get_can_interfaces() or self._can_interface_hints
    for interface in interfaces:
      if self.configure_can_interface(interface, self._can_bitrate, fd=False):
        print(f"✅ {interface} initialized: {self._can_bitrate}bps, FD disabled")

  def get_can_bitrate(self) -> int:
    return self._can_bitrate

  def get_can_interfaces(self) -> list[str]:
    interfaces: list[str] = []
    try:
      result = subprocess.run(['ip', 'link', 'show', 'type', 'can'], capture_output=True, text=True, check=True)
      for line in result.stdout.splitlines():
        if ':' in line:
          name = line.split(':', 2)[1].strip()
          if name.startswith('can'):
            interfaces.append(name)
    except subprocess.CalledProcessError:
      pass

    if not interfaces:
      for hint in self._can_interface_hints:
        if os.path.exists(f'/sys/class/net/{hint}'):
          interfaces.append(hint)

    return sorted(set(interfaces))

  def get_can_interface_status(self) -> dict[str, dict[str, bool]]:
    status: dict[str, dict[str, bool]] = {}
    for iface in self.get_can_interfaces():
      try:
        result = subprocess.run(['ip', 'link', 'show', iface], capture_output=True, text=True, check=True)
        up = 'UP' in result.stdout and 'LOWER_UP' in result.stdout
      except subprocess.CalledProcessError:
        up = False
      status[iface] = {'up': up, 'exists': os.path.exists(f'/sys/class/net/{iface}')}
    return status

  def configure_can_interface(self, interface: str, bitrate: int, fd: bool = False) -> bool:
    commands = [
      ['ip', 'link', 'set', interface, 'down'],
      ['ip', 'link', 'set', interface, 'type', 'can', 'bitrate', str(bitrate), 'fd', 'on' if fd else 'off'],
      ['ip', 'link', 'set', interface, 'up'],
    ]
    success = True
    for cmd in commands:
      try:
        subprocess.run(cmd, check=True, capture_output=True)
      except subprocess.CalledProcessError as e:
        stderr = e.stderr.decode(errors='ignore') if e.stderr else ''
        print(f"⚠️ Failed running {' '.join(cmd)}: {stderr}")
        success = False
        break
    return success

  def get_camera_configs(self) -> list[dict[str, str]]:
    env_config = os.getenv("RK3588_CAMERA_CONFIG")
    if env_config:
      configs: list[dict[str, str]] = []
      for entry in env_config.split(';'):
        parts = [p.strip() for p in entry.split(',')]
        if len(parts) >= 4:
          configs.append(
            {
              "msg": parts[0],
              "stream": parts[1],
              "device": parts[2],
              "id": parts[3],
            }
          )
      if configs:
        return configs
    return self._camera_defaults

  def set_gps_power(self, enabled: bool) -> None:
    print(f"ℹ️ GPS power control requested -> {'ON' if enabled else 'OFF'} (no-op on RK3588)")

  def get_sensor_i2c_bus(self) -> int:
    return self._sensor_i2c_bus

  def get_networks(self):
    return None

  def get_camera_config(self):
    """RK3588 dual camera configuration"""
    config = {}
    for cam in self.get_camera_configs():
      if cam['id'] == 'road_camera':
        config['road_camera'] = {
          'device_path': cam['device'],
          'sensor': cam.get('sensor', 'OX03C10'),
          'i2c_addr': 0x6C,
          'mipi_lanes': cam.get('mipi_lanes', 2),
          'mclk': cam.get('mclk', 'MCLK0'),
          'dphy': cam.get('dphy', 0),
        }
      elif cam['id'] == 'wide_camera':
        config['wide_camera'] = {
          'device_path': cam['device'],
          'sensor': cam.get('sensor', 'OX03C10'),
          'i2c_addr': 0x20,
          'mipi_lanes': cam.get('mipi_lanes', 2),
          'mclk': cam.get('mclk', 'MCLK1'),
          'dphy': cam.get('dphy', 0),
        }
      elif cam['id'] == 'stereo_left_camera':
        config['stereo_left'] = {
          'device_path': cam['device'],
          'sensor': cam.get('sensor', 'IMX415'),
          'mipi_lanes': cam.get('mipi_lanes', 4),
          'dphy': cam.get('dphy', 0),
          'baseline_mm': cam.get('baseline_mm', 80.0),
          'lens_focal_mm': cam.get('lens_focal_mm', 2.8),
        }
      elif cam['id'] == 'stereo_right_camera':
        config['stereo_right'] = {
          'device_path': cam['device'],
          'sensor': cam.get('sensor', 'IMX415'),
          'mipi_lanes': cam.get('mipi_lanes', 4),
          'dphy': cam.get('dphy', 1),
          'baseline_mm': cam.get('baseline_mm', 80.0),
          'lens_focal_mm': cam.get('lens_focal_mm', 2.8),
        }
    return config
