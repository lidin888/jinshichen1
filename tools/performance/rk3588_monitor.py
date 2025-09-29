"""RK3588 performance monitoring - lubancat + sunnypilot-pc patterns"""
import psutil
import time
import threading
import json
from pathlib import Path
from typing import Dict, List, Optional

class RK3588PerformanceMonitor:
    """Comprehensive performance monitoring for RK3588"""

    def __init__(self):
        self.monitoring = False
        self.stats = {
            'system': [],
            'camera': [],
            'npu': [],
            'thermal': []
        }
        self.monitoring_threads = []

    def start_monitoring(self):
        """Start comprehensive monitoring"""
        if self.monitoring:
            print("⚠️ Monitoring already active")
            return

        self.monitoring = True

        # Start monitoring threads
        threads = [
            threading.Thread(target=self._monitor_system, daemon=True, name="system_monitor"),
            threading.Thread(target=self._monitor_thermal, daemon=True, name="thermal_monitor"),
            threading.Thread(target=self._monitor_npu, daemon=True, name="npu_monitor")
        ]

        for thread in threads:
            thread.start()
            self.monitoring_threads.append(thread)

        print("📊 RK3588 performance monitoring started")

    def _monitor_system(self):
        """Monitor system performance - lubancat pattern"""
        while self.monitoring:
            try:
                stats = {
                    'timestamp': time.time(),
                    'cpu_percent': psutil.cpu_percent(interval=1),
                    'cpu_per_core': psutil.cpu_percent(interval=1, percpu=True),
                    'memory_percent': psutil.virtual_memory().percent,
                    'memory_available_gb': psutil.virtual_memory().available / (1024**3),
                    'disk_usage_percent': psutil.disk_usage('/').percent
                }

                # Add CPU frequencies
                cpu_freqs = {}
                for i in range(8):  # RK3588 has 8 cores
                    freq_path = Path(f'/sys/devices/system/cpu/cpu{i}/cpufreq/scaling_cur_freq')
                    if freq_path.exists():
                        try:
                            with open(freq_path) as f:
                                cpu_freqs[f'cpu{i}_freq_mhz'] = int(f.read().strip()) // 1000
                        except:
                            cpu_freqs[f'cpu{i}_freq_mhz'] = 0

                stats.update(cpu_freqs)

                # Add governor information
                governors = {}
                for i in range(8):
                    gov_path = Path(f'/sys/devices/system/cpu/cpu{i}/cpufreq/scaling_governor')
                    if gov_path.exists():
                        try:
                            with open(gov_path) as f:
                                governors[f'cpu{i}_governor'] = f.read().strip()
                        except:
                            governors[f'cpu{i}_governor'] = 'unknown'

                stats.update(governors)
                self.stats['system'].append(stats)

                # Keep last 300 readings (5 minutes at 1Hz)
                if len(self.stats['system']) > 300:
                    self.stats['system'].pop(0)

            except Exception as e:
                print(f"System monitoring error: {e}")

            time.sleep(1)

    def _monitor_thermal(self):
        """Monitor thermal performance - lubancat pattern"""
        thermal_zones = [
            '/sys/class/thermal/thermal_zone0/temp',
            '/sys/class/thermal/thermal_zone1/temp',
            '/sys/class/thermal/thermal_zone2/temp'
        ]

        while self.monitoring:
            try:
                temps = {}
                for i, zone_path in enumerate(thermal_zones):
                    zone_file = Path(zone_path)
                    if zone_file.exists():
                        try:
                            with open(zone_file) as f:
                                temp_c = int(f.read().strip()) / 1000.0
                                temps[f'thermal_zone_{i}_c'] = temp_c
                        except:
                            temps[f'thermal_zone_{i}_c'] = 0.0

                if temps:
                    temps['timestamp'] = time.time()
                    temps['max_temp_c'] = max([v for k, v in temps.items() if k != 'timestamp'])
                    self.stats['thermal'].append(temps)

                    # Keep last 300 readings
                    if len(self.stats['thermal']) > 300:
                        self.stats['thermal'].pop(0)

                    # Thermal warnings
                    if temps['max_temp_c'] > 85:
                        print(f"🔥 CRITICAL TEMPERATURE WARNING: {temps['max_temp_c']:.1f}°C")
                    elif temps['max_temp_c'] > 80:
                        print(f"🌡️  High temperature warning: {temps['max_temp_c']:.1f}°C")

            except Exception as e:
                print(f"Thermal monitoring error: {e}")

            time.sleep(2)  # Thermal monitoring every 2 seconds

    def _monitor_npu(self):
        """Monitor NPU performance"""
        npu_freq_path = Path('/sys/class/devfreq/fdab0000.npu/cur_freq')
        npu_util_path = Path('/sys/class/devfreq/fdab0000.npu/load')

        while self.monitoring:
            try:
                npu_stats = {'timestamp': time.time()}

                # NPU frequency
                if npu_freq_path.exists():
                    try:
                        with open(npu_freq_path) as f:
                            npu_stats['npu_freq_mhz'] = int(f.read().strip()) // 1000000
                    except:
                        npu_stats['npu_freq_mhz'] = 0
                else:
                    npu_stats['npu_freq_mhz'] = 0

                # NPU utilization
                if npu_util_path.exists():
                    try:
                        with open(npu_util_path) as f:
                            npu_stats['npu_util_percent'] = int(f.read().strip())
                    except:
                        npu_stats['npu_util_percent'] = 0
                else:
                    npu_stats['npu_util_percent'] = 0

                self.stats['npu'].append(npu_stats)

                # Keep last 300 readings
                if len(self.stats['npu']) > 300:
                    self.stats['npu'].pop(0)

            except Exception as e:
                print(f"NPU monitoring error: {e}")

            time.sleep(5)  # NPU monitoring every 5 seconds

    def stop_monitoring(self):
        """Stop all monitoring"""
        self.monitoring = False
        print("📊 Performance monitoring stopped")

        # Wait for threads to finish
        for thread in self.monitoring_threads:
            if thread.is_alive():
                thread.join(timeout=2)

        self.monitoring_threads.clear()

    def get_performance_report(self) -> dict:
        """Generate performance report - sunnypilot-pc pattern"""
        if not self.stats['system']:
            return {'error': 'No performance data available'}

        # Recent stats (last 30 seconds)
        recent_system = self.stats['system'][-30:]
        recent_thermal = self.stats['thermal'][-15:]
        recent_npu = self.stats['npu'][-6:]

        report = {
            'timestamp': time.time(),
            'system': {
                'avg_cpu_percent': sum(s['cpu_percent'] for s in recent_system) / len(recent_system),
                'avg_memory_percent': sum(s['memory_percent'] for s in recent_system) / len(recent_system),
                'current_memory_available_gb': recent_system[-1]['memory_available_gb'] if recent_system else 0
            },
            'thermal': {
                'current_max_temp_c': recent_thermal[-1]['max_temp_c'] if recent_thermal else 0,
                'avg_max_temp_c': sum(t['max_temp_c'] for t in recent_thermal) / len(recent_thermal) if recent_thermal else 0
            },
            'npu': {
                'current_freq_mhz': recent_npu[-1]['npu_freq_mhz'] if recent_npu else 0,
                'avg_util_percent': sum(n['npu_util_percent'] for n in recent_npu) / len(recent_npu) if recent_npu else 0
            },
            'status': self._get_system_status()
        }

        return report

    def _get_system_status(self) -> str:
        """Get overall system status"""
        if not self.stats['system'] or not self.stats['thermal']:
            return 'UNKNOWN'

        recent_system = self.stats['system'][-5:]
        recent_thermal = self.stats['thermal'][-3:]

        # Calculate averages
        avg_cpu = sum(s['cpu_percent'] for s in recent_system) / len(recent_system)
        avg_memory = sum(s['memory_percent'] for s in recent_system) / len(recent_system)
        current_temp = recent_thermal[-1]['max_temp_c'] if recent_thermal else 0

        # Check thresholds
        cpu_high = avg_cpu > 80
        memory_high = avg_memory > 85
        temp_critical = current_temp > 85
        temp_high = current_temp > 75

        if temp_critical:
            return 'THERMAL_CRITICAL'
        elif temp_high:
            return 'THERMAL_WARNING'
        elif cpu_high and memory_high:
            return 'RESOURCE_STRESS'
        elif cpu_high or memory_high:
            return 'MODERATE_LOAD'
        else:
            return 'OPTIMAL'

    def save_performance_log(self, filepath: str):
        """Save performance data to file"""
        log_data = {
            'metadata': {
                'generated_at': time.time(),
                'monitoring_duration': len(self.stats['system']),
                'sample_interval': '1s system, 2s thermal, 5s npu'
            },
            'stats': self.stats
        }

        with open(filepath, 'w') as f:
            json.dump(log_data, f, indent=2)
        print(f"📊 Performance log saved: {filepath}")

    def print_live_status(self):
        """Print live status report"""
        report = self.get_performance_report()

        if 'error' in report:
            print(f"❌ {report['error']}")
            return

        print("\n" + "="*50)
        print("🖥️  RK3588 LIVE PERFORMANCE STATUS")
        print("="*50)

        # System metrics
        sys_stats = report['system']
        print(f"CPU Usage:     {sys_stats['avg_cpu_percent']:.1f}%")
        print(f"Memory Usage:  {sys_stats['avg_memory_percent']:.1f}% ({sys_stats['current_memory_available_gb']:.1f}GB free)")

        # Thermal metrics
        thermal_stats = report['thermal']
        print(f"Temperature:   {thermal_stats['current_max_temp_c']:.1f}°C (avg: {thermal_stats['avg_max_temp_c']:.1f}°C)")

        # NPU metrics
        npu_stats = report['npu']
        print(f"NPU Frequency: {npu_stats['current_freq_mhz']}MHz")
        print(f"NPU Usage:     {npu_stats['avg_util_percent']:.1f}%")

        # Overall status
        status = report['status']
        status_emoji = {
            'OPTIMAL': '✅',
            'MODERATE_LOAD': '⚠️',
            'RESOURCE_STRESS': '🔴',
            'THERMAL_WARNING': '🌡️',
            'THERMAL_CRITICAL': '🔥',
            'UNKNOWN': '❓'
        }
        print(f"Status:        {status_emoji.get(status, '❓')} {status}")

        # CPU frequency details
        if self.stats['system']:
            latest_system = self.stats['system'][-1]
            print("\nCPU Details:")
            print(f"  A55 Cores (0-3): ", end="")
            for i in range(4):
                freq = latest_system.get(f'cpu{i}_freq_mhz', 0)
                gov = latest_system.get(f'cpu{i}_governor', 'unknown')
                print(f"{freq}MHz({gov}) ", end="")
            print()

            print(f"  A76 Cores (4-7): ", end="")
            for i in range(4, 8):
                freq = latest_system.get(f'cpu{i}_freq_mhz', 0)
                gov = latest_system.get(f'cpu{i}_governor', 'unknown')
                print(f"{freq}MHz({gov}) ", end="")
            print()

        print("="*50)

    def run_continuous_monitoring(self, duration_seconds: Optional[int] = None):
        """Run continuous monitoring with live updates"""
        self.start_monitoring()

        try:
            start_time = time.time()
            while True:
                time.sleep(10)  # Update every 10 seconds
                self.print_live_status()

                if duration_seconds and (time.time() - start_time) > duration_seconds:
                    break

        except KeyboardInterrupt:
            print("\n🛑 Monitoring stopped by user")
        finally:
            self.stop_monitoring()

    def benchmark_system_performance(self) -> Dict:
        """Run a comprehensive system benchmark"""
        print("🔧 Starting RK3588 system benchmark...")

        self.start_monitoring()
        time.sleep(5)  # Initial stabilization

        # CPU stress test
        print("  Testing CPU performance...")
        import subprocess
        try:
            # Light CPU stress for 10 seconds
            stress_proc = subprocess.Popen(['stress-ng', '--cpu', '4', '--timeout', '10s'],
                                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            stress_proc.wait()
        except:
            # Fallback if stress-ng not available
            print("  ⚠️ stress-ng not available, using Python CPU load")
            import concurrent.futures

            def cpu_load():
                end_time = time.time() + 10
                while time.time() < end_time:
                    sum(i*i for i in range(10000))

            with concurrent.futures.ThreadPoolExecutor(max_workers=4) as executor:
                futures = [executor.submit(cpu_load) for _ in range(4)]
                concurrent.futures.wait(futures)

        time.sleep(5)  # Recovery period

        # Collect benchmark results
        report = self.get_performance_report()

        benchmark_results = {
            'benchmark_timestamp': time.time(),
            'cpu_performance': {
                'peak_cpu_usage': report['system']['avg_cpu_percent'],
                'thermal_impact': report['thermal']['current_max_temp_c']
            },
            'system_stability': {
                'status': report['status'],
                'memory_pressure': report['system']['avg_memory_percent']
            },
            'hardware_optimization': {
                'npu_available': report['npu']['current_freq_mhz'] > 0,
                'thermal_management': report['thermal']['current_max_temp_c'] < 85
            }
        }

        self.stop_monitoring()
        print("✅ Benchmark complete")

        return benchmark_results


def main():
    """Main function for command-line usage"""
    import argparse

    parser = argparse.ArgumentParser(description='RK3588 Performance Monitor')
    parser.add_argument('--duration', type=int, help='Monitoring duration in seconds')
    parser.add_argument('--benchmark', action='store_true', help='Run system benchmark')
    parser.add_argument('--save-log', type=str, help='Save performance log to file')

    args = parser.parse_args()

    monitor = RK3588PerformanceMonitor()

    if args.benchmark:
        results = monitor.benchmark_system_performance()
        print("\n📊 Benchmark Results:")
        print(json.dumps(results, indent=2))

        if args.save_log:
            with open(args.save_log, 'w') as f:
                json.dump(results, f, indent=2)
            print(f"📊 Benchmark saved to: {args.save_log}")
    else:
        try:
            monitor.run_continuous_monitoring(args.duration)

            if args.save_log:
                monitor.save_performance_log(args.save_log)

        except KeyboardInterrupt:
            print("\n🛑 Monitoring interrupted")
        finally:
            if args.save_log and not args.benchmark:
                monitor.save_performance_log(args.save_log)


if __name__ == "__main__":
    main()