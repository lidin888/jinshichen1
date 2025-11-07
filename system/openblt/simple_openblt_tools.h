#pragma once

#include <string>
#include <vector>
#include <functional>
#include <memory>

// Simple wrapper around proven OpenBLT tools
// This provides basic functionality without complex protocol implementation

namespace openblt {

/**
 * Simple OpenBLT tools wrapper
 * 
 * This uses OpenBLT's proven command-line tools and libraries
 * rather than reimplementing the protocol stack.
 * 
 * Key tools used:
 * - blt-shell: Command-line interface for OpenBLT operations
 * - MicroBoot: GUI tool (can be scripted)
 * - libopenblt: Direct library integration
 * - SREC files: Standard Motorola S-record format
 */

/**
 * Configuration for simple OpenBLT integration
 */
struct SimpleOpenBLTConfig {
    // Communication method
    enum class CommMethod {
        USB,        // USB bulk transfer (preferred)
        RS232,      // RS232 serial
        CAN,        // CAN bus (if available)
        AUTO        // Auto-detect best method
    };
    
    CommMethod method = CommMethod::AUTO;
    
    // USB settings (for USB communication)
    uint16_t usb_vendor_id = 0x15A2;    // TC275 vendor ID
    uint16_t usb_product_id = 0x0080;   // TC275 OpenBLT product ID
    
    // Serial settings (for RS232 communication)
    std::string serial_port = "/dev/ttyUSB0";
    uint32_t serial_baud = 115200;
    
    // General settings
    uint32_t timeout_ms = 30000;        // 30 second timeout
    bool use_srec_format = true;        // Use SREC format
    bool validate_checksums = true;     // Validate checksums
};

/**
 * Simple firmware update result
 */
struct SimpleUpdateResult {
    bool success;
    std::string message;
    int error_code;
    uint32_t bytes_transferred;
    uint32_t duration_ms;
};

/**
 * Simple OpenBLT firmware updater
 * 
 * This provides a minimal interface for firmware updates using
 * proven OpenBLT tools and SREC file format.
 */
class SimpleOpenBLTUpdater {
public:
    SimpleOpenBLTUpdater(const SimpleOpenBLTConfig& config = SimpleOpenBLTConfig());
    ~SimpleOpenBLTUpdater();
    
    /**
     * Update firmware from SREC file using OpenBLT tools
     * 
     * @param srec_file Path to SREC firmware file
     * @param progress Progress callback (0-100)
     * @return Update result
     */
    SimpleUpdateResult updateFirmware(const std::string& srec_file,
                                     std::function<void(int, const std::string&)> progress = nullptr);
    
    /**
     * Validate firmware file using OpenBLT tools
     */
    bool validateFirmware(const std::string& firmware_file);
    
    /**
     * Check device connection
     */
    bool checkDeviceConnection();
    
    /**
     * Get device information
     */
    struct DeviceInfo {
        std::string device_name;
        std::string bootloader_version;
        std::string firmware_version;
        bool is_bootloader_mode;
        bool is_ready_for_update;
    };
    
    DeviceInfo getDeviceInfo();
    
    /**
     * Enter bootloader mode
     */
    bool enterBootloaderMode();
    bool exitBootloaderMode();
    bool resetDevice();
    
    /**
     * Get last error
     */
    std::string getLastError() const { return last_error; }

private:
    SimpleOpenBLTConfig config;
    std::string last_error;
    
    // Tool execution helpers
    bool executeCommand(const std::string& command, std::string& output);
    bool executeOpenBLTCommand(const std::string& args);
    
    // Progress reporting
    void reportProgress(int percentage, const std::string& status,
                       std::function<void(int, const std::string&)> callback);
};

/**
 * Simple SREC handler using OpenBLT tools
 * 
 * This provides basic SREC file operations using proven OpenBLT tools.
 */
class SimpleOpenBLTSRECHandler {
public:
    /**
     * Parse SREC file using OpenBLT tools
     */
    bool parseSREC(const std::string& srec_file);
    
    /**
     * Validate SREC file
     */
    bool validateSREC(const std::string& srec_file);
    
    /**
     * Get basic firmware info from SREC
     */
    struct FirmwareInfo {
        uint32_t startAddress;
        uint32_t endAddress;
        size_t totalSize;
        bool isValid;
    };
    
    FirmwareInfo getFirmwareInfo(const std::string& srec_file);
    
    /**
     * Convert SREC to binary (if needed)
     */
    bool convertToBinary(const std::string& srec_file, const std::string& binary_file);

private:
    std::string last_error;
};

/**
 * Integration with existing OpenBLT tools
 * 
 * This provides a bridge to use existing OpenBLT command-line tools
 * for firmware updates, rather than implementing the protocol.
 */
class OpenBLTToolsIntegration {
public:
    /**
     * Check if OpenBLT tools are available on the system
     */
    static bool areToolsAvailable();
    
    /**
     * Get available OpenBLT tools
     */
    static std::vector<std::string> getAvailableTools();
    
    /**
     * Create simple updater using available tools
     */
    static std::unique_ptr<SimpleOpenBLTUpdater> createSimpleUpdater();
    
    /**
     * Auto-detect best communication method
     */
    static SimpleOpenBLTConfig::CommMethod detectBestMethod();
    
    /**
     * Simple firmware update using system tools
     * 
     * This is the main function that users should call for basic updates.
     */
    static bool simpleFirmwareUpdate(const std::string& srec_file,
                                   std::function<void(int, const std::string&)> progress = nullptr);

private:
    static bool tools_checked;
    static std::vector<std::string> available_tools;
};

// Progress callback for UI integration
using SimpleProgressCallback = std::function<void(int percentage, const std::string& operation)>;

} // namespace openblt

// Simple C API for basic integration
extern "C" {
    /**
     * Simple firmware update using OpenBLT tools
     */
    int openblt_simple_update(const char* srec_file);
    
    /**
     * Validate SREC firmware file
     */
    int openblt_simple_validate(const char* srec_file);
    
    /**
     * Check if OpenBLT tools are available
     */
    int openblt_tools_available();
    
    /**
     * Get last error message
     */
    const char* openblt_simple_get_error();
}