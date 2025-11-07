#pragma once

#include <string>
#include <vector>
#include <cstdint>
#include <functional>

// Simple SREC handler using proven OpenBLT parser
// This provides basic SREC functionality without complex dependencies

namespace openblt {

/**
 * Simple S-record structure
 */
struct SimpleSRecord {
    uint8_t type;           // S0, S1, S2, S3, S5, S7, S8, S9
    uint8_t length;         // Data length
    uint32_t address;       // Address field
    std::vector<uint8_t> data; // Data payload
    uint8_t checksum;       // Checksum byte
    
    bool isValid() const;
    uint32_t getEndAddress() const { return address + data.size(); }
};

/**
 * Simple SREC file handler
 * 
 * This uses a minimal implementation of OpenBLT's proven SREC parser
 * to handle firmware files for TC275 and other OpenBLT devices.
 */
class SimpleSRECHandler {
public:
    /**
     * Parse an SREC file and extract firmware data
     */
    bool parseFile(const std::string& filename);
    
    /**
     * Get firmware information
     */
    struct FirmwareInfo {
        uint32_t startAddress = 0;
        uint32_t endAddress = 0;
        size_t totalSize = 0;
        bool isValid = false;
        std::string format; // "S1", "S2", "S3" etc.
    };
    
    FirmwareInfo getFirmwareInfo() const;
    
    /**
     * Convert SREC data to firmware blocks for OpenBLT programming
     */
    std::vector<openblt::FirmwareBlock> getFirmwareBlocks(uint32_t blockSize = 1024);
    
    /**
     * Validate the SREC file
     */
    bool validate() const;
    
    /**
     * Get raw parsed records
     */
    const std::vector<SimpleSRecord>& getRecords() const { return records; }
    
    /**
     * Clear all parsed data
     */
    void clear() { records.clear(); }

private:
    std::vector<SimpleSRecord> records;
    std::string last_error;
    
    // Basic SREC line parsing
    bool parseLine(const std::string& line, SimpleSRecord& record);
    uint8_t calculateChecksum(const std::vector<uint8_t>& data);
    bool validateChecksum(const SimpleSRecord& record);
};

/**
 * Simple firmware update using SREC files
 * 
 * This provides a basic interface for firmware updates that works with
 * the existing OpenBLT system but uses proven SREC parsing.
 */
class SimpleFirmwareUpdater {
public:
    /**
     * Update firmware from SREC file
     * 
     * @param srec_file Path to SREC file
     * @param progress Progress callback (0-100)
     * @return true if successful
     */
    bool updateFromSREC(const std::string& srec_file, 
                       std::function<void(int, const std::string&)> progress = nullptr);
    
    /**
     * Validate SREC firmware file
     */
    bool validateSREC(const std::string& srec_file);
    
    /**
     * Get firmware info from SREC file
     */
    SimpleSRECHandler::FirmwareInfo getSRECInfo(const std::string& srec_file);
    
    /**
     * Get last error message
     */
    std::string getLastError() const { return last_error; }

private:
    std::string last_error;
};

// C API for simple integration
extern "C" {
    /**
     * Parse SREC file and return basic info
     */
    int parse_srec_file(const char* filename, uint32_t* start_addr, uint32_t* end_addr, size_t* size);
    
    /**
     * Validate SREC file format
     */
    int validate_srec_file(const char* filename);
    
    /**
     * Get last error message
     */
    const char* get_srec_error();
}

} // namespace openblt