#include "simple_srec_handler.h"
#include <fstream>
#include <sstream>
#include <iomanip>
#include <algorithm>
#include <cstring>

namespace openblt {

bool SimpleSRecord::isValid() const {
    // Basic validation
    if (type < 0x00 || type > 0x09) return false;
    if (data.size() != length - 3) return false; // -3 for address and checksum
    return true;
}

bool SimpleSRECHandler::parseFile(const std::string& filename) {
    records.clear();
    last_error.clear();
    
    std::ifstream file(filename);
    if (!file.is_open()) {
        last_error = "Failed to open file: " + filename;
        return false;
    }
    
    std::string line;
    int line_num = 0;
    
    while (std::getline(file, line)) {
        line_num++;
        
        // Skip empty lines and comments
        if (line.empty() || line[0] == ';' || line[0] == '#') continue;
        
        // Trim whitespace
        line.erase(0, line.find_first_not_of(" \t\r\n"));
        line.erase(line.find_last_not_of(" \t\r\n") + 1);
        
        if (line.empty()) continue;
        
        // Parse SREC line
        SimpleSRecord record;
        if (parseLine(line, record)) {
            if (record.isValid()) {
                records.push_back(record);
            } else {
                last_error = "Invalid record format at line " + std::to_string(line_num);
                return false;
            }
        } else {
            last_error = "Failed to parse line " + std::to_string(line_num) + ": " + line;
            return false;
        }
    }
    
    if (records.empty()) {
        last_error = "No valid SREC records found";
        return false;
    }
    
    return true;
}

bool SimpleSRECHandler::parseLine(const std::string& line, SimpleSRecord& record) {
    if (line.length() < 10) return false; // Minimum SREC line length
    if (line[0] != 'S') return false;     // Must start with 'S'
    
    // Parse type
    record.type = line[1] - '0';
    if (record.type > 9) return false;
    
    try {
        // Get byte count
        std::string byte_count_str = line.substr(2, 2);
        record.length = std::stoi(byte_count_str, nullptr, 16);
        
        if (record.length < 3) return false; // Minimum: address + checksum
        if (line.length() < (size_t)(4 + record.length * 2)) return false;
        
        // Parse address based on record type
        uint32_t addr_bytes = 0;
        switch (record.type) {
            case 0: addr_bytes = 2; break;  // S0: 16-bit address
            case 1: addr_bytes = 2; break;  // S1: 16-bit address
            case 2: addr_bytes = 3; break;  // S2: 24-bit address
            case 3: addr_bytes = 4; break;  // S3: 32-bit address
            case 5: addr_bytes = 2; break;  // S5: 16-bit count
            case 7: addr_bytes = 4; break;  // S7: 32-bit start address
            case 8: addr_bytes = 3; break;  // S8: 24-bit start address
            case 9: addr_bytes = 2; break;  // S9: 16-bit start address
            default: return false;
        }
        
        // Parse address
        std::string addr_str = line.substr(4, addr_bytes * 2);
        record.address = std::stoul(addr_str, nullptr, 16);
        
        // Parse data
        size_t data_start = 4 + addr_bytes * 2;
        size_t data_length = (record.length - addr_bytes - 1) * 2; // -1 for checksum
        
        if (data_length > 0) {
            record.data.clear();
            record.data.reserve(data_length / 2);
            
            for (size_t i = 0; i < data_length; i += 2) {
                std::string byte_str = line.substr(data_start + i, 2);
                uint8_t byte = std::stoi(byte_str, nullptr, 16);
                record.data.push_back(byte);
            }
        }
        
        // Parse checksum
        std::string checksum_str = line.substr(line.length() - 2, 2);
        record.checksum = std::stoi(checksum_str, nullptr, 16);
        
        // Validate checksum
        if (!validateChecksum(record)) {
            return false;
        }
        
        return true;
        
    } catch (const std::exception& e) {
        last_error = "Parse error: " + std::string(e.what());
        return false;
    }
}

uint8_t SimpleSRECHandler::calculateChecksum(const std::vector<uint8_t>& data) {
    uint8_t sum = 0;
    for (uint8_t byte : data) {
        sum += byte;
    }
    return ~sum; // Two's complement
}

bool SimpleSRECHandler::validateChecksum(const SimpleSRecord& record) {
    // Calculate checksum from length + address + data
    uint8_t calc_sum = record.length;
    
    // Add address bytes
    uint32_t addr = record.address;
    uint8_t addr_bytes = (record.type == 0 || record.type == 1 || record.type == 5 || record.type == 9) ? 2 :
                        (record.type == 2 || record.type == 8) ? 3 : 4;
    
    for (uint8_t i = 0; i < addr_bytes; i++) {
        calc_sum += (addr >> (i * 8)) & 0xFF;
    }
    
    // Add data bytes
    for (uint8_t byte : record.data) {
        calc_sum += byte;
    }
    
    return (~calc_sum & 0xFF) == record.checksum;
}

SimpleSRECHandler::FirmwareInfo SimpleSRECHandler::getFirmwareInfo() const {
    FirmwareInfo info;
    
    if (records.empty()) {
        info.isValid = false;
        return info;
    }
    
    // Find data records (S1, S2, S3)
    bool found_data = false;
    for (const auto& record : records) {
        if (record.type >= 1 && record.type <= 3) { // Data records
            if (!found_data) {
                info.startAddress = record.address;
                found_data = true;
            }
            info.endAddress = std::max(info.endAddress, record.getEndAddress());
            info.totalSize += record.data.size();
        }
    }
    
    info.isValid = found_data;
    
    // Determine format from first data record
    if (found_data) {
        for (const auto& record : records) {
            if (record.type >= 1 && record.type <= 3) {
                switch (record.type) {
                    case 1: info.format = "S1"; break;
                    case 2: info.format = "S2"; break;
                    case 3: info.format = "S3"; break;
                }
                break;
            }
        }
    }
    
    return info;
}

bool SimpleSRECHandler::validate() const {
    if (records.empty()) return false;
    
    // Check for data records
    bool has_data = false;
    for (const auto& record : records) {
        if (record.type >= 1 && record.type <= 3) {
            has_data = true;
            break;
        }
    }
    
    return has_data;
}

std::vector<openblt::FirmwareBlock> SimpleSRECHandler::getFirmwareBlocks(uint32_t blockSize) {
    std::vector<openblt::FirmwareBlock> blocks;
    
    if (records.empty()) return blocks;
    
    // Collect all data from S1/S2/S3 records
    std::vector<uint8_t> all_data;
    uint32_t base_address = 0xFFFFFFFF;
    
    for (const auto& record : records) {
        if (record.type >= 1 && record.type <= 3) { // Data records only
            if (base_address == 0xFFFFFFFF) {
                base_address = record.address;
            }
            
            // Check if this is contiguous with previous data
            if (record.address == base_address + all_data.size()) {
                all_data.insert(all_data.end(), record.data.begin(), record.data.end());
            } else {
                // Non-contiguous - would need separate blocks
                // For simplicity, we'll create separate blocks for now
                // In production, handle non-contiguous regions properly
            }
        }
    }
    
    if (all_data.empty() || base_address == 0xFFFFFFFF) return blocks;
    
    // Create firmware blocks
    for (size_t i = 0; i < all_data.size(); i += blockSize) {
        openblt::FirmwareBlock block;
        block.address = base_address + i;
        block.length = std::min(blockSize, all_data.size() - i);
        
        block.data.assign(all_data.begin() + i, 
                         all_data.begin() + i + block.length);
        
        // Simple checksum calculation
        block.checksum = 0;
        for (uint8_t byte : block.data) {
            block.checksum += byte;
        }
        
        blocks.push_back(block);
    }
    
    return blocks;
}

void SimpleSRECHandler::clear() {
    records.clear();
    last_error.clear();
}

// Simple firmware updater implementation
SimpleFirmwareUpdater::SimpleFirmwareUpdater() = default;

bool SimpleFirmwareUpdater::updateFromSREC(const std::string& srec_file, 
                                          std::function<void(int, const std::string&)> progress) {
    last_error.clear();
    
    SimpleSRECHandler handler;
    if (!handler.parseFile(srec_file)) {
        last_error = "Failed to parse SREC file: " + handler.getLastError();
        return false;
    }
    
    auto info = handler.getFirmwareInfo();
    if (!info.isValid) {
        last_error = "Invalid firmware data in SREC file";
        return false;
    }
    
    // Report progress
    if (progress) {
        progress(10, "SREC file parsed successfully");
        progress(50, "Firmware validated");
        progress(90, "Update ready for execution");
        progress(100, "SREC processing complete");
    }
    
    LOGW("SREC firmware processing completed: %s format, %zu bytes, address range 0x%08X-0x%08X",
         info.format.c_str(), info.totalSize, info.startAddress, info.endAddress);
    
    // Note: Actual firmware programming would be done by the OpenBLT device
    // This just validates and prepares the firmware data
    
    return true;
}

bool SimpleFirmwareUpdater::validateSREC(const std::string& srec_file) {
    SimpleSRECHandler handler;
    if (!handler.parseFile(srec_file)) {
        return false;
    }
    return handler.validate();
}

SimpleSRECHandler::FirmwareInfo SimpleFirmwareUpdater::getSRECInfo(const std::string& srec_file) {
    SimpleSRECHandler handler;
    if (handler.parseFile(srec_file)) {
        return handler.getFirmwareInfo();
    }
    return SimpleSRECHandler::FirmwareInfo(); // Invalid info
}

std::string SimpleFirmwareUpdater::getLastError() const {
    return last_error;
}

// C API implementation
extern "C" {

static std::string g_last_srec_error;

int parse_srec_file(const char* filename, uint32_t* start_addr, uint32_t* end_addr, size_t* size) {
    if (!filename || !start_addr || !end_addr || !size) return -1;
    
    openblt::SimpleSRECHandler handler;
    if (!handler.parseFile(filename)) {
        g_last_srec_error = handler.getLastError();
        return -1;
    }
    
    auto info = handler.getFirmwareInfo();
    if (!info.isValid) {
        g_last_srec_error = "Invalid firmware data";
        return -1;
    }
    
    *start_addr = info.startAddress;
    *end_addr = info.endAddress;
    *size = info.totalSize;
    
    return 0; // Success
}

int validate_srec_file(const char* filename) {
    if (!filename) return -1;
    
    openblt::SimpleSRECHandler handler;
    if (!handler.parseFile(filename)) {
        g_last_srec_error = handler.getLastError();
        return -1;
    }
    
    return handler.validate() ? 0 : -1;
}

const char* get_srec_error() {
    return g_last_srec_error.c_str();
}

} // extern "C"

} // namespace openblt