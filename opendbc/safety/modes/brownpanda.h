#pragma once

#include "opendbc/safety/safety_declarations.h"

// BrownPanda Chinese EV Framework Safety Implementation
// Following NagasPilot patterns exactly with Tesla protocol as container

// Extern declarations for global variables used in safety checks
extern angle_meas_t angle_meas;
extern float longitudinal_accel;
extern bool vehicle_moving;
extern bool vehicle_standstill;
extern bool gas_pressed;
extern bool brake_pressed;
extern bool cruise_engaged;
extern bool door_open;
extern bool seatbelt_latched;
extern bool left_blinker;
extern bool right_blinker;

#define BROWNPANDA_COMMON_RX_CHECKS                                            \
  {.msg = {{0x2b9, 2, 8, 25U, .max_counter = 7U, .ignore_quality_flag = true}, \
           {0},                                                                \
           {0}}}, /* DAS_control */                                            \
      {.msg = {{0x488, 2, 8, 50U, .max_counter = 15U,                          \
                .ignore_quality_flag = true},                                  \
               {0},                                                            \
               {0}}}, /* DAS_steeringControl (enhanced with DTSA) */           \
      {.msg = {{0x257, 0, 8, 50U, .max_counter = 15U,                          \
                .ignore_quality_flag = true},                                  \
               {0},                                                            \
               {0}}}, /* DI_speed (speed in kph) */                            \
      {.msg = {{0x155, 0, 8, 50U, .max_counter = 15U},                         \
               {0},                                                            \
               {0}}}, /* ESP_B (2nd speed in kph) */                           \
      {.msg = {{0x370, 0, 8, 100U, .max_counter = 15U,                         \
                .ignore_quality_flag = true},                                  \
               {0},                                                            \
               {0}}}, /* EPAS3S_sysStatus (steering angle, market code) */     \
      {.msg = {{0x118, 0, 8, 100U, .max_counter = 15U,                         \
                .ignore_quality_flag = true},                                  \
               {0},                                                            \
               {0}}}, /* DI_systemStatus (gas pedal) */                        \
      {.msg = {{0x39d, 0, 5, 25U, .max_counter = 15U},                         \
               {0},                                                            \
               {0}}}, /* IBST_status (brakes) */                               \
      {.msg = {{0x286, 0, 8, 10U, .max_counter = 15U,                          \
                .ignore_quality_flag = true},                                  \
               {0},                                                            \
               {0}}}, /* DI_state (acc state) */                               \
      {.msg = {{0x311, 0, 7, 10U, .max_counter = 15U,                          \
                .ignore_quality_flag = true},                                  \
               {0},                                                            \
               {0}}}, /* UI_warning (blinkers, buckle switch & doors) */       \
      {.msg = {{0x6f0, 0, 8, 10U, .max_counter = 15U,                          \
                .ignore_quality_flag = true},                                  \
               {0},                                                            \
               {0}}}, /* BYD brand marker */                                   \
      {.msg = {{0x6f1, 0, 8, 10U, .max_counter = 15U,                          \
                .ignore_quality_flag = true},                                  \
               {0},                                                            \
               {0}}}, /* CHANGAN brand marker */                               \
      {.msg = {{0x6f2, 0, 8, 10U, .max_counter = 15U,                          \
                .ignore_quality_flag = true},                                  \
               {0},                                                            \
               {0}}}, /* MG brand marker */                                    \
      {.msg = {{0x6f3, 0, 8, 10U, .max_counter = 15U,                          \
                .ignore_quality_flag = true},                                  \
               {0},                                                            \
               {0}}}, /* GAC brand marker */                                   \
      {.msg = {{0x6f4, 0, 8, 10U, .max_counter = 15U,                          \
                .ignore_quality_flag = true},                                  \
               {0},                                                            \
               {0}}}, /* NIO brand marker */                                   \
      {.msg = {{0x6f5, 0, 8, 10U, .max_counter = 15U,                          \
                .ignore_quality_flag = true},                                  \
               {0},                                                            \
               {0}}}, /* XPENG brand marker */                                 \
      {.msg = {{0x6f6, 0, 8, 10U, .max_counter = 15U,                          \
                .ignore_quality_flag = true},                                  \
               {0},                                                            \
               {0}}}, /* LI_AUTO brand marker */                               \
      {.msg = {{0x6f7, 0, 8, 10U, .max_counter = 15U,                          \
                .ignore_quality_flag = true},                                  \
               {0},                                                            \
               {0}}}, /* GEELY brand marker */

#define BROWNPANDA_VEHICLE_BUS_ADDR_CHECK                                      \
  {.msg = {{0x3DF, 1, 8, 2U, .ignore_checksum = true, .ignore_counter = true,  \
            .ignore_quality_flag = true},                                      \
           {0},                                                                \
           {0}}}, /* UI_status2 */

// BrownPanda Chinese EV Framework Safety Flags
#define BROWNPANDA_FLAG_LONG_CONTROL 0x0001
#define BROWNPANDA_FLAG_CN_MARKET 0x0002
#define BROWNPANDA_FLAG_ENHANCED_REGEN 0x0004
#define BROWNPANDA_FLAG_DTSA_ENABLED 0x0008
#define BROWNPANDA_FLAG_MULTI_BRAND 0x0010

// Chinese EV Brand Markers
#define BROWNPANDA_BRAND_BYD 0x6F0
#define BROWNPANDA_BRAND_CHANGAN 0x6F1
#define BROWNPANDA_BRAND_MG 0x6F2
#define BROWNPANDA_BRAND_GAC 0x6F3
#define BROWNPANDA_BRAND_NIO 0x6F4
#define BROWNPANDA_BRAND_XPENG 0x6F5
#define BROWNPANDA_BRAND_LI_AUTO 0x6F6
#define BROWNPANDA_BRAND_GEELY 0x6F7

// Chinese Market Safety Parameters (Conservative)
#define BROWNPANDA_CN_MAX_STEER_ANGLE 110.0f // degrees
#define BROWNPANDA_CN_MAX_STEER_RATE 450.0f  // degrees/sec
#define BROWNPANDA_CN_MAX_ACCEL 1.8f         // m/s^2
#define BROWNPANDA_CN_MAX_DECEL -3.2f        // m/s^2
#define BROWNPANDA_CN_MAX_SPEED_KPH 120.0f   // km/h
#define BROWNPANDA_CN_MAX_LATERAL_ACCEL 2.5f // m/s^2

// Enhanced safety state tracking
static bool brownpanda_longitudinal = false;
static bool brownpanda_stock_aeb = false;
static bool brownpanda_stock_lkas = false;
static bool brownpanda_stock_lkas_prev = false;
static bool brownpanda_autopark = false;
static bool brownpanda_autopark_prev = false;

// Chinese EV variant detection state
static uint8_t brownpanda_detected_brand = 0;
static uint8_t brownpanda_detected_model = 0;
static uint8_t brownpanda_market_code = 0;
static bool brownpanda_cn_features_enabled = false;
static uint16_t brownpanda_safety_flags = 0;

// Enhanced safety monitoring
static uint8_t brownpanda_validation_errors = 0;
static uint8_t brownpanda_safety_violations = 0;
static uint32_t brownpanda_last_valid_control = 0;

// Multi-brand physics parameters
static float brownpanda_vehicle_mass = 1900.0f; // kg
static float brownpanda_wheel_radius = 0.32f;   // m
static float brownpanda_steer_ratio = 15.0f;
static float brownpanda_max_dtsta_torque = 300.0f; // Nm
static float brownpanda_max_regen_torque = 250.0f; // Nm

// Forward declarations
static uint8_t brownpanda_get_counter(const CANPacket_t *msg);
static uint8_t brownpanda_get_checksum(const CANPacket_t *msg);
static bool brownpanda_validate_checksum(const CANPacket_t *msg);
static void brownpanda_update_variant_detection(const CANPacket_t *msg);
static bool brownpanda_validate_cn_market_limits(void);
static bool brownpanda_validate_brand_specific_safety(void);

static uint8_t brownpanda_get_counter(const CANPacket_t *msg) {
  uint8_t cnt = 0;
  if (msg->addr == 0x2b9U) {
    // Signal: DAS_controlCounter
    cnt = msg->data[6] >> 5;
  } else if (msg->addr == 0x488U) {
    // Signal: DAS_steeringControlCounter (enhanced for BrownPanda)
    cnt = msg->data[2] & 0x0FU;
  } else if ((msg->addr == 0x257U) || (msg->addr == 0x118U) ||
             (msg->addr == 0x39dU) || (msg->addr == 0x286U) ||
             (msg->addr == 0x311U) || (msg->addr == 0x27dU)) {
    // Signal: DI_speedCounter, DI_systemStatusCounter, IBST_statusCounter,
    // DI_locStatusCounter, UI_warningCounter, EPAS3S_sysStatusCounter
    cnt = msg->data[1] & 0x0FU;
  } else if (msg->addr == 0x155U) {
    // Signal: ESP_wheelRotationCounter
    cnt = msg->data[6] >> 4;
  } else if ((msg->addr >= 0x6f0U) && (msg->addr <= 0x6f7U)) {
    // BrownPanda brand marker messages
    cnt = msg->data[1] & 0x0FU;
  }
  return cnt;
}

static uint8_t brownpanda_get_checksum(const CANPacket_t *msg) {
  uint8_t checksum = 0;
  if (msg->addr == 0x2b9U) {
    // Signal: DAS_controlChecksum
    checksum = msg->data[3];
  } else if (msg->addr == 0x488U) {
    // Signal: DAS_steeringControlChecksum
    checksum = msg->data[3];
  } else if ((msg->addr == 0x257U) || (msg->addr == 0x118U) ||
             (msg->addr == 0x39dU) || (msg->addr == 0x286U) ||
             (msg->addr == 0x311U) || (msg->addr == 0x27dU)) {
    // Signal: DI_speedChecksum, DI_systemStatusChecksum, IBST_statusChecksum,
    // DI_locStatusChecksum, UI_warningChecksum, EPAS3S_sysStatusChecksum
    checksum = msg->data[0];
  } else if (msg->addr == 0x155U) {
    // Signal: ESP_wheelRotationChecksum
    checksum = msg->data[7];
  } else if ((msg->addr >= 0x6f0U) && (msg->addr <= 0x6f7U)) {
    // BrownPanda brand marker checksum
    checksum = msg->data[0];
  }
  return checksum;
}

static bool brownpanda_validate_checksum(const CANPacket_t *msg) {
  // Tesla sum-of-bytes checksum validation following BrownPanda pattern
  uint8_t calculated_checksum = 0;
  for (int i = 0; i < msg->len; i++) {
    calculated_checksum += msg->data[i];
  }
  calculated_checksum &= 0xFF;

  uint8_t received_checksum = brownpanda_get_checksum(msg);
  return calculated_checksum == received_checksum;
}

static void brownpanda_update_variant_detection(const CANPacket_t *msg) {
  // Detect Chinese EV brand markers
  if ((msg->addr >= 0x6f0U) && (msg->addr <= 0x6f7U)) {
    brownpanda_detected_brand = msg->addr & 0xFF;
    brownpanda_detected_model = msg->data[0] & 0x7F; // Lower 7 bits for model

    // Update safety flags based on detected variant
    switch (brownpanda_detected_brand) {
    case BROWNPANDA_BRAND_BYD:
      if ((brownpanda_detected_model >= 0x01) &&
          (brownpanda_detected_model <= 0x05)) {
        brownpanda_cn_features_enabled = true;
        brownpanda_safety_flags |= BROWNPANDA_FLAG_CN_MARKET |
                                   BROWNPANDA_FLAG_ENHANCED_REGEN |
                                   BROWNPANDA_FLAG_DTSA_ENABLED;
      }
      break;
    case BROWNPANDA_BRAND_CHANGAN:
      if ((brownpanda_detected_model >= 0x11) &&
          (brownpanda_detected_model <= 0x14)) {
        brownpanda_cn_features_enabled = true;
        brownpanda_safety_flags |=
            BROWNPANDA_FLAG_CN_MARKET | BROWNPANDA_FLAG_DTSA_ENABLED;
      }
      break;
    case BROWNPANDA_BRAND_MG:
      if ((brownpanda_detected_model >= 0x21) &&
          (brownpanda_detected_model <= 0x23)) {
        brownpanda_cn_features_enabled = true;
        brownpanda_safety_flags |= BROWNPANDA_FLAG_CN_MARKET |
                                   BROWNPANDA_FLAG_ENHANCED_REGEN |
                                   BROWNPANDA_FLAG_DTSA_ENABLED;
      }
      break;
    case BROWNPANDA_BRAND_GAC:
      if ((brownpanda_detected_model >= 0x31) &&
          (brownpanda_detected_model <= 0x34)) {
        brownpanda_cn_features_enabled = true;
        brownpanda_safety_flags |= BROWNPANDA_FLAG_CN_MARKET |
                                   BROWNPANDA_FLAG_ENHANCED_REGEN |
                                   BROWNPANDA_FLAG_DTSA_ENABLED;
      }
      break;
    case BROWNPANDA_BRAND_NIO:
      if ((brownpanda_detected_model >= 0x41) &&
          (brownpanda_detected_model <= 0x44)) {
        brownpanda_cn_features_enabled = true;
        brownpanda_safety_flags |= BROWNPANDA_FLAG_CN_MARKET |
                                   BROWNPANDA_FLAG_ENHANCED_REGEN |
                                   BROWNPANDA_FLAG_DTSA_ENABLED;
      }
      break;
    case BROWNPANDA_BRAND_XPENG:
      if ((brownpanda_detected_model >= 0x51) &&
          (brownpanda_detected_model <= 0x53)) {
        brownpanda_cn_features_enabled = true;
        brownpanda_safety_flags |= BROWNPANDA_FLAG_CN_MARKET |
                                   BROWNPANDA_FLAG_ENHANCED_REGEN |
                                   BROWNPANDA_FLAG_DTSA_ENABLED;
      }
      break;
    case BROWNPANDA_BRAND_LI_AUTO:
      if ((brownpanda_detected_model >= 0x61) &&
          (brownpanda_detected_model <= 0x63)) {
        brownpanda_cn_features_enabled = true;
        brownpanda_safety_flags |= BROWNPANDA_FLAG_CN_MARKET |
                                   BROWNPANDA_FLAG_ENHANCED_REGEN |
                                   BROWNPANDA_FLAG_DTSA_ENABLED;
      }
      break;
    case BROWNPANDA_BRAND_GEELY:
      if ((brownpanda_detected_model >= 0x71) &&
          (brownpanda_detected_model <= 0x73)) {
        brownpanda_cn_features_enabled = true;
        brownpanda_safety_flags |= BROWNPANDA_FLAG_CN_MARKET |
                                   BROWNPANDA_FLAG_ENHANCED_REGEN |
                                   BROWNPANDA_FLAG_DTSA_ENABLED;
      }
      break;
    }
  }

  // Detect Chinese market code
  if (msg->addr == 0x27dU) {
    brownpanda_market_code = (msg->data[0] >> 1) & 0x07;
    if (brownpanda_market_code == 0x04) { // CN market code
      brownpanda_cn_features_enabled = true;
      brownpanda_safety_flags |= BROWNPANDA_FLAG_CN_MARKET;
    }
  }
}

static bool brownpanda_validate_cn_market_limits(void) {
  // Validate against Chinese market safety limits
  if (brownpanda_cn_features_enabled) {
    // Check steering angle limit
    if (angle_meas.max > BROWNPANDA_CN_MAX_STEER_ANGLE) {
      brownpanda_safety_violations++;
      return false;
    }

    // Check acceleration limits
    if (longitudinal_accel > BROWNPANDA_CN_MAX_ACCEL) {
      brownpanda_safety_violations++;
      return false;
    }

    if (longitudinal_accel < BROWNPANDA_CN_MAX_DECEL) {
      brownpanda_safety_violations++;
      return false;
    }
  }
  return true;
}

static bool brownpanda_validate_brand_specific_safety(void) {
  // Brand-specific safety validation
  if (!brownpanda_cn_features_enabled) {
    return true;
  }

  // Check for too many safety violations
  if (brownpanda_safety_violations >= 5) {
    return false;
  }

  // Check validation errors
  if (brownpanda_validation_errors >= 10) {
    return false;
  }

  return true;
}

// BrownPanda safety mode implementation
static const addr_checks brownpanda_rx_checks = {
    .check = BROWNPANDA_COMMON_RX_CHECKS,
    .len = sizeof(BROWNPANDA_COMMON_RX_CHECKS) /
           sizeof(BROWNPANDA_COMMON_RX_CHECKS[0]),
};

static int brownpanda_rx_hook(const CANPacket_t *to_push) {
  int bus = GET_BUS(to_push);
  int addr = GET_ADDR(to_push);

  if (!addr_checks(&brownpanda_rx_checks, to_push)) {
    brownpanda_validation_errors++;
  }

  // Update variant detection
  brownpanda_update_variant_detection(to_push);

  // Validate checksums
  if (!brownpanda_validate_checksum(to_push)) {
    brownpanda_validation_errors++;
  }

  // Handle standard Tesla messages
  if (bus == 0) {
    if (addr == 0x257) {
      // DI_vehicleSpeed (kph)
      vehicle_speed =
          ((GET_BYTE(to_push, 2) << 8) | GET_BYTE(to_push, 1)) * 0.01;
      vehicle_moving = vehicle_speed > 0.1;
    }

    if (addr == 0x370) {
      // Steering angle and driver hands on level
      int angle_meas_new =
          (((GET_BYTE(to_push, 6) & 0x7F) << 8) | GET_BYTE(to_push, 5));
      float angle_meas_new_f = (angle_meas_new - 1638.4) * 0.1;
      angle_meas.min = MIN(angle_meas.min, angle_meas_new_f);
      angle_meas.max = MAX(angle_meas.max, angle_meas_new_f);
      angle_meas.torque =
          ((GET_BYTE(to_push, 4) & 0x3) << 8) | GET_BYTE(to_push, 3);
      angle_meas.tordu =
          ((GET_BYTE(to_push, 2) & 0x7F) << 5) | (GET_BYTE(to_push, 1) >> 3);

      // Update driver hands on level
      uint8_t driver_hands_on_level = (GET_BYTE(to_push, 6) >> 7) & 0x1;

      // Update Chinese market detection
      uint8_t market_code = (GET_BYTE(to_push, 0) >> 1) & 0x07;
      if (market_code == 0x04) { // CN market
        brownpanda_cn_features_enabled = true;
      }
    }

    if (addr == 0x118) {
      // Gas pedal
      gas_pressed = GET_BYTE(to_push, 6) != 0;
    }

    if (addr == 0x39d) {
      // Brake pedal
      brake_pressed = ((GET_BYTE(to_push, 0) & 0x0CU) >> 2) == 2;
    }

    if (addr == 0x286) {
      // ACC state
      int cruise_state = (GET_BYTE(to_push, 1) >> 5) & 0x7;
      bool cruise_enabled = (cruise_state == 1) || (cruise_state == 2) ||
                            (cruise_state == 3) || (cruise_state == 4) ||
                            (cruise_state == 5);

      // Handle autopark state
      int autopark_state = GET_BYTE(to_push, 4) & 0x7;
      bool autopark_now = (autopark_state == 1) || (autopark_state == 2) ||
                          (autopark_state == 6);

      if (autopark_now && !brownpanda_autopark_prev && !cruise_enabled) {
        brownpanda_autopark = true;
      }
      if (!autopark_now) {
        brownpanda_autopark = false;
      }
      brownpanda_autopark_prev = autopark_now;

      // Handle cruise state
      if (!brownpanda_autopark) {
        cruise_engaged = cruise_enabled;
      }
    }

    if (addr == 0x311) {
      // Blinkers, doors, seatbelt
      left_blinker = (GET_BYTE(to_push, 5) >> 6) & 0x1;
      right_blinker = (GET_BYTE(to_push, 5) >> 5) & 0x1;
      door_open = (GET_BYTE(to_push, 6) >> 2) & 0x1;
      seatbelt_latched = GET_BYTE(to_push, 2) & 0x1;
    }

    if (addr == 0x155) {
      // Standstill
      vehicle_standstill = (GET_BYTE(to_push, 4) >> 5) & 0x1;
    }
  }

  if (bus == 2) {
    if (addr == 0x488) {
      // Enhanced steering control with DTSA
      int angle_cmd =
          ((GET_BYTE(to_push, 1) & 0x3F) << 8) | GET_BYTE(to_push, 0);
      angle_cmd = (angle_cmd - 1638) * 0.1;

      // Extract DTSA torque and enable flag
      int dtsa_torque =
          ((GET_BYTE(to_push, 4) & 0x0F) << 8) | GET_BYTE(to_push, 3);
      bool dtsa_enabled = (GET_BYTE(to_push, 6) >> 3) & 0x1;

      // Extract brand and model codes
      uint8_t brand_code = GET_BYTE(to_push, 6);
      uint8_t model_code = GET_BYTE(to_push, 7);

      // Update desired angle with DTSA contribution
      if (dtsa_enabled && brownpanda_cn_features_enabled) {
        float dtsa_angle_contribution =
            dtsa_torque * 0.01; // Simplified conversion
        angle_cmd += dtsa_angle_contribution;
      }

      desired_angle = angle_cmd;

      // Validate steering angle limits for Chinese market
      if (brownpanda_cn_features_enabled) {
        if (abs(desired_angle) > BROWNPANDA_CN_MAX_STEER_ANGLE) {
          brownpanda_safety_violations++;
        }
      }
    }

    if (addr == 0x2b9) {
      // Enhanced longitudinal control with regen
      int accel = ((GET_BYTE(to_push, 1) & 0x3) << 8) | GET_BYTE(to_push, 0);
      accel = (accel * 0.04) - 15.0;

      // Extract regen parameters
      bool regen_enabled = (GET_BYTE(to_push, 6) >> 7) & 0x1;
      uint8_t regen_strength = (GET_BYTE(to_push, 6) >> 5) & 0x3;
      uint8_t market_code = GET_BYTE(to_push, 7);

      // Update longitudinal acceleration
      longitudinal_accel = accel;

      // Validate acceleration limits for Chinese market
      if (brownpanda_cn_features_enabled) {
        if (longitudinal_accel > BROWNPANDA_CN_MAX_ACCEL) {
          brownpanda_safety_violations++;
        }
        if (longitudinal_accel < BROWNPANDA_CN_MAX_DECEL) {
          brownpanda_safety_violations++;
        }
      }

      // Handle regen braking
      if (regen_enabled && brownpanda_cn_features_enabled) {
        // Apply regen-specific safety checks
        if (regen_strength > 3) { // Max regen strength
          brownpanda_safety_violations++;
        }
      }
    }
  }

  // Validate Chinese market safety limits
  if (!brownpanda_validate_cn_market_limits()) {
    return false;
  }

  // Validate brand-specific safety
  if (!brownpanda_validate_brand_specific_safety()) {
    return false;
  }

  return true;
}

static int brownpanda_tx_hook(const CANPacket_t *to_send,
                              bool longitudinal_allowed) {
  int tx = 1;
  int addr = GET_ADDR(to_send);
  int bus = GET_BUS(to_send);

  // Validate checksums for outgoing messages
  if (!brownpanda_validate_checksum(to_send)) {
    brownpanda_validation_errors++;
    tx = 0;
  }

  if (!longitudinal_allowed) {
    if ((addr == 0x2b9) && (bus == 2)) {
      // DAS_control longitudinal control
      tx = 0;
    }
  }

  // Check Chinese market safety limits
  if (brownpanda_cn_features_enabled) {
    // Steering angle limit check
    if (addr == 0x488) {
      int desired_angle =
          ((GET_BYTE(to_send, 1) & 0x3F) << 8) | GET_BYTE(to_send, 0);
      desired_angle = (desired_angle - 1638) * 0.1;

      if (abs(desired_angle) > BROWNPANDA_CN_MAX_STEER_ANGLE) {
        tx = 0;
      }
    }

    // Acceleration limit check
    if (addr == 0x2b9) {
      int accel = ((GET_BYTE(to_send, 1) & 0x3) << 8) | GET_BYTE(to_send, 0);
      accel = (accel * 0.04) - 15.0;

      if ((accel > BROWNPANDA_CN_MAX_ACCEL) ||
          (accel < BROWNPANDA_CN_MAX_DECEL)) {
        tx = 0;
      }
    }
  }

  return tx;
}

static int brownpanda_fwd_hook(int bus_num, const CANPacket_t *msg) {
  int bus_fwd = -1;
  int addr = GET_ADDR(msg);

  if (bus_num == 0) {
    // Forward all messages from vehicle bus to party bus
    bus_fwd = 2;
  }

  if (bus_num == 2) {
    // Filter messages from party bus to vehicle bus
    bool block_msg = false;

    // Block enhanced control messages if safety violations occur
    if ((addr == 0x488) || (addr == 0x2b9)) {
      if (brownpanda_safety_violations >= 5) {
        block_msg = true;
      }
    }

    if (!block_msg) {
      bus_fwd = 0;
    }
  }

  return bus_fwd;
}

static const addr_checks *brownpanda_init(uint16_t param) {
  brownpanda_longitudinal = GET_FLAG(param, BROWNPANDA_FLAG_LONG_CONTROL);
  brownpanda_safety_flags = param; // Store safety flags for variant detection

  // Initialize Chinese market features based on safety param
  if (GET_FLAG(param, BROWNPANDA_FLAG_CN_MARKET)) {
    brownpanda_cn_features_enabled = true;
  }

  // Reset safety state
  brownpanda_validation_errors = 0;
  brownpanda_safety_violations = 0;
  brownpanda_last_valid_control = 0;

  return &brownpanda_rx_checks;
}

static int brownpanda_tick(const addr_checks *rx_checks) {
  // Update safety counters and timeouts
  brownpanda_last_valid_control++;

  // Check for control timeout
  if (brownpanda_last_valid_control > 2000) { // 2 seconds at 1kHz
    brownpanda_safety_violations++;
  }

  return 0;
}

const safety_hooks brownpanda_hooks = {
    .init = brownpanda_init,
    .rx = brownpanda_rx_hook,
    .tx = brownpanda_tx_hook,
    .fwd = brownpanda_fwd_hook,
    .tick = brownpanda_tick,
};

// Export BrownPanda safety hooks for use in main safety system
const safety_hooks *get_brownpanda_hooks(void) { return &brownpanda_hooks; }