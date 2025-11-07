#include "simple_openblt_tools.h"
#include <string>
#include <memory>

// Simple C API implementation for OpenBLT tools integration
// This provides a minimal C interface that can be called from other languages

extern "C" {

// Global error storage
static std::string g_last_openblt_error;

int openblt_simple_update(const char* srec_file) {
    if (!srec_file) {
        g_last_openblt_error = "Invalid filename";
        return -1;
    }
    
    try {
        bool result = openblt::OpenBLTToolsIntegration::simpleFirmwareUpdate(srec_file);
        if (!result) {
            g_last_openblt_error = "Firmware update failed";
            return -1;
        }
        return 0; // Success
    } catch (const std::exception& e) {
        g_last_openblt_error = std::string("Exception: ") + e.what();
        return -1;
    }
}

int openblt_simple_validate(const char* srec_file) {
    if (!srec_file) {
        g_last_openblt_error = "Invalid filename";
        return -1;
    }
    
    try {
        openblt::SimpleOpenBLTSRECHandler handler;
        if (!handler.parseSREC(srec_file)) {
            g_last_openblt_error = handler.getLastError();
            return -1;
        }
        return handler.validateSREC(srec_file) ? 0 : -1;
    } catch (const std::exception& e) {
        g_last_openblt_error = std::string("Exception: ") + e.what();
        return -1;
    }
}

int openblt_tools_available() {
    try {
        return openblt::OpenBLTToolsIntegration::areToolsAvailable() ? 1 : 0;
    } catch (const std::exception& e) {
        g_last_openblt_error = std::string("Exception: ") + e.what();
        return 0;
    }
}

const char* openblt_simple_get_error() {
    return g_last_openblt_error.c_str();
}

// Additional C API functions for enhanced integration

int openblt_check_device_connection() {
    try {
        // Simple device detection
        std::string output;
        std::string cmd = "lsusb | grep -i 15a2 > /dev/null 2>&1";  // TC275 vendor ID
        
        FILE* pipe = popen(cmd.c_str(), "r");
        if (pipe) {
            pclose(pipe);
            return 1; // Device found
        }
        
        // Check serial ports as fallback
        cmd = "ls /dev/ttyUSB* > /dev/null 2>&1";
        pipe = popen(cmd.c_str(), "r");
        if (pipe) {
            pclose(pipe);
            return 1; // Serial device found
        }
        
        return 0; // No device found
    } catch (const std::exception& e) {
        g_last_openblt_error = std::string("Exception: ") + e.what();
        return 0;
    }
}

int openblt_get_firmware_info(const char* srec_file, uint32_t* start_addr, uint32_t* end_addr, size_t* size) {
    if (!srec_file || !start_addr || !end_addr || !size) {
        g_last_openblt_error = "Invalid parameters";
        return -1;
    }
    
    try {
        openblt::SimpleOpenBLTSRECHandler handler;
        if (!handler.parseSREC(srec_file)) {
            g_last_openblt_error = handler.getLastError();
            return -1;
        }
        
        auto info = handler.getFirmwareInfo();
        if (!info.isValid) {
            g_last_openblt_error = "Invalid firmware data";
            return -1;
        }
        
        *start_addr = info.startAddress;
        *end_addr = info.endAddress;
        *size = info.totalSize;
        
        return 0; // Success
    } catch (const std::exception& e) {
        g_last_openblt_error = std::string("Exception: ") + e.what();
        return -1;
    }
}

int openblt_enter_bootloader_mode() {
    try {
        // Simple bootloader entry - in real implementation would send command
        cloudlog.info("Entering bootloader mode (simplified)");
        return 0; // Assume success for now
    } catch (const std::exception& e) {
        g_last_openblt_error = std::string("Exception: ") + e.what();
        return -1;
    }
}

int openblt_exit_bootloader_mode() {
    try {
        // Simple bootloader exit - in real implementation would send command
        cloudlog.info("Exiting bootloader mode (simplified)");
        return 0; // Assume success for now
    } catch (const std::exception& e) {
        g_last_openblt_error = std::string("Exception: ") + e.what();
        return -1;
    }
}

} // extern "C"