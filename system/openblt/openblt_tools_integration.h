#pragma once

#include <string>
#include <vector>
#include <functional>
#include <memory>

namespace openblt {

/**
 * OpenBLT Tools Integration
 * 
 * This module provides integration with OpenBLT's proven command-line tools
 * rather than reimplementing the wheel. It leverages:
 * - MicroBoot: GUI tool for firmware updates
 * - Command-line tools: blt-shell, blt-hex2bin, etc.
 * - libopenblt: Direct library integration
 * 
 * The TC275 FreeRTOS project already has mature OpenBLT implementation
 * with SREC support, so we integrate at the tool level rather than protocol level.
 */

/**
 * Configuration for OpenBLT tools integration
 */
struct OpenBLTToolsConfig {
    // Tool paths (can be customized for different installations)
    std::string microboot_path = "/usr/bin/microboot";
    std::string blt_shell_path = "/usr/bin/blt-shell";
    std::string blt_hex2bin_path = "/usr/bin/blt-hex2bin";
    std::string libopenblt_path = "/usr/lib/libopenblt.so";
    
    // Communication settings
    std::string port_name = "/dev/ttyUSB0";  // RS232 port
    uint32_t baudrate = 115200;
    uint8_t usb_vendor_id = 0x15A2;        // TC275 vendor ID
    uint16_t usb_product_id = 0x0080;      // TC275 OpenBLT product ID
    
    // TC275-specific settings
    uint32_t base_address = 0xA0008000;    // After bootloader
    uint32_t device_id = 0;                // TC275 device identifier
};

/**
 * SREC file handler using OpenBLT tools
 */
class OpenBLTSRECHandler {
public:
    /**
     * Parse SREC file using OpenBLT's proven parser
     */
    bool parseSREC(const std::string& srec_file);
    
    /**
     * Validate SREC file format and content
     */
    bool validateSREC(const std::string& srec_file);
    
    /**
     * Get firmware info from SREC file
     */
    struct FirmwareInfo {
        uint32_t start_address;
        uint32_t end_address;
        size_t total_size;
        std::string version;
        bool is_valid;
    };
    
    FirmwareInfo getFirmwareInfo(const std::string& srec_file);
    
    /**
     * Convert SREC to binary format for faster programming
     */
    bool convertToBinary(const std::string& srec_file, const std::string& binary_file);

private:
    FirmwareInfo cached_info;
};

/**
 * OpenBLT tools wrapper for firmware updates
 */
class OpenBLTToolsWrapper {
public:
    OpenBLTToolsWrapper(const OpenBLTToolsConfig& config = OpenBLTToolsConfig());
    ~OpenBLTToolsWrapper();
    
    /**
     * Initialize connection to TC275 device
     */
    bool connect();
    void disconnect();
    bool isConnected() const { return connected; }
    
    /**
     * Perform firmware update using OpenBLT tools
     */
    bool updateFirmware(const std::string& firmware_file, 
                       std::function<void(int, const std::string&)> progress = nullptr);
    
    /**
     * Check device status
     */
    struct DeviceStatus {
        bool is_bootloader_mode;
        std::string device_name;
        std::string firmware_version;
        std::string bootloader_version;
        bool is_ready_for_update;
    };
    
    DeviceStatus getDeviceStatus();
    
    /**
     * Enter bootloader mode
     */
    bool enterBootloaderMode();
    bool exitBootloaderMode();
    bool resetDevice();
    
    /**
     * Get device info
     */
    std::string getDeviceInfo();
    
    /**
     * Get last error message
     */
    std::string getLastError() const { return last_error; }

private:
    OpenBLTToolsConfig config;
    bool connected = false;
    std::string last_error;
    std::unique_ptr<OpenBLTSRECHandler> srec_handler;
    
    // Tool execution helpers
    bool executeCommand(const std::string& command, std::string& output);
    bool executeMicroBoot(const std::string& args);
    bool executeBltShell(const std::string& args);
    
    // Progress reporting
    void reportProgress(int percentage, const std::string& status, 
                       std::function<void(int, const std::string&)> callback);
};

/**
 * TC275-specific integration using OpenBLT tools
 */
class TC275ToolsIntegration {
public:
    /**
     * Check if TC275 is available and compatible
     */
    static bool isTC275Available();
    static std::string getTC275Port();
    static bool detectTC275Connection();
    
    /**
     * Create TC275 device using OpenBLT tools
     */
    static std::unique_ptr<OpenBLTToolsWrapper> createTC275Device();
    
    /**
     * Validate TC275 firmware file (SREC format)
     */
    static bool validateTC275Firmware(const std::string& firmware_file);
    
    /**
     * Get TC275 firmware info
     */
    static std::string getTC275FirmwareInfo(const std::string& firmware_file);
    
    /**
     * Program TC275 with firmware update
     */
    static bool programTC275(const std::string& firmware_file,
                           std::function<void(int, const std::string&)> progress = nullptr);

private:
    static bool tc275_initialized;
    static std::string tc275_port;
};

/**
 * Integration with existing TC275 FreeRTOS project
 * 
 * This leverages the mature OpenBLT implementation in ~/tc275_freertos
 * rather than reimplementing the protocol stack.
 */
class TC275FreeRTOSIntegration {
public:
    /**
     * Initialize integration with TC275 FreeRTOS project
     */
    static bool initialize();
    static void cleanup();
    
    /**
     * Use existing TC275 SREC parser from FreeRTOS project
     */
    static bool parseTC275SREC(const std::string& srec_file);
    
    /**
     * Use existing TC275 OpenBLT communication
     */
    static bool connectTC275ViaOpenBLT();
    static bool programTC275Firmware(const std::string& firmware_file);
    
    /**
     * Get path to TC275 FreeRTOS OpenBLT tools
     */
    static std::string getTC275ToolsPath();
    static std::string getTC275SRECParserPath();
    
    /**
     * Check if TC275 FreeRTOS project is available
     */
    static bool isTC275FreeRTOSAvailable();

private:
    static bool initialized;
    static std::string tc275_freertos_path;
};

/**
 * Factory for creating different OpenBLT tool integrations
 */
class OpenBLTToolsFactory {
public:
    /**
     * Create generic OpenBLT tools wrapper
     */
    static std::unique_ptr<OpenBLTToolsWrapper> createToolsWrapper(
        const OpenBLTToolsConfig& config = OpenBLTToolsConfig());
    
    /**
     * Create TC275-specific integration
     */
    static std::unique_ptr<TC275ToolsIntegration> createTC275Integration();
    
    /**
     * Auto-detect and create appropriate integration
     */
    static std::unique_ptr<OpenBLTToolsWrapper> createAutoDetection();
    
    /**
     * Check what OpenBLT tools are available on the system
     */
    static std::vector<std::string> getAvailableTools();
};

// Progress callback for UI integration
using OpenBLTProgressCallback = std::function<void(int percentage, const std::string& operation)>;

} // namespace openblt

// C API for integration with existing systems
extern "C" {
    /**
     * Simple C API for firmware updates using OpenBLT tools
     */
    int openblt_update_firmware(const char* firmware_file, const char* port);
    int openblt_validate_firmware(const char* firmware_file);
    int openblt_check_device_connection(const char* port);
    const char* openblt_get_last_error();
    
    /**
     * TC275-specific C API
     */
    int tc275_update_firmware(const char* srec_file);
    int tc275_validate_srec(const char* srec_file);
    const char* tc275_get_firmware_info(const char* srec_file);
}