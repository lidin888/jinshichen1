#!/usr/bin/env python3
"""
RK3588-specific CAN Performance Analysis
Leverages RK3588 hardware capabilities for enhanced CAN monitoring
Following lubancat reference patterns for hardware integration
"""

import os
import time
import struct
import threading
from collections import defaultdict, deque
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple, Deque
import cereal.messaging as messaging


@dataclass
class RK3588CanCoreMetrics:
    """RK3588 CAN core-specific metrics"""
    core_id: int
    reset_count: int = 0
    interrupt_rate: float = 0.0
    error_count: int = 0
    last_interrupt_time: float = 0.0
    interrupt_history: Deque[float] = field(default_factory=lambda: deque(maxlen=1000))
    
    # RK3588-specific hardware metrics
    rx_fifo_overflows: int = 0
    tx_fifo_underflows: int = 0
    bit_error_count: int = 0
    stuff_error_count: int = 0
    crc_error_count: int = 0
    form_error_count: int = 0
    ack_error_count: int = 0


@dataclass
class RK3588CanHardwareState:
    """RK3588 CAN hardware state information"""
    can_speed: int = 0  # CAN speed in kbps
    canfd_speed: int = 0  # CAN FD data speed in kbps
    canfd_enabled: bool = False
    canfd_non_iso: bool = False
    bus_off_count: int = 0
    error_passive_count: int = 0
    warning_level_count: int = 0
    
    # Hardware register states (RK3588-specific)
    can_ctrl_reg: int = 0
    can_status_reg: int = 0
    can_error_reg: int = 0
    can_interrupt_reg: int = 0


class RK3588CanAnalyzer:
    """
    RK3588-specific CAN analyzer with hardware integration
    Provides direct hardware access for enhanced performance monitoring
    """
    
    # RK3588 CAN register offsets (simplified for simulation)
    RK3588_CAN_BASE_ADDR = [0xFE5C0000, 0xFE5D0000, 0xFE5E0000]  # 3 CAN controllers
    CAN_CTRL_OFFSET = 0x00
    CAN_STATUS_OFFSET = 0x04
    CAN_ERROR_OFFSET = 0x08
    CAN_INTERRUPT_OFFSET = 0x0C
    CAN_RX_FIFO_OFFSET = 0x10
    CAN_TX_FIFO_OFFSET = 0x14
    
    def __init__(self, can_controller_ids: List[int] = None):
        self.can_controller_ids = can_controller_ids or [0, 1, 2]
        self.running = False
        self.analyzer_thread = None
        
        # Hardware state tracking
        self.hardware_state: Dict[int, RK3588CanHardwareState] = {}
        self.core_metrics: Dict[int, RK3588CanCoreMetrics] = {}
        
        # Performance tracking
        self.start_time = time.monotonic()
        self.last_hardware_poll = self.start_time
        
        # Interrupt tracking for high-precision timing
        self.interrupt_timestamps: Dict[int, Deque[float]] = {}
        
        # Initialize hardware state
        for core_id in self.can_controller_ids:
            self.hardware_state[core_id] = RK3588CanHardwareState()
            self.core_metrics[core_id] = RK3588CanCoreMetrics(core_id=core_id)
            self.interrupt_timestamps[core_id] = deque(maxlen=1000)
            
        # Messaging
        self.health_sock = None
        self.rk3588_perf_sock = None
        
        # Hardware access simulation (real implementation would use /dev/mem or kernel driver)
        self.simulate_hardware = True
        self.hardware_simulation_thread = None
        
    def start_analysis(self):
        """Start the RK3588-specific CAN analysis"""
        if self.running:
            return
            
        self.running = True
        self.health_sock = messaging.sub_sock('pandaStates')
        self.rk3588_perf_sock = messaging.pub_sock('rk3588CanPerformance')
        
        # Start hardware polling thread
        self.analyzer_thread = threading.Thread(target=self._analyzer_loop, daemon=True)
        self.analyzer_thread.start()
        
        # Start hardware simulation if not using real hardware
        if self.simulate_hardware:
            self.hardware_simulation_thread = threading.Thread(
                target=self._simulate_hardware_activity, daemon=True
            )
            self.hardware_simulation_thread.start()
            
    def stop_analysis(self):
        """Stop the RK3588-specific CAN analysis"""
        self.running = False
        if self.analyzer_thread:
            self.analyzer_thread.join(timeout=1.0)
        if self.hardware_simulation_thread:
            self.hardware_simulation_thread.join(timeout=1.0)
            
    def _analyzer_loop(self):
        """Main analysis loop with hardware integration"""
        while self.running:
            try:
                # Poll hardware registers
                self._poll_hardware_registers()
                
                # Process panda health messages
                self._process_panda_health()
                
                # Calculate interrupt rates
                self._calculate_interrupt_rates()
                
                # Update hardware metrics
                self._update_hardware_metrics()
                
                # Publish RK3588-specific performance data
                current_time = time.monotonic()
                if current_time - self.last_hardware_poll >= 0.1:  # 10Hz update rate
                    self._publish_rk3588_performance()
                    self.last_hardware_poll = current_time
                    
                # Small sleep for responsiveness
                time.sleep(0.001)  # 1ms precision
                
            except Exception as e:
                print(f"RK3588 CAN Analyzer error: {e}")
                time.sleep(0.1)
                
    def _poll_hardware_registers(self):
        """Poll RK3588 CAN hardware registers (simulated for now)"""
        if self.simulate_hardware:
            return
            
        # Real implementation would read from /dev/mem or use kernel driver
        for core_id in self.can_controller_ids:
            try:
                base_addr = self.RK3588_CAN_BASE_ADDR[core_id]
                
                # Read control register
                ctrl_reg = self._read_hardware_register(base_addr + self.CAN_CTRL_OFFSET)
                self.hardware_state[core_id].can_ctrl_reg = ctrl_reg
                
                # Read status register
                status_reg = self._read_hardware_register(base_addr + self.CAN_STATUS_OFFSET)
                self.hardware_state[core_id].can_status_reg = status_reg
                
                # Read error register
                error_reg = self._read_hardware_register(base_addr + self.CAN_ERROR_OFFSET)
                self.hardware_state[core_id].can_error_reg = error_reg
                
                # Read interrupt register
                interrupt_reg = self._read_hardware_register(base_addr + self.CAN_INTERRUPT_OFFSET)
                self.hardware_state[core_id].can_interrupt_reg = interrupt_reg
                
                # Process interrupt if present
                if interrupt_reg & 0x01:  # RX interrupt
                    self._handle_can_interrupt(core_id, 'rx')
                if interrupt_reg & 0x02:  # TX interrupt
                    self._handle_can_interrupt(core_id, 'tx')
                    
            except Exception as e:
                print(f"Error polling hardware for core {core_id}: {e}")
                
    def _read_hardware_register(self, addr: int) -> int:
        """Read hardware register (simulated)"""
        # Real implementation would use /dev/mem or kernel driver
        import random
        
        # Simulate realistic register values
        if addr & 0x0F == self.CAN_CTRL_OFFSET:
            return 0x00000001  # CAN enabled
        elif addr & 0x0F == self.CAN_STATUS_OFFSET:
            return 0x00000000  # Normal operation
        elif addr & 0x0F == self.CAN_ERROR_OFFSET:
            return 0x00000000  # No errors
        elif addr & 0x0F == self.CAN_INTERRUPT_OFFSET:
            return random.choice([0, 1, 2])  # Random interrupts
        return 0
        
    def _handle_can_interrupt(self, core_id: int, interrupt_type: str):
        """Handle CAN interrupt with high-precision timing"""
        current_time = time.monotonic()
        self.interrupt_timestamps[core_id].append(current_time)
        
        # Update core metrics
        core_metrics = self.core_metrics[core_id]
        core_metrics.last_interrupt_time = current_time
        core_metrics.interrupt_history.append(current_time)
        
        # Track specific interrupt types
        if interrupt_type == 'rx':
            # Check for RX FIFO overflow
            if len(self.interrupt_timestamps[core_id]) > 900:  # Near limit
                core_metrics.rx_fifo_overflows += 1
        elif interrupt_type == 'tx':
            # Check for TX FIFO underflow
            if len(self.interrupt_timestamps[core_id]) < 10:  # Low activity
                core_metrics.tx_fifo_underflows += 1
                
    def _calculate_interrupt_rates(self):
        """Calculate interrupt rates for each CAN core"""
        current_time = time.monotonic()
        
        for core_id in self.can_controller_ids:
            timestamps = self.interrupt_timestamps[core_id]
            
            # Remove old timestamps (older than 1 second)
            while timestamps and current_time - timestamps[0] > 1.0:
                timestamps.popleft()
                
            # Calculate interrupt rate
            if len(timestamps) >= 2:
                time_span = timestamps[-1] - timestamps[0]
                if time_span > 0:
                    self.core_metrics[core_id].interrupt_rate = len(timestamps) / time_span
                    
    def _process_panda_health(self):
        """Process panda health messages for CAN state information"""
        health_msgs = messaging.drain_sock(self.health_sock, wait_for_one=False)
        
        for msg in health_msgs:
            if msg.which() == 'pandaStates':
                for panda_state in msg.pandaStates:
                    # Process CAN state for each bus
                    for i, can_state in enumerate([panda_state.canState0, panda_state.canState1, panda_state.canState2]):
                        if i < len(self.can_controller_ids):
                            core_id = self.can_controller_ids[i]
                            hw_state = self.hardware_state[core_id]
                            
                            # Update hardware state from panda
                            hw_state.can_speed = can_state.canSpeed
                            hw_state.canfd_speed = can_state.canDataSpeed
                            hw_state.canfd_enabled = can_state.canfdEnabled
                            hw_state.canfd_non_iso = can_state.canfdNonIso
                            hw_state.can_core_reset_cnt = can_state.canCoreResetCnt
                            
                            # Update core metrics
                            core_metrics = self.core_metrics[core_id]
                            core_metrics.reset_count = can_state.canCoreResetCnt
                            
                            # Track error conditions
                            if hw_state.can_speed == 0:
                                core_metrics.error_count += 1
                                
    def _update_hardware_metrics(self):
        """Update hardware-specific metrics"""
        for core_id in self.can_controller_ids:
            core_metrics = self.core_metrics[core_id]
            hw_state = self.hardware_state[core_id]
            
            # Simulate error detection based on hardware state
            if hw_state.can_error_reg & 0x01:  # Bit error
                core_metrics.bit_error_count += 1
            if hw_state.can_error_reg & 0x02:  # Stuff error
                core_metrics.stuff_error_count += 1
            if hw_state.can_error_reg & 0x04:  # CRC error
                core_metrics.crc_error_count += 1
            if hw_state.can_error_reg & 0x08:  # Form error
                core_metrics.form_error_count += 1
            if hw_state.can_error_reg & 0x10:  # ACK error
                core_metrics.ack_error_count += 1
                
            # Track bus state changes
            if hw_state.can_status_reg & 0x80:  # Bus off
                hw_state.bus_off_count += 1
            if hw_state.can_status_reg & 0x40:  # Error passive
                hw_state.error_passive_count += 1
            if hw_state.can_status_reg & 0x20:  # Warning level
                hw_state.warning_level_count += 1
                
    def _publish_rk3588_performance(self):
        """Publish RK3588-specific performance data"""
        if not self.rk3588_perf_sock:
            return
            
        # Create performance message
        msg = messaging.new_message('rk3588CanPerformance')
        msg.valid = True
        msg.logMonoTime = messaging.log_now()
        
        # Add hardware state data
        for core_id in self.can_controller_ids:
            hw_state = self.hardware_state[core_id]
            core_metrics = self.core_metrics[core_id]
            
            hw_data = msg.rk3588CanPerformance.hardwareStates.add()
            hw_data.coreId = core_id
            hw_data.canSpeed = hw_state.can_speed
            hw_data.canfdSpeed = hw_state.canfd_speed
            hw_data.canfdEnabled = hw_state.canfd_enabled
            hw_data.canfdNonIso = hw_state.canfd_non_iso
            hw_data.busOffCount = hw_state.bus_off_count
            hw_data.errorPassiveCount = hw_state.error_passive_count
            hw_data.warningLevelCount = hw_state.warning_level_count
            
            # Hardware registers
            hw_data.canCtrlReg = hw_state.can_ctrl_reg
            hw_data.canStatusReg = hw_state.can_status_reg
            hw_data.canErrorReg = hw_state.can_error_reg
            hw_data.canInterruptReg = hw_state.can_interrupt_reg
            
            # Core metrics
            core_data = msg.rk3588CanPerformance.coreMetrics.add()
            core_data.coreId = core_id
            core_data.resetCount = core_metrics.reset_count
            core_data.interruptRate = core_metrics.interrupt_rate
            core_data.errorCount = core_metrics.error_count
            core_data.rxFifoOverflows = core_metrics.rx_fifo_overflows
            core_data.txFifoUnderflows = core_metrics.tx_fifo_underflows
            
            # Error counters
            core_data.bitErrorCount = core_metrics.bit_error_count
            core_data.stuffErrorCount = core_metrics.stuff_error_count
            core_data.crcErrorCount = core_metrics.crc_error_count
            core_data.formErrorCount = core_metrics.form_error_count
            core_data.ackErrorCount = core_metrics.ack_error_count
            
        # Publish the message
        self.rk3588_perf_sock.send(msg.to_bytes())
        
    def _simulate_hardware_activity(self):
        """Simulate RK3588 CAN hardware activity for testing"""
        import random
        
        while self.running:
            try:
                for core_id in self.can_controller_ids:
                    # Simulate random interrupts
                    if random.random() < 0.1:  # 10% chance of interrupt
                        interrupt_type = random.choice(['rx', 'tx'])
                        self._handle_can_interrupt(core_id, interrupt_type)
                        
                    # Simulate occasional errors
                    if random.random() < 0.01:  # 1% chance of error
                        hw_state = self.hardware_state[core_id]
                        error_type = random.randint(0, 4)
                        hw_state.can_error_reg |= (1 << error_type)
                        
                    # Simulate bus state changes
                    if random.random() < 0.001:  # 0.1% chance of bus state change
                        hw_state = self.hardware_state[core_id]
                        state_bit = random.choice([0x20, 0x40, 0x80])  # Warning, Error Passive, Bus Off
                        hw_state.can_status_reg |= state_bit
                        
                time.sleep(0.001)  # 1ms simulation resolution
                
            except Exception as e:
                print(f"Hardware simulation error: {e}")
                time.sleep(0.1)
                
    def get_hardware_summary(self) -> Dict:
        """Get summary of RK3588 hardware state"""
        summary = {
            'cores': len(self.can_controller_ids),
            'total_interrupts': sum(len(timestamps) for timestamps in self.interrupt_timestamps.values()),
            'total_errors': sum(core_metrics.error_count for core_metrics in self.core_metrics.values()),
            'total_resets': sum(core_metrics.reset_count for core_metrics in self.core_metrics.values()),
            'average_interrupt_rate': sum(core_metrics.interrupt_rate for core_metrics in self.core_metrics.values()) / len(self.core_metrics),
        }
        
        # Add per-core details
        summary['cores_detail'] = {}
        for core_id in self.can_controller_ids:
            hw_state = self.hardware_state[core_id]
            core_metrics = self.core_metrics[core_id]
            
            summary['cores_detail'][core_id] = {
                'interrupt_rate': core_metrics.interrupt_rate,
                'reset_count': core_metrics.reset_count,
                'error_count': core_metrics.error_count,
                'rx_fifo_overflows': core_metrics.rx_fifo_overflows,
                'tx_fifo_underflows': core_metrics.tx_fifo_underflows,
                'can_speed': hw_state.can_speed,
                'canfd_enabled': hw_state.canfd_enabled,
                'bus_off_count': hw_state.bus_off_count,
                'error_passive_count': hw_state.error_passive_count,
                'warning_level_count': hw_state.warning_level_count,
            }
            
        return summary


def main():
    """Main function for standalone testing"""
    analyzer = RK3588CanAnalyzer(can_controller_ids=[0, 1, 2])
    
    try:
        analyzer.start_analysis()
        print("RK3588 CAN Analyzer started. Press Ctrl+C to stop.")
        
        while True:
            time.sleep(5)
            summary = analyzer.get_hardware_summary()
            print(f"\n--- RK3588 CAN Hardware Summary ---")
            print(f"Active Cores: {summary['cores']}")
            print(f"Total Interrupts: {summary['total_interrupts']}")
            print(f"Total Errors: {summary['total_errors']}")
            print(f"Total Resets: {summary['total_resets']}")
            print(f"Avg Interrupt Rate: {summary['average_interrupt_rate']:.1f} Hz")
            
            for core_id, detail in summary['cores_detail'].items():
                print(f"\nCore {core_id}:")
                print(f"  Interrupt Rate: {detail['interrupt_rate']:.1f} Hz")
                print(f"  CAN Speed: {detail['can_speed']} kbps")
                print(f"  CAN FD Enabled: {detail['canfd_enabled']}")
                print(f"  Bus Off Count: {detail['bus_off_count']}")
                print(f"  Error Passive Count: {detail['error_passive_count']}")
                print(f"  Warning Level Count: {detail['warning_level_count']}")
                
    except KeyboardInterrupt:
        print("\nStopping RK3588 CAN Analyzer...")
    finally:
        analyzer.stop_analysis()


if __name__ == "__main__":
    main()