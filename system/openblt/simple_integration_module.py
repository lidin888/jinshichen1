#!/usr/bin/env python3
"""
Simple OpenBLT Integration Module

This module provides seamless integration between the simple OpenBLT tools
and the existing EnhancedOpenPilot update system. It acts as a bridge
between the complex protocol implementation and the proven OpenBLT tools.

Key features:
- Integrates with existing updated.py system
- Uses proven OpenBLT tools instead of custom implementation
- Handles SREC files with proper validation
- Maintains compatibility with existing UI and parameters
- Provides fallback mechanisms for different scenarios
"""

import os
import sys
import subprocess
import threading
import time
from pathlib import Path

import cereal.messaging as messaging
from common.params import Params
from common.swaglog import cloudlog

# Import our simple integration
sys.path.append(os.path.dirname(os.path.abspath(__file__)))
from simple_integration import SimpleOpenBLTIntegration

class SimpleOpenBLTModule:
    """Module that bridges OpenBLT tools with EnhancedOpenPilot update system"""
    
    def __init__(self):
        self.params = Params()
        self.integration = SimpleOpenBLTIntegration()
        self.update_thread = None
        self.update_in_progress = False
        
    def is_available(self):
        """Check if OpenBLT tools are available"""
        tools = self.integration.check_tools_available()
        return len(tools) > 0
    
    def is_firmware_update_available(self):
        """Check if firmware update is available"""
        return self.params.get_bool("OpenBLTUpdateAvailable")
    
    def perform_firmware_update(self):
        """Perform firmware update using OpenBLT tools"""
        if not self.is_firmware_update_available():
            return True  # Nothing to do
        
        if not self.is_available():
            cloudlog.warning("OpenBLT tools not available, skipping firmware update")
            return True  # Don't fail the whole update process
        
        if self.update_in_progress:
            cloudlog.warning("Firmware update already in progress")
            return False
        
        # Get firmware file path
        firmware_file = self.params.get("OpenBLTFirmwareFile", "")
        if not firmware_file:
            cloudlog.error("No firmware file specified")
            return False
        
        if not os.path.exists(firmware_file):
            cloudlog.error(f"Firmware file not found: {firmware_file}")
            return False
        
        # Start update in background thread
        self.update_in_progress = True
        self.update_thread = threading.Thread(target=self._update_worker, args=(firmware_file,))
        self.update_thread.start()
        
        return True
    
    def _update_worker(self, firmware_file):
        """Background worker for firmware update"""
        try:
            cloudlog.info(f"Starting OpenBLT firmware update: {firmware_file}")
            
            # Report status
            self._report_status(10, "Starting firmware update")
            
            # Perform update with progress reporting
            def progress_callback(percentage, status):
                self._report_status(percentage, status)
            
            success = self.integration.simple_firmware_update(firmware_file, progress_callback)
            
            if success:
                cloudlog.info("OpenBLT firmware update completed successfully")
                self._report_status(100, "Firmware update completed")
                
                # Clear update flag
                self.params.put("OpenBLTUpdateAvailable", "0")
                self.params.put("OpenBLTUpdateComplete", "1")
            else:
                cloudlog.error("OpenBLT firmware update failed")
                self._report_status(-1, "Firmware update failed")
                
                # Set error flag
                self.params.put("OpenBLTUpdateError", "1")
            
        except Exception as e:
            cloudlog.exception("OpenBLT firmware update exception")
            self._report_status(-1, f"Update error: {str(e)}")
            self.params.put("OpenBLTUpdateError", "1")
        
        finally:
            self.update_in_progress = False
    
    def _report_status(self, percentage, status):
        """Report update status via messaging"""
        msg = messaging.new_message('openbltStatus')
        msg.openbltStatus.progress = percentage
        msg.openbltStatus.status = status
        msg.openbltStatus.error = percentage < 0
        msg.openbltStatus.deviceType = "TC275"
        
        # Add firmware info if available
        firmware_file = self.params.get("OpenBLTFirmwareFile", "")
        if firmware_file:
            info = self.integration.get_firmware_info(firmware_file)
            if info:
                msg.openbltStatus.currentVersion = "unknown"
                msg.openbltStatus.updateVersion = "unknown"
        
        self.integration.pm.send('openbltStatus', msg)
    
    def validate_firmware(self, firmware_file):
        """Validate firmware file before update"""
        return self.integration.validate_srec(firmware_file)
    
    def get_firmware_info(self, firmware_file):
        """Get firmware information"""
        return self.integration.get_firmware_info(firmware_file)
    
    def check_system_readiness(self):
        """Check if system is ready for firmware update"""
        # Check if OpenBLT tools are available
        if not self.is_available():
            return False, "OpenBLT tools not available"
        
        # Check if we're in off-road mode
        if not self.params.get_bool("IsOffroad"):
            return False, "Not in off-road mode"
        
        # Check if update is blocked
        if self.params.get_bool("DisableOnRoadDuringUpdate"):
            return False, "Update in progress"
        
        return True, "System ready"
    
    def cleanup(self):
        """Cleanup after update"""
        if self.update_thread and self.update_thread.is_alive():
            # Don't forcefully stop, let it complete
            cloudlog.info("Waiting for OpenBLT update to complete")
            self.update_thread.join(timeout=60)  # Wait up to 60 seconds
        
        # Clear status
        self.update_in_progress = False
        cloudlog.info("OpenBLT module cleanup completed")

# Integration with existing system
def integrate_with_updated():
    """Integration function for system/updated/updated.py"""
    
    # Create OpenBLT module instance
    openblt_module = SimpleOpenBLTModule()
    
    # Check if OpenBLT is available and configured
    if not openblt_module.is_available():
        cloudlog.info("OpenBLT tools not available, firmware updates disabled")
        return None
    
    if not openblt_module.is_firmware_update_available():
        cloudlog.info("No firmware updates available")
        return None
    
    # Check system readiness
    ready, reason = openblt_module.check_system_readiness()
    if not ready:
        cloudlog.warning(f"OpenBLT not ready: {reason}")
        return None
    
    return openblt_module

def main():
    """Test the integration"""
    module = SimpleOpenBLTModule()
    
    print("OpenBLT Integration Test")
    print("=" * 40)
    
    # Check availability
    if module.is_available():
        print("✅ OpenBLT tools available")
        tools = module.integration.check_tools_available()
        print(f"   Found tools: {', '.join(tools)}")
    else:
        print("❌ OpenBLT tools not available")
        return 1
    
    # Check for updates
    if module.is_firmware_update_available():
        print("✅ Firmware update available")
        firmware_file = module.params.get("OpenBLTFirmwareFile", "")
        if firmware_file:
            print(f"   Firmware file: {firmware_file}")
            info = module.get_firmware_info(firmware_file)
            if info:
                print(f"   Start: 0x{info['start_address']:08X}")
                print(f"   End: 0x{info['end_address']:08X}")
                print(f"   Size: {info['total_size']} bytes")
    else:
        print("ℹ️  No firmware updates available")
    
    # Check readiness
    ready, reason = module.check_system_readiness()
    if ready:
        print("✅ System ready for firmware update")
    else:
        print(f"⚠️  System not ready: {reason}")
    
    return 0

if __name__ == "__main__":
    sys.exit(main())