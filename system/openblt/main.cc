#include <iostream>
#include <csignal>
#include <memory>
#include <systemd/sd-daemon.h>

#include "openblt_service.h"
#include "simple_openblt_tools.h"

std::unique_ptr<openblt::OpenBLTService> g_service;

void signal_handler(int signal) {
    if (g_service) {
        std::cout << "Received signal " << signal << ", shutting down..." << std::endl;
        g_service->shutdown();
    }
}

void print_usage(const char* program_name) {
    std::cout << "Usage: " << program_name << " [options]" << std::endl;
    std::cout << "Options:" << std::endl;
    std::cout << "  --help         Show this help message" << std::endl;
}

int main(int argc, char* argv[]) {
    std::cout << "OpenBLT Service (Simple Integration) starting..." << std::endl;
    
    // Setup signal handlers
    std::signal(SIGINT, signal_handler);
    std::signal(SIGTERM, signal_handler);
    
    try {
        // Create simple OpenBLT service
        g_service = std::make_unique<openblt::OpenBLTService>();
        
        // Notify systemd we're ready
        sd_notify(0, "READY=1");
        
        // Run service
        g_service->run();
        
    } catch (const std::exception& e) {
        std::cerr << "OpenBLT Service error: " << e.what() << std::endl;
        sd_notify(0, "STATUS=Service failed");
        return 1;
    }
    
    std::cout << "OpenBLT Service stopped" << std::endl;
    sd_notify(0, "STOPPING=1");
    return 0;
}