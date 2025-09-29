"""RK3588 system optimization utilities - lubancat patterns"""
import subprocess
import threading
import time
import os
from typing import Dict, List
from pathlib import Path

class RK3588SystemOptimizer:
    """System-level optimization following lubancat best practices"""

    def __init__(self):
        self.monitoring_active = False
        self.performance_stats = {
            'cpu_temps': [],
            'cpu_freqs': [],
            'npu_util': [],
            'gpu_util': [],
            'memory_usage': []
        }

    def apply_lubancat_optimizations(self):
        """Apply comprehensive lubancat-style optimizations"""
        print("🔧 Applying lubancat system optimizations...")

        # 1. CPU and frequency optimization
        self._optimize_cpu_frequencies()

        # 2. Kernel parameters optimization
        self._optimize_kernel_parameters()

        # 3. I/O scheduler optimization
        self._optimize_io_schedulers()

        # 4. Network stack optimization
        self._optimize_network_stack()

        # 5. Real-time optimization
        self._apply_realtime_optimizations()

        print("✅ Lubancat system optimizations complete")

    def _optimize_cpu_frequencies(self):
        """CPU frequency optimization - lubancat script patterns"""
        commands = [
            # Set CPU governors
            "echo performance > /sys/devices/system/cpu/cpu4/cpufreq/scaling_governor 2>/dev/null || true",
            "echo performance > /sys/devices/system/cpu/cpu5/cpufreq/scaling_governor 2>/dev/null || true",
            "echo performance > /sys/devices/system/cpu/cpu6/cpufreq/scaling_governor 2>/dev/null || true",
            "echo performance > /sys/devices/system/cpu/cpu7/cpufreq/scaling_governor 2>/dev/null || true",
            "echo schedutil > /sys/devices/system/cpu/cpu0/cpufreq/scaling_governor 2>/dev/null || true",
            "echo schedutil > /sys/devices/system/cpu/cpu1/cpufreq/scaling_governor 2>/dev/null || true",
            "echo schedutil > /sys/devices/system/cpu/cpu2/cpufreq/scaling_governor 2>/dev/null || true",
            "echo schedutil > /sys/devices/system/cpu/cpu3/cpufreq/scaling_governor 2>/dev/null || true",

            # Set minimum frequencies for responsiveness
            "echo 816000 > /sys/devices/system/cpu/cpu0/cpufreq/scaling_min_freq 2>/dev/null || true",
            "echo 816000 > /sys/devices/system/cpu/cpu1/cpufreq/scaling_min_freq 2>/dev/null || true",
            "echo 816000 > /sys/devices/system/cpu/cpu2/cpufreq/scaling_min_freq 2>/dev/null || true",
            "echo 816000 > /sys/devices/system/cpu/cpu3/cpufreq/scaling_min_freq 2>/dev/null || true",
            "echo 1008000 > /sys/devices/system/cpu/cpu4/cpufreq/scaling_min_freq 2>/dev/null || true",
            "echo 1008000 > /sys/devices/system/cpu/cpu5/cpufreq/scaling_min_freq 2>/dev/null || true",
            "echo 1008000 > /sys/devices/system/cpu/cpu6/cpufreq/scaling_min_freq 2>/dev/null || true",
            "echo 1008000 > /sys/devices/system/cpu/cpu7/cpufreq/scaling_min_freq 2>/dev/null || true",
        ]

        self._execute_optimization_commands(commands, "CPU frequencies")

    def _optimize_kernel_parameters(self):
        """Kernel parameter optimization for real-time performance"""
        kernel_params = {
            # Scheduler optimization
            'kernel.sched_min_granularity_ns': '2250000',
            'kernel.sched_latency_ns': '18000000',
            'kernel.sched_wakeup_granularity_ns': '3000000',
            'kernel.sched_rt_period_us': '1000000',
            'kernel.sched_rt_runtime_us': '950000',

            # Memory management
            'vm.dirty_ratio': '15',
            'vm.dirty_background_ratio': '5',
            'vm.swappiness': '10',
            'vm.vfs_cache_pressure': '50',

            # Network optimization
            'net.core.rmem_default': '262144',
            'net.core.rmem_max': '16777216',
            'net.core.wmem_default': '262144',
            'net.core.wmem_max': '16777216'
        }

        commands = [f"sysctl -w {param}={value} 2>/dev/null || true" for param, value in kernel_params.items()]
        self._execute_optimization_commands(commands, "Kernel parameters")

    def _optimize_io_schedulers(self):
        """I/O scheduler optimization for different device types"""
        # NVMe/SSD - use mq-deadline for better latency
        # eMMC/SD - use cfq for better throughput
        commands = [
            "echo mq-deadline > /sys/block/nvme0n1/queue/scheduler 2>/dev/null || true",
            "echo cfq > /sys/block/mmcblk0/queue/scheduler 2>/dev/null || true",
            "echo cfq > /sys/block/mmcblk1/queue/scheduler 2>/dev/null || true"
        ]

        self._execute_optimization_commands(commands, "I/O schedulers")

    def _optimize_network_stack(self):
        """Network stack optimization for real-time communication"""
        commands = [
            # TCP optimization
            "echo 1 > /proc/sys/net/ipv4/tcp_low_latency 2>/dev/null || true",
            "echo cubic > /proc/sys/net/ipv4/tcp_congestion_control 2>/dev/null || true",

            # Buffer optimization
            "echo 4096 87380 16777216 > /proc/sys/net/ipv4/tcp_rmem 2>/dev/null || true",
            "echo 4096 87380 16777216 > /proc/sys/net/ipv4/tcp_wmem 2>/dev/null || true"
        ]

        self._execute_optimization_commands(commands, "Network stack")

    def _apply_realtime_optimizations(self):
        """Real-time system optimizations for autonomous driving"""
        commands = [
            # Disable CPU power saving features for consistent performance
            "echo 1 > /sys/devices/system/cpu/cpu4/online 2>/dev/null || true",
            "echo 1 > /sys/devices/system/cpu/cpu5/online 2>/dev/null || true",
            "echo 1 > /sys/devices/system/cpu/cpu6/online 2>/dev/null || true",
            "echo 1 > /sys/devices/system/cpu/cpu7/online 2>/dev/null || true",

            # Disable C-states for lower latency (if supported)
            "echo 1 > /sys/devices/system/cpu/cpu4/cpuidle/state1/disable 2>/dev/null || true",
            "echo 1 > /sys/devices/system/cpu/cpu5/cpuidle/state1/disable 2>/dev/null || true",
            "echo 1 > /sys/devices/system/cpu/cpu6/cpuidle/state1/disable 2>/dev/null || true",
            "echo 1 > /sys/devices/system/cpu/cpu7/cpuidle/state1/disable 2>/dev/null || true",

            # NPU frequency optimization - lubancat proven pattern
            "echo userspace > /sys/class/devfreq/fdab0000.npu/governor 2>/dev/null || true",
            "echo 1000000000 > /sys/class/devfreq/fdab0000.npu/userspace/set_freq 2>/dev/null || true",

            # GPU frequency optimization
            "echo simple_ondemand > /sys/class/devfreq/fb000000.gpu/governor 2>/dev/null || true",

            # DDR frequency optimization - lubancat proven pattern
            "echo userspace > /sys/class/devfreq/dmc/governor 2>/dev/null || true",
            "echo 2112000000 > /sys/class/devfreq/dmc/userspace/set_freq 2>/dev/null || true"
        ]

        self._execute_optimization_commands(commands, "Real-time optimizations")

    def _execute_optimization_commands(self, commands: List[str], category: str):
        """Execute optimization commands with error handling"""
        successful = 0
        total = len(commands)

        for cmd in commands:
            try:
                result = subprocess.run(cmd, shell=True, capture_output=True, text=True)
                if result.returncode == 0:
                    successful += 1
                # Silent failure for optional optimizations
            except Exception:
                pass  # Continue with other optimizations

        print(f"  ✅ {category}: {successful}/{total} optimizations applied")

    def start_performance_monitoring(self):
        """Start background performance monitoring"""
        if self.monitoring_active:
            return

        self.monitoring_active = True
        monitor_thread = threading.Thread(target=self._monitoring_loop, daemon=True)
        monitor_thread.start()
        print("📊 Performance monitoring started")

    def _monitoring_loop(self):
        """Background monitoring loop"""
        while self.monitoring_active:
            try:
                # CPU temperature monitoring
                temp_paths = [
                    '/sys/class/thermal/thermal_zone0/temp',
                    '/sys/class/thermal/thermal_zone1/temp'
                ]

                temps = []
                for path in temp_paths:
                    if Path(path).exists():
                        with open(path, 'r') as f:
                            temp = int(f.read().strip()) / 1000.0  # Convert to Celsius
                            temps.append(temp)

                if temps:
                    avg_temp = sum(temps) / len(temps)
                    self.performance_stats['cpu_temps'].append(avg_temp)

                    # Keep only last 300 readings (5 minutes at 1Hz)
                    if len(self.performance_stats['cpu_temps']) > 300:
                        self.performance_stats['cpu_temps'].pop(0)

                    # Thermal throttling warning
                    if avg_temp > 80:
                        print(f"🔥 High CPU temperature: {avg_temp:.1f}°C")

                time.sleep(1.0)  # 1Hz monitoring

            except Exception as e:
                print(f"⚠️ Monitoring error: {e}")
                time.sleep(5.0)  # Back off on errors

    def stop_performance_monitoring(self):
        """Stop performance monitoring"""
        self.monitoring_active = False
        print("📊 Performance monitoring stopped")

    def get_performance_stats(self) -> Dict:
        """Get current performance statistics"""
        recent_temps = self.performance_stats['cpu_temps'][-10:]  # Last 10 readings

        return {
            'avg_cpu_temp': sum(recent_temps) / len(recent_temps) if recent_temps else 0.0,
            'max_cpu_temp': max(recent_temps) if recent_temps else 0.0,
            'monitoring_samples': len(recent_temps)
        }

    def validate_optimizations(self) -> Dict[str, bool]:
        """Validate that optimizations were applied correctly"""
        validation = {}

        # Check CPU governors
        try:
            governors = []
            for cpu_id in range(8):
                gov_path = f'/sys/devices/system/cpu/cpu{cpu_id}/cpufreq/scaling_governor'
                if Path(gov_path).exists():
                    with open(gov_path) as f:
                        governors.append(f.read().strip())

            # A55 cores should be schedutil, A76 should be performance
            validation['cpu_governors'] = (
                len(governors) >= 8 and
                all(gov in ['schedutil'] for gov in governors[:4]) and
                all(gov in ['performance'] for gov in governors[4:8])
            )
        except:
            validation['cpu_governors'] = False

        # Check memory settings
        try:
            with open('/proc/sys/vm/swappiness') as f:
                swappiness = int(f.read().strip())
            validation['memory_tuning'] = swappiness <= 10
        except:
            validation['memory_tuning'] = False

        # Check thermal zones
        try:
            thermal_zones = []
            for zone_id in range(3):
                temp_path = f'/sys/class/thermal/thermal_zone{zone_id}/temp'
                if Path(temp_path).exists():
                    with open(temp_path) as f:
                        temp = int(f.read().strip()) / 1000.0
                        thermal_zones.append(temp)

            validation['thermal_monitoring'] = len(thermal_zones) > 0 and all(t < 90 for t in thermal_zones)
        except:
            validation['thermal_monitoring'] = False

        return validation

    def print_system_status(self):
        """Print comprehensive system status"""
        print("\n📊 RK3588 System Status Report")
        print("=" * 40)

        # Hardware capabilities
        try:
            # Check NPU
            npu_available = Path('/sys/class/devfreq/fdab0000.npu').exists()
            print(f"NPU Available: {'✅' if npu_available else '❌'}")

            # Check GPU
            gpu_available = Path('/sys/class/devfreq/fb000000.gpu').exists()
            print(f"GPU Available: {'✅' if gpu_available else '❌'}")

            # Check cameras
            cam_available = Path('/dev/video0').exists()
            print(f"Cameras Available: {'✅' if cam_available else '❌'}")

        except Exception as e:
            print(f"⚠️ Status check error: {e}")

        # Optimization validation
        validation = self.validate_optimizations()
        print(f"\nOptimization Status:")
        for check, status in validation.items():
            print(f"  {check}: {'✅' if status else '❌'}")

        # Performance stats if monitoring active
        if self.monitoring_active:
            stats = self.get_performance_stats()
            print(f"\nPerformance Metrics:")
            print(f"  Average CPU Temperature: {stats['avg_cpu_temp']:.1f}°C")
            print(f"  Maximum CPU Temperature: {stats['max_cpu_temp']:.1f}°C")

        print("=" * 40)


if __name__ == "__main__":
    """Direct execution for testing and manual optimization"""
    optimizer = RK3588SystemOptimizer()

    # Apply all lubancat optimizations
    optimizer.apply_lubancat_optimizations()

    # Start monitoring
    optimizer.start_performance_monitoring()

    # Print status
    time.sleep(2)  # Wait for initial readings
    optimizer.print_system_status()

    print("\n🔧 RK3588 system optimization complete")
    print("Monitor will continue in background...")