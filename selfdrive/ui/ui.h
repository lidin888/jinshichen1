#pragma once

#include <eigen3/Eigen/Dense>
#include <memory>
#include <string>
#include <vector>

#include <QTimer>
#include <QColor>
#include <QFuture>

#include "cereal/messaging/messaging.h"
#include "common/mat.h"
#include "common/params.h"
#include "common/util.h"
#include "system/hardware/hw.h"
#include "cereal/log.capnp.h"

const int UI_BORDER_SIZE = 30;
const int UI_HEADER_HEIGHT = 420;

const int UI_FREQ = 20; // Hz
const int BACKLIGHT_OFFROAD = 50;

const Eigen::Matrix3f VIEW_FROM_DEVICE = (Eigen::Matrix3f() <<
  0.0, 1.0, 0.0,
  0.0, 0.0, 1.0,
  1.0, 0.0, 0.0).finished();

const Eigen::Matrix3f FCAM_INTRINSIC_MATRIX = (Eigen::Matrix3f() <<
  2648.0, 0.0, 1928.0 / 2,
  0.0, 2648.0, 1208.0 / 2,
  0.0, 0.0, 1.0).finished();

// tici ecam focal probably wrong? magnification is not consistent across frame
// Need to retrain model before this can be changed
const Eigen::Matrix3f ECAM_INTRINSIC_MATRIX = (Eigen::Matrix3f() <<
  567.0, 0.0, 1928.0 / 2,
  0.0, 567.0, 1208.0 / 2,
  0.0, 0.0, 1.0).finished();

typedef enum UIStatus {
  STATUS_DISENGAGED,
  STATUS_OVERRIDE,
  STATUS_ENGAGED,
  STATUS_ALCC,
} UIStatus;

const QColor bg_colors [] = {
  [STATUS_DISENGAGED] = QColor(0x17, 0x33, 0x49, 0xc8),
  [STATUS_OVERRIDE] = QColor(0x91, 0x9b, 0x95, 0xf1),
  [STATUS_ENGAGED] = QColor(0x17, 0x86, 0x44, 0xf1),
  [STATUS_ALCC] = QColor(0x22, 0xa0, 0xdc, 0xf1),
};

struct EopPlateDetectionUI {
  float x1 = 0.0f;
  float y1 = 0.0f;
  float x2 = 0.0f;
  float y2 = 0.0f;
  float confidence = 0.0f;
  int frame_width = 0;
  int frame_height = 0;
  std::string camera_id;
};

struct RecorderUISummary {
  bool running = false;
  bool recording = false;
  double lag_sec = -1.0;
  double last_msg_ms = 0.0;
  std::string stream;
  std::string error;
};

typedef struct UIScene {
  Eigen::Matrix3f view_from_calib = VIEW_FROM_DEVICE;
  Eigen::Matrix3f view_from_wide_calib = VIEW_FROM_DEVICE;

  cereal::LongitudinalPersonality personality;

  float light_sensor = -1;
  bool started, ignition, is_metric;
  uint64_t started_frame;
  bool lite = false;
  bool alcc_active = false;
  bool alcc_paused = false;
  bool dlp_laneless_active = false;
  int dlp_mode = 1;
  int display_mode = 0;
  int EOPUIHideHudSpeedKph = 0;
  bool EOPUIRainbow = false;
  bool EOPUIRadarTracks = false;
  bool convoy_active = false;
  cereal::EnhancedTrajectory::ConvoyLaneChangeHint convoy_lane_hint = cereal::EnhancedTrajectory::ConvoyLaneChangeHint::none;
  bool convoy_requires_signal = false;
  bool convoy_requires_torque = false;
  bool convoy_torque_confirmed = false;
  bool convoy_blocked = false;
  bool noo_active = false;
  std::string noo_lane_hint;
  bool noo_requires_signal = false;
  bool noo_requires_torque = false;
  bool noo_torque_confirmed = false;
  bool noo_blocked = false;
  bool nav_intent_available = false;
  std::string nav_intent_description;
  std::string nav_intent_severity;
  float nav_intent_distance = NAN;
  bool nav_intent_requires_lane_change = false;
  bool rear_left_available = false;
  bool rear_right_available = false;
  bool eopPlateFeatureEnabled = false;
  bool eopPlateOverlayActive = false;
  std::vector<EopPlateDetectionUI> eopPlateDetections;
  float eopPlateRoofRatio = 8.0f;
  float eopPlateWindshieldBias = 0.02f;
  float eopPlateFontScale = 1.0f;
  RecorderUISummary recorder_loopd;
  RecorderUISummary recorder_crashd;
  RecorderUISummary recorder_snapd;
  int recorder_loopd_severity = -1;
  int recorder_crashd_severity = -1;
  int recorder_snapd_severity = -1;
  bool recorder_storage_ok = true;
} UIScene;

class UIState : public QObject {
  Q_OBJECT

public:
  UIState(QObject* parent = 0);
  void updateStatus();
  inline bool engaged() const {
    return scene.started && (*sm)["selfdriveState"].getSelfdriveState().getEnabled();
  }

  std::unique_ptr<SubMaster> sm;
  UIStatus status;
  UIScene scene = {};
  QString language;

signals:
  void uiUpdate(const UIState &s);
  void offroadTransition(bool offroad);
  void engagedChanged(bool engaged);

private slots:
  void update();

private:
  QTimer *timer;
  bool started_prev = false;
  bool engaged_prev = false;
};

UIState *uiState();

// device management class
class Device : public QObject {
  Q_OBJECT

public:
  Device(QObject *parent = 0);
  bool isAwake() { return awake; }
  void setOffroadBrightness(int brightness) {
    offroad_brightness = std::clamp(brightness, 0, 100);
  }

private:
  bool awake = false;
  int interactive_timeout = 0;
  bool ignition_on = false;

  int offroad_brightness = BACKLIGHT_OFFROAD;
  int last_brightness = 0;
  FirstOrderFilter brightness_filter;
  QFuture<void> brightness_future;

  bool applyDisplayMode(const UIState &s, int timeout);
  void updateBrightness(const UIState &s);
  void updateWakefulness(const UIState &s);
  void setAwake(bool on);

signals:
  void displayPowerChanged(bool on);
  void interactiveTimeout();

public slots:
  void resetInteractiveTimeout(int timeout = -1);
  void update(const UIState &s);
};

Device *device();
void ui_update_params(UIState *s);
