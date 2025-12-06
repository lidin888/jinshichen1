#pragma once

#include <algorithm>
#include <cstdlib>
#include <fstream>
#include <map>
#include <sstream>
#include <string>
#include <filesystem>

#include "common/params.h"
#include "common/util.h"
#include "common/swaglog.h"
#include "system/hardware/base.h"

class HardwareRK3588 : public HardwareNone {
public:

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
  static void set_brightness(int percent) {
    percent = std::clamp(percent, 0, 100);
    const std::string base = backlight_base_path();
    if (base.empty()) {
      return;
    }

    try {
      const std::string max_str = util::read_file((base + "/max_brightness").c_str());
      const int max_value = std::stoi(max_str);
      if (max_value <= 0) {
        return;
      }
      const int target = std::clamp((percent * max_value + 50) / 100, 0, max_value);
      const std::string out = std::to_string(target);
      util::write_file((base + "/brightness").c_str(), out.data(), out.size());
    } catch (const std::exception &e) {
      LOGW("Failed to set brightness: %s", e.what());
    }
  }
  static void set_display_power(bool /*on*/) {}

  static bool get_ssh_enabled() { return Params().getBool("SshEnabled"); }
  static void set_ssh_enabled(bool enabled) { Params().putBool("SshEnabled", enabled); }

private:
  static std::string backlight_base_path() {
    static std::string cached_path;
    if (!cached_path.empty()) {
      return cached_path;
    }

    try {
      const std::filesystem::path base("/sys/class/backlight");
      if (!std::filesystem::exists(base)) {
        return "";
      }

      for (const auto &entry : std::filesystem::directory_iterator(base)) {
        const auto brightness = entry.path() / "brightness";
        const auto max_brightness = entry.path() / "max_brightness";
        if (std::filesystem::exists(brightness) && std::filesystem::exists(max_brightness)) {
          cached_path = entry.path().string();
          break;
        }
      }
    } catch (const std::exception &e) {
      LOGW("Failed to locate backlight path: %s", e.what());
    }

    return cached_path;
  }
};
