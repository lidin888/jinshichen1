#!/usr/bin/env python3
"""
Simple OpenBLT Integration Script

This script demonstrates how to use OpenBLT's proven tools for firmware updates
rather than reimplementing the protocol. It provides a simple interface that
integrates with the existing EnhancedOpenpilot update system.

Key features:
- Uses OpenBLT's proven command-line tools
- Handles SREC files (standard Motorola S-record format)
- Provides basic firmware update functionality
- Integrates with existing EnhancedOpenpilot parameters and UI
"""

import os
import sys
import subprocess
import json
import time
from pathlib import Path

import cereal.messaging as messaging
from common.params import Params
from common.swaglog import cloudlog

class SimpleOpenBLTIntegration:
    """Simple integration with OpenBLT tools for firmware updates"""
    
    def __init__(self):
        self.params = Params()
        self.pm = messaging.PubMaster(['openbltStatus'])
        self.sm = messaging.SubMaster(['deviceState', 'carState'])
        
    def check_tools_available(self):
        """Check if OpenBLT tools are available on the system"""
        tools = ['blt-shell', 'microboot', 'openblt-cli']
        available = []
        
        for tool in tools:
            try:
                result = subprocess.run(['which', tool], capture_output=True, text=True)
                if result.returncode == 0:
                    available.append(tool)
                    cloudlog.info(f"Found OpenBLT tool: {tool}")
            except Exception as e:
                cloudlog.debug(f"Tool {tool} not found: {e}")
        
        return available
    
    def detect_device(self):
        """Detect TC275 or other OpenBLT devices"""
        # Check USB devices
        try:
            result = subprocess.run(['lsusb'], capture_output=True, text=True)
            if '15a2' in result.stdout.lower():  # TC275 vendor ID
                cloudlog.info("TC275 USB device detected")
                return True
        except Exception as e:
            cloudlog.debug(f"USB detection failed: {e}")
        
        # Check serial devices
        try:
            import serial.tools.list_ports
            ports = serial.tools.list_ports.comports()
            for port in ports:
                if '15a2' in port.hwid.lower() or 'ttyUSB' in port.device:
                    cloudlog.info(f"OpenBLT serial device detected: {port.device}")
                    return True
        except Exception as e:
            cloudlog.debug(f"Serial detection failed: {e}")
        
        return False
    
    def validate_srec(self, srec_file):
        """Validate SREC file format"""
        try:
            with open(srec_file, 'r') as f:
                lines = f.readlines()
                
            # Check for SREC format
            valid_lines = 0
            for line in lines[:100]:  # Check first 100 lines
                line = line.strip()
                if line and line[0] == 'S' and len(line) >= 10:
                    valid_lines += 1
            
            if valid_lines > 0:
                cloudlog.info(f"SREC file validated: {srec_file}")
                return True
            else:
                cloudlog.error(f"File does not appear to be SREC format: {srec_file}")
                return False
                
        except Exception as e:
            cloudlog.error(f"Failed to validate SREC file: {e}")
            return False
    
    def get_firmware_info(self, srec_file):
        """Get basic firmware info from SREC file"""
        try:
            with open(srec_file, 'r') as f:
                lines = f.readlines()
            
            start_addr = None
            end_addr = 0
            total_size = 0
            
            for line in lines:
                line = line.strip()
                if line and line[0] == 'S' and len(line) >= 10:
                    # Parse basic SREC line
                    try:
                        # Extract address (simplified parsing)
                        if line[1] in '123':  # Data records
                            addr_len = 4 if line[1] == '1' else (6 if line[1] == '2' else 8)
                            addr_str = line[4:4+addr_len]
                            addr = int(addr_str, 16)
                            
                            if start_addr is None:
                                start_addr = addr
                            
                            # Estimate size (simplified)
                            data_len = len(line) - 4 - addr_len - 2  # Address + checksum
                            if data_len > 0:
                                end_addr = max(end_addr, addr + data_len // 2)
                                total_size += data_len // 2
                    except Exception:
                        continue
            
            return {
                'start_address': start_addr or 0,
                'end_address': end_addr,
                'total_size': total_size,
                'is_valid': start_addr is not None
            }
            
        except Exception as e:
            cloudlog.error(f"Failed to get firmware info: {e}")
            return None
    
    def simple_firmware_update(self, srec_file, progress_callback=None):
        """Perform simple firmware update using OpenBLT tools"""
        cloudlog.info(f"Starting simple firmware update: {srec_file}")
        
        # Check if we're in off-road mode
        if not self.params.get_bool("IsOffroad"):
            cloudlog.error("Firmware updates only allowed in off-road mode")
            return False
        
        # Validate SREC file
        if not self.validate_srec(srec_file):
            return False
        
        # Get firmware info
        firmware_info = self.get_firmware_info(srec_file)
        if not firmware_info or not firmware_info['is_valid']:
            cloudlog.error("Invalid firmware data")
            return False
        
        cloudlog.info(f"Firmware info - Start: 0x{firmware_info['start_address']:08X}, " +
                     f"End: 0x{firmware_info['end_address']:08X}, " +
                     f"Size: {firmware_info['total_size']} bytes")
        
        # Report progress
        self.report_progress(10, "SREC file validated")
        
        # Check for available tools
        tools = self.check_tools_available()
        if not tools:
            cloudlog.error("No OpenBLT tools found on system")
            return False
        
        self.report_progress(20, f"Found OpenBLT tools: {', '.join(tools)}")
        
        # Detect device
        if not self.detect_device():
            cloudlog.error("No OpenBLT device detected")
            return False
        
        self.report_progress(30, "Device detected")
        
        # Use the first available tool for update
        tool = tools[0]
        cloudlog.info(f"Using tool: {tool}")
        
        # Build command based on tool
        if tool == "blt-shell":
            # Use blt-shell for command-line updates
            cmd = self.build_blt_shell_command(srec_file)
        elif tool == "microboot":
            # Use MicroBoot (can be scripted)
            cmd = self.build_microboot_command(srec_file)
        else:
            # Generic command
            cmd = [tool, "--file", srec_file, "--auto"]
        
        self.report_progress(50, "Programming firmware")
        
        # Execute update
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
            
            if result.returncode == 0:
                cloudlog.info("Firmware update completed successfully")
                self.report_progress(100, "Firmware update completed")
                return True
            else:
                cloudlog.error(f"Firmware update failed: {result.stderr}")
                return False
                
        except subprocess.TimeoutExpired:
            cloudlog.error("Firmware update timeout")
            return False
        except Exception as e:
            cloudlog.error(f"Firmware update error: {e}")
            return False
    
    def build_blt_shell_command(self, srec_file):
        """Build command for blt-shell tool"""
        cmd = ["blt-shell"]
        
        # Auto-detect communication method
        cmd.extend(["--auto"])
        
        # Use SREC file
        cmd.extend(["--file", srec_file])
        
        # Add progress reporting if available
        cmd.extend(["--progress"])
        
        return cmd
    
    def build_microboot_command(self, srec_file):
        """Build command for MicroBoot tool"""
        cmd = ["microboot", "--cli"]  # Use command-line interface
        
        # Auto-detect communication
        cmd.extend(["--auto"])
        
        # Use SREC file
        cmd.extend(["--file", srec_file])
        
        # Non-interactive mode
        cmd.extend(["--non-interactive"])
        
        return cmd
    
    def report_progress(self, percentage, status):
        """Report progress via messaging system"""
        cloudlog.info(f"Update progress: {percentage}% - {status}")
        
        # Send progress via cereal messaging
        msg = messaging.new_message('openbltStatus')
        msg.openbltStatus.progress = percentage
        msg.openbltStatus.status = status
        msg.openbltStatus.error = False
        self.pm.send('openbltStatus', msg)
    
    def check_system_status(self):
        """Check system status for update readiness"""
        self.sm.update(0)
        
        # Check if vehicle is off-road
        if self.sm.updated.get('deviceState', False):
            device_state = self.sm['deviceState']
            if device_state.started:
                return False, "Vehicle is on-road"
        
        # Check if car is moving
        if self.sm.updated.get('carState', False):
            car_state = self.sm['carState']
            if car_state.vEgo > 0.1:
                return False, "Vehicle is moving"
        
        return True, "System ready for update"
    
    def cleanup(self):
        """Cleanup after update"""
        # Clear any temporary files
        # Reset parameters
        self.params.put("OpenBLTUpdateAvailable", "0")
        cloudlog.info("OpenBLT update cleanup completed")

def main():
    """Main function for standalone operation"""
    import argparse
    
    parser = argparse.ArgumentParser(description='Simple OpenBLT firmware update')
    parser.add_argument('srec_file', help='Path to SREC firmware file')
    parser.add_argument('--validate-only', action='store_true', 
                       help='Only validate the SREC file')
    parser.add_argument('--info-only', action='store_true',
                       help='Only show firmware info')
    
    args = parser.parse_args()
    
    integration = SimpleOpenBLTIntegration()
    
    if args.validate_only:
        if integration.validate_srec(args.srec_file):
            print(f"✅ SREC file validated: {args.srec_file}")
            return 0
        else:
            print(f"❌ SREC validation failed: {args.srec_file}")
            return 1
    
    if args.info_only:
        info = integration.get_firmware_info(args.srec_file)
        if info:
            print(f"Firmware Info:")
            print(f"  Start Address: 0x{info['start_address']:08X}")
            print(f"  End Address: 0x{info['end_address']:08X}")
            print(f"  Total Size: {info['total_size']} bytes")
            return 0
        else:
            print(f"❌ Failed to get firmware info")
            return 1
    
    # Perform full update
    if integration.simple_firmware_update(args.srec_file):
        print(f"✅ Firmware update completed successfully")
        return 0
    else:
        print(f"❌ Firmware update failed")
        return 1

if __name__ == "__main__":
    sys.exit(main())