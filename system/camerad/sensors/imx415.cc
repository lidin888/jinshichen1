#include "system/camerad/sensors/sensor.h"

namespace {
// Placeholder gains - standard Sony-like
const float sensor_analog_gains_IMX415[] = {
    1.0, 2.0, 4.0, 8.0, 16.0, 32.0, 64.0
};
}

#include <cmath>

IMX415::IMX415() {
  image_sensor = cereal::FrameData::ImageSensor::IMX415;
  pixel_size_mm = 0.00145; // 1.45um

  // RK3588 pipeline configures sensor to 1080p usually
  frame_width = 1920;
  frame_height = 1080;
  frame_stride = 1920*2;

  // Basic setup
  exposure_time_min = 5; // minimal feasible lines
  exposure_time_max = 1125 - 4; // VMAX - overhead (assuming 1080p VMAX=1125)

  // Gain setup
  // IMX415: 0-72dB. 0.3dB steps.
  // We'll define a reasonable set of analog gains for the planner/optimizer
  analog_gain_min_idx = 0;
  analog_gain_max_idx = 6;
  min_ev = exposure_time_min * sensor_analog_gains_IMX415[analog_gain_min_idx];
  max_ev = exposure_time_max * sensor_analog_gains_IMX415[analog_gain_max_idx];

  for(int i=0; i<=analog_gain_max_idx; i++) {
      sensor_analog_gains[i] = sensor_analog_gains_IMX415[i];
  }
}

std::vector<i2c_random_wr_payload> IMX415::getExposureRegisters(int exposure_time, int new_exp_g, bool dc_gain_enabled) const {
    // IMX415 Registers
    // SHR0 (Exposure): 0x3050 (Low), 0x3051 (Mid), 0x3052 (High)
    // Gain (Total): 0x3090 (Low), 0x3091 (High)
    // VMAX assumed 1125 for 1080p30.

    // 1. Calculate SHR0
    // Shutter = VMAX - IntegrationTime
    // If we don't know VMAX, we use a safe default or assume integration time is direct if using specialized mode.
    // Standard Sony: SHR0 = VMAX - Lines.
    int vmax = 1125;
    int shr0 = vmax - exposure_time;
    if (shr0 < 4) shr0 = 4; // limit

    // 2. Calculate Gain
    // Reg = dB / 0.3
    // dB = 20 * log10(gain)
    float gain_linear = sensor_analog_gains[new_exp_g];
    float gain_db = 20.0f * std::log10(gain_linear);
    int gain_reg = (int)(gain_db / 0.3f);

    return {
        // SHR0 (0x3050, 24-bit LE)
        {0x3050, (uint8_t)(shr0 & 0xFF)},
        {0x3051, (uint8_t)((shr0 >> 8) & 0xFF)},
        {0x3052, (uint8_t)((shr0 >> 16) & 0xFF)},

        // Gain (0x3090, 16-bit LE)
        {0x3090, (uint8_t)(gain_reg & 0xFF)},
        {0x3091, (uint8_t)((gain_reg >> 8) & 0xFF)}
    };
}

float IMX415::getExposureScore(float desired_ev, int exp_t, int exp_g_idx, float exp_gain, int gain_idx) const {
    // Standard score logic
    return std::abs(desired_ev - (exp_t * exp_gain));
}

int IMX415::getSlaveAddress(int port) const {
    return 0x1A; // Standard 7-bit I2C address
}
