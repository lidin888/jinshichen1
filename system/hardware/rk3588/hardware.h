#pragma once

#include <cstdlib>
#include <fstream>
#include <map>
#include <sstream>
#include <string>

#include "common/params.h"
#include "common/util.h"
#include "system/hardware/base.h"

class HardwareRK3588 : public HardwareNone {
public:
  static bool PC() { return false; }
  static bool TICI() { return false; }
  static bool AGNOS() { return false; }

  static std::string get_os_version() {
    try {
      const std::string os_release = util::read_file("/etc/os-release");
      std::istringstream stream(os_release);
      std::string line;
      while (std::getline(stream, line)) {
        if (line.rfind("PRETTY_NAME=", 0) == 0) {
          std::string value = line.substr(std::string("PRETTY_NAME=").size());
          if (!value.empty() && value.front() == '"' && value.back() == '"') {
            value = value.substr(1, value.size() - 2);
          }
          return value;
        }
      }
    } catch (const std::exception &) {
    }
    return "Ubuntu 22.04 LTS";
  }

  static std::string get_name() {
    return "rk3588";
  }

  static cereal::InitData::DeviceType get_device_type() {
    return cereal::InitData::DeviceType::UNKNOWN;
  }

  static std::string get_serial() {
    try {
      std::string serial = util::read_file("/proc/cpuinfo");
      const std::string needle = "Serial\t\t: ";
      const auto pos = serial.find(needle);
      if (pos != std::string::npos) {
        const auto line_end = serial.find('\n', pos);
        return serial.substr(pos + needle.size(), line_end - (pos + needle.size()));
      }
    } catch (const std::exception &) {
    }
    return "rk3588";
  }

  static std::map<std::string, std::string> get_init_logs() {
    std::map<std::string, std::string> ret;
    try {
      ret["lsusb"] = util::check_output("lsusb");
    } catch (const std::exception &) {
    }
    return ret;
  }

  static void reboot() { std::system("sudo reboot"); }
  static void poweroff() { std::system("sudo poweroff"); }
  static void set_brightness(int /*percent*/) {}
  static void set_display_power(bool /*on*/) {}

  static bool get_ssh_enabled() { return Params().getBool("SshEnabled"); }
  static void set_ssh_enabled(bool enabled) { Params().putBool("SshEnabled", enabled); }
};
