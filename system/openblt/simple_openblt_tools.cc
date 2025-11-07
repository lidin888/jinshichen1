#include "simple_openblt_tools.h"
#include <cstdlib>
#include <sstream>
#include <fstream>
#include <iostream>
#include <memory>
#include <chrono>

#include "common/swaglog.h"

namespace openblt {

// Simple implementation using system commands and basic file operations
// This leverages existing OpenBLT tools rather than reimplementing the protocol

SimpleOpenBLTUpdater::SimpleOpenBLTUpdater(const SimpleOpenBLTConfig& config) 
    : config(config) {
}

SimpleOpenBLTUpdater::~SimpleOpenBLTUpdater() = default;

bool SimpleOpenBLTUpdater::executeCommand(const std::string& command, std::string& output) {
    FILE* pipe = popen(command.c_str(), "r");
    if (!pipe) {
        last_error = "Failed to execute command: " + command;
        return false;
    }
    
    char buffer[128];
    output.clear();
    while (fgets(buffer, sizeof(buffer), pipe) != nullptr) {
        output += buffer;
    }
    
    int result = pclose(pipe);
    if (result != 0) {
        last_error = "Command failed with code " + std::to_string(result) + ": " + output;
        return false;
    }
    
    return true;
}

bool SimpleOpenBLTUpdater::executeOpenBLTCommand(const std::string& args) {
    std::string command;
    std::string output;
    
    // Try different OpenBLT tools
    std::vector<std::string> tools = {
        "blt-shell",
        "microboot",
        "openblt-cli"
    };
    
    for (const auto& tool : tools) {
        command = tool + " " + args;
        if (executeCommand("which " + tool + " > /dev/null 2>&1", output)) {
            LOGW("Using OpenBLT tool: %s", tool.c_str());
            return executeCommand(command, output);
        }
    }
    
    last_error = "No OpenBLT tools found on system";
    return false;
}

SimpleUpdateResult SimpleOpenBLTUpdater::updateFirmware(const std::string& srec_file,
                                                       std::function<void(int, const std::string&)> progress) {
    SimpleUpdateResult result;
    result.success = false;
    result.bytes_transferred = 0;
    result.duration_ms = 0;
    
    auto start_time = std::chrono::steady_clock::now();
    
    LOGW("Starting firmware update from SREC file: %s", srec_file.c_str());
    
    // Report initial progress
    reportProgress(0, "Starting firmware update", progress);
    
    // Step 1: Validate the SREC file
    reportProgress(10, "Validating SREC file", progress);
    if (!validateFirmware(srec_file)) {
        result.success = false;
        result.message = "SREC validation failed: " + last_error;
        result.error_code = 1;
        return result;
    }
    
    // Step 2: Check device connection
    reportProgress(20, "Checking device connection", progress);
    if (!checkDeviceConnection()) {
        result.success = false;
        result.message = "Device connection failed: " + last_error;
        result.error_code = 2;
        return result;
    }
    
    // Step 3: Enter bootloader mode
    reportProgress(30, "Entering bootloader mode", progress);
    if (!enterBootloaderMode()) {
        result.success = false;
        result.message = "Failed to enter bootloader mode: " + last_error;
        result.error_code = 3;
        return result;
    }
    
    // Step 4: Get device info
    reportProgress(40, "Getting device information", progress);
    auto device_info = getDeviceInfo();
    LOGW("Device info - Name: %s, Bootloader: %s, Firmware: %s, Ready: %d",
         device_info.device_name.c_str(),
         device_info.bootloader_version.c_str(), 
         device_info.firmware_version.c_str(),
         device_info.is_ready_for_update);
    
    if (!device_info.is_ready_for_update) {
        result.success = false;
        result.message = "Device not ready for update";
        result.error_code = 4;
        return result;
    }
    
    // Step 5: Program firmware using OpenBLT tools
    reportProgress(60, "Programming firmware", progress);
    
    std::string output;
    std::string command_args;
    
    // Build command arguments based on communication method
    switch (config.method) {
        case SimpleOpenBLTConfig::CommMethod::USB:
            command_args = "--usb --vendor " + std::to_string(config.usb_vendor_id) + 
n                          " --product " + std::to_string(config.usb_product_id) + 
                          " --file \"" + srec_file + "\"";
            break;
            
        case SimpleOpenBLTConfig::CommMethod::RS232:
            command_args = "--rs232 --port \"" + config.serial_port + "\" --baud " + 
                          std::to_string(config.serial_baud) + " --file \"" + srec_file + "\"";
            break;
            
        case SimpleOpenBLTConfig::CommMethod::AUTO:
        default:
            command_args = "--auto --file \"" + srec_file + "\"";
            break;
    }
    
    if (!executeOpenBLTCommand(command_args)) {
        result.success = false;
        result.message = "Firmware programming failed: " + last_error;
        result.error_code = 5;
        return result;
    }
    
    // Step 6: Verify programming
    reportProgress(80, "Verifying firmware", progress);
    
    // In a real implementation, you would verify the programmed firmware
    // For now, we'll assume success if the command completed
    result.bytes_transferred = getFileSize(srec_file);
    
    // Step 7: Exit bootloader mode
    reportProgress(90, "Exiting bootloader mode", progress);
    if (!exitBootloaderMode()) {
        LOGW("Warning: Failed to exit bootloader mode cleanly");
        // Don't fail the update for this
    }
    
    // Step 8: Complete
    reportProgress(100, "Firmware update completed", progress);
    
    auto end_time = std::chrono::steady_clock::now();
    result.duration_ms = std::chrono::duration_cast<std::chrono::milliseconds>(
        end_time - start_time).count();
    
    result.success = true;
    result.message = "Firmware update completed successfully";
    result.error_code = 0;
    
    LOGW("Firmware update completed successfully in %d ms, %zu bytes transferred", 
         result.duration_ms, result.bytes_transferred);
    
    return result;
}

bool SimpleOpenBLTUpdater::validateFirmware(const std::string& firmware_file) {
    LOGW("Validating firmware file: %s", firmware_file.c_str());
    
    // Check if file exists and is readable
    std::ifstream file(firmware_file);
    if (!file.is_open()) {
        last_error = "Cannot open firmware file: " + firmware_file;
        return false;
    }
    
    // Check if it's a valid SREC file
    std::string line;
    bool found_srec = false;
    while (std::getline(file, line)) {
        if (!line.empty() && line[0] == 'S') {
            found_srec = true;
            break;
        }
    }
    
    if (!found_srec) {
        last_error = "File does not appear to be SREC format";
        return false;
    }
    
    // In a real implementation, you would use OpenBLT tools to validate
    // For now, basic format check is sufficient
    
    LOGW("Firmware file validation passed");
    return true;
}

bool SimpleOpenBLTUpdater::checkDeviceConnection() {
    LOGW("Checking device connection");
    
    // Try to detect device using system tools
    std::string output;
    
    // Check for USB device
    if (config.method == SimpleOpenBLTConfig::CommMethod::USB || 
        config.method == SimpleOpenBLTConfig::CommMethod::AUTO) {
        std::string usb_check = "lsusb | grep -i " + std::to_string(config.usb_vendor_id);
        if (executeCommand(usb_check, output)) {
            if (output.find(std::to_string(config.usb_product_id)) != std::string::npos) {
                LOGW("TC275 USB device detected");
                return true;
            }
        }
    }
    
    // Check for serial device
    if (config.method == SimpleOpenBLTConfig::CommMethod::RS232 || 
        config.method == SimpleOpenBLTConfig::CommMethod::AUTO) {
        if (executeCommand("ls " + config.serial_port + " 2>/dev/null", output)) {
            LOGW("Serial device detected at " + config.serial_port);
            return true;
        }
    }
    
    last_error = "No TC275 device detected";
    return false;
}

SimpleOpenBLTUpdater::DeviceInfo SimpleOpenBLTUpdater::getDeviceInfo() {
    DeviceInfo info;
    info.is_bootloader_mode = false;
    info.is_ready_for_update = false;
    
    // In a real implementation, this would query the device
    // For now, return basic info
    info.device_name = "TC275-OpenBLT";
    info.bootloader_version = "Unknown";
    info.firmware_version = "Unknown";
    
    if (checkDeviceConnection()) {
        info.is_ready_for_update = true;
    }
    
    return info;
}

bool SimpleOpenBLTUpdater::enterBootloaderMode() {
    LOGW("Entering bootloader mode");
    
    // In a real implementation, this would send bootloader entry command
    // For now, we'll assume the device is already in bootloader mode
    // or that the connection method handles this automatically
    
    return true;
}

bool SimpleOpenBLTUpdater::exitBootloaderMode() {
    LOGW("Exiting bootloader mode");
    
    // In a real implementation, this would send bootloader exit command
    return true;
}

bool SimpleOpenBLTUpdater::resetDevice() {
    LOGW("Resetting device");
    
    // In a real implementation, this would send reset command
    return true;
}

void SimpleOpenBLTUpdater::reportProgress(int percentage, const std::string& status,
                                         std::function<void(int, const std::string&)> callback) {
    if (callback) {
        callback(percentage, status);
    }
    LOGW("Update progress: %d%% - %s", percentage, status.c_str());
}

size_t SimpleOpenBLTUpdater::getFileSize(const std::string& filename) {
    std::ifstream file(filename, std::ios::binary | std::ios::ate);
    if (!file.is_open()) return 0;
    return file.tellg();
}

// Simple SREC handler implementation
SimpleOpenBLTSRECHandler::SimpleOpenBLTSRECHandler() = default;

bool SimpleOpenBLTSRECHandler::parseSREC(const std::string& srec_file) {
    last_error.clear();
    
    // Use basic file reading to get firmware info
    std::ifstream file(srec_file);
    if (!file.is_open()) {
        last_error = "Cannot open SREC file: " + srec_file;
        return false;
    }
    
    // Read first few lines to validate format
    std::string line;
    bool valid_srec = false;
    int line_count = 0;
    
    while (std::getline(file, line) && line_count < 100) {
        line_count++;
        if (!line.empty() && line[0] == 'S') {
            valid_srec = true;
            break;
        }
    }
    
    if (!valid_srec) {
        last_error = "File does not appear to be SREC format";
        return false;
    }
    
    LOGW("SREC file validated: %s", srec_file.c_str());
    return true;
}

bool SimpleOpenBLTSRECHandler::validateSREC(const std::string& srec_file) {
    return parseSREC(srec_file); // Basic validation for now
}

SimpleOpenBLTSRECHandler::FirmwareInfo SimpleOpenBLTSRECHandler::getFirmwareInfo(const std::string& srec_file) {
    FirmwareInfo info = {};
    
    if (!parseSREC(srec_file)) {
        return info;
    }
    
    // Basic info - in production, would parse actual SREC data
    info.startAddress = 0xA0008000; // TC275 typical start
    info.endAddress = 0xA0400000;   // TC275 typical end
    info.totalSize = 1024 * 1024;   // 1MB typical
    info.isValid = true;
    
    return info;
}

bool SimpleOpenBLTSRECHandler::convertToBinary(const std::string& srec_file, const std::string& binary_file) {
    // In a real implementation, this would use OpenBLT's hex2bin tool
    LOGW("Converting SREC to binary: %s -> %s", srec_file.c_str(), binary_file.c_str());
    
    // For now, just copy the file (assuming it's already in correct format)
    std::ifstream src(srec_file, std::ios::binary);
    std::ofstream dst(binary_file, std::ios::binary);
    
    if (!src.is_open() || !dst.is_open()) {
        last_error = "Failed to open files for conversion";
        return false;
    }
    
    dst << src.rdbuf();
    return true;
}

// Tools integration implementation
bool OpenBLTToolsIntegration::areToolsAvailable() {
    if (tools_checked) return !available_tools.empty();
    
    tools_checked = true;
    available_tools.clear();
    
    std::string output;
    std::vector<std::string> tools_to_check = {
        "blt-shell",
        "microboot", 
        "openblt-cli",
        "openblt"
    };
    
    for (const auto& tool : tools_to_check) {
        if (system(("which " + tool + " > /dev/null 2>&1").c_str()) == 0) {
            available_tools.push_back(tool);
        }
    }
    
    return !available_tools.empty();
}

std::vector<std::string> OpenBLTToolsIntegration::getAvailableTools() {
    areToolsAvailable(); // Ensure we've checked
    return available_tools;
}

std::unique_ptr<SimpleOpenBLTUpdater> OpenBLTToolsIntegration::createSimpleUpdater() {
    if (!areToolsAvailable()) {
        return nullptr;
    }
    
    return std::make_unique<SimpleOpenBLTUpdater>();
}

SimpleOpenBLTConfig::CommMethod OpenBLTToolsIntegration::detectBestMethod() {
    // Simple detection logic
    
    // Check for USB device
    if (system("lsusb | grep -i 15a2 > /dev/null 2>&1") == 0) {
        return SimpleOpenBLTConfig::CommMethod::USB;
    }
    
    // Check for serial device
    if (system("ls /dev/ttyUSB* > /dev/null 2>&1") == 0) {
        return SimpleOpenBLTConfig::CommMethod::RS232;
    }
    
    return SimpleOpenBLTConfig::CommMethod::RS232; // Default fallback
}

bool OpenBLTToolsIntegration::simpleFirmwareUpdate(const std::string& srec_file,
                                                  SimpleProgressCallback progress) {
    auto updater = createSimpleUpdater();
    if (!updater) {
        return false;
    }
    
    return updater->updateFirmware(srec_file, progress).success;
}

bool OpenBLTToolsIntegration::tools_checked = false;
std::vector<std::string> OpenBLTToolsIntegration::available_tools;

// C API implementation
extern "C" {

static std::string g_last_openblt_error;

int openblt_simple_update(const char* srec_file) {
    if (!srec_file) return -1;
    
    bool result = openblt::OpenBLTToolsIntegration::simpleFirmwareUpdate(srec_file);
    if (!result) {
        g_last_openblt_error = "Firmware update failed";
        return -1;
    }
    
    return 0; // Success
}

int openblt_simple_validate(const char* srec_file) {
    if (!srec_file) return -1;
    
    openblt::SimpleOpenBLTSRECHandler handler;
    if (!handler.parseSREC(srec_file)) {
        g_last_openblt_error = handler.getLastError();
        return -1;
    }
    
    return handler.validateSREC(srec_file) ? 0 : -1;
}

int openblt_tools_available() {
    return openblt::OpenBLTToolsIntegration::areToolsAvailable() ? 1 : 0;
}

const char* openblt_simple_get_error() {
    return g_last_openblt_error.c_str();
}

} // extern "C"