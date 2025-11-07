#include "selfdrive/ui/ui.h"

#include <algorithm>
#include <cmath>

#include <QtConcurrent>

#include "common/params.h"
#include "common/transformations/orientation.hpp"
#include "common/swaglog.h"
#include "common/util.h"
#include "common/watchdog.h"
#include "system/hardware/hw.h"

#define BACKLIGHT_DT 0.05
#define BACKLIGHT_TS 10.00

static void update_sockets(UIState *s) {
  s->sm->update(0);
}

static void update_state(UIState *s) {
  SubMaster &sm = *(s->sm);
  UIScene &scene = s->scene;

  if (sm.updated("liveCalibration")) {
    auto list2rot = [](const capnp::List<float>::Reader &rpy_list) ->Eigen::Matrix3f {
      return euler2rot({rpy_list[0], rpy_list[1], rpy_list[2]}).cast<float>();
    };

    auto live_calib = sm["liveCalibration"].getLiveCalibration();
    if (live_calib.getCalStatus() == cereal::LiveCalibrationData::Status::CALIBRATED) {
      auto device_from_calib = list2rot(live_calib.getRpyCalib());
      auto wide_from_device = list2rot(live_calib.getWideFromDeviceEuler());
      s->scene.view_from_calib = VIEW_FROM_DEVICE * device_from_calib;
      s->scene.view_from_wide_calib = VIEW_FROM_DEVICE * wide_from_device * device_from_calib;
    } else {
      s->scene.view_from_calib = s->scene.view_from_wide_calib = VIEW_FROM_DEVICE;
    }
  }
  scene.ignition = sm["deviceState"].getDeviceState().getStarted();
  if (sm.updated("wideRoadCameraState")) {
    auto cam_state = sm["wideRoadCameraState"].getWideRoadCameraState();
    float scale = (cam_state.getSensor() == cereal::FrameData::ImageSensor::AR0231) ? 6.0f : 1.0f;
    scene.light_sensor = std::max(100.0f - scale * cam_state.getExposureValPercent(), 0.0f);
  } else if (!sm.allAliveAndValid({"wideRoadCameraState"})) {
    scene.light_sensor = -1;
  }
  scene.started = scene.ignition;
  auto eop_controls = sm["eopControlsState"].getEopControlsState();
  scene.alcc_active = eop_controls.getAlccActive();
  scene.alcc_paused = eop_controls.getAlccPaused();
  scene.dlp_laneless_active = eop_controls.getDlpLanelessActive();
  scene.dlp_mode = eop_controls.getDlpMode();

  if (sm.updated("enhancedTrajectory")) {
    auto et = sm["enhancedTrajectory"].getEnhancedTrajectory();
    scene.convoy_active = et.getConvoyActive();
    scene.convoy_lane_hint = et.getConvoyLaneChangeHint();
    scene.convoy_requires_signal = et.getConvoyRequiresSignal();
    scene.convoy_requires_torque = et.getConvoyRequiresTorque();
    scene.convoy_torque_confirmed = et.getConvoyTorqueConfirmed();
    scene.convoy_blocked = et.getConvoyBlocked();
    scene.noo_active = et.getNooActive();
    scene.noo_lane_hint = et.getNooLaneChangeHint().cStr();
    scene.noo_requires_signal = et.getNooRequiresSignal();
    scene.noo_requires_torque = et.getNooRequiresTorque();
    scene.noo_torque_confirmed = et.getNooTorqueConfirmed();
    scene.noo_blocked = et.getNooBlocked();
  } else if (!sm.allAliveAndValid({"enhancedTrajectory"})) {
    scene.convoy_active = false;
    scene.convoy_lane_hint = cereal::EnhancedTrajectory::ConvoyLaneChangeHint::none;
    scene.convoy_requires_signal = false;
    scene.convoy_requires_torque = false;
    scene.convoy_torque_confirmed = false;
    scene.convoy_blocked = false;
    scene.noo_active = false;
    scene.noo_lane_hint.clear();
    scene.noo_requires_signal = false;
    scene.noo_requires_torque = false;
    scene.noo_torque_confirmed = false;
    scene.noo_blocked = false;
    scene.nav_intent_available = false;
    scene.nav_intent_description.clear();
    scene.nav_intent_severity.clear();
    scene.nav_intent_distance = NAN;
    scene.nav_intent_requires_lane_change = false;
  }
  static Params params;
  scene.rear_left_available = params.getBool("EOPLeftCameraAvailable");
  scene.rear_right_available = params.getBool("EOPRightCameraAvailable");
  if (sm.updated("enhancedTrajectory")) {
    auto et = sm["enhancedTrajectory"].getEnhancedTrajectory();
    scene.nav_intent_available = et.getNavIntentAvailable();
    scene.nav_intent_description = et.getNavIntentDescription().cStr();
    scene.nav_intent_severity = et.getNavIntentSeverity().cStr();
    scene.nav_intent_distance = et.getNavIntentDistance();
    scene.nav_intent_requires_lane_change = et.getNavIntentRequiresLaneChange();
  }

  if (scene.eopPlateFeatureEnabled && sm.updated("eopPlateOverlay")) {
    const auto overlay = sm["eopPlateOverlay"].getEopPlateOverlay();
    scene.eopPlateDetections.clear();
    const auto dets = overlay.getDetections();
    scene.eopPlateDetections.reserve(dets.size());
    for (int i = 0; i < dets.size(); ++i) {
      const auto det = dets[i];
      EopPlateDetectionUI entry;
      entry.x1 = det.getBboxX1();
      entry.y1 = det.getBboxY1();
      entry.x2 = det.getBboxX2();
      entry.y2 = det.getBboxY2();
      entry.confidence = det.getConfidence();
      entry.frame_width = overlay.getFrameWidth();
      entry.frame_height = overlay.getFrameHeight();
      entry.camera_id = det.getCameraId().cStr();
      scene.eopPlateDetections.push_back(entry);
    }
    scene.eopPlateOverlayActive = !scene.eopPlateDetections.empty();
  } else if (!scene.eopPlateFeatureEnabled) {
    scene.eopPlateOverlayActive = false;
    scene.eopPlateDetections.clear();
  }
  if (sm.updated("recordersHealth")) {
    auto health = sm["recordersHealth"].getRecordersHealth();
    scene.recorder_storage_ok = health.getStorageOk();
    const double msg_ms = static_cast<double>(health.getTimestampMonoMs());
    auto apply_status = [&](UIScene::RecorderUISummary &dst, const cereal::Custom::RecorderStatus::Reader &st) {
      dst.running = st.getRunning();
      dst.recording = st.getRecording();
      dst.lag_sec = st.getPacketLagSec();
      dst.last_msg_ms = msg_ms;
      dst.stream = st.getStream();
      dst.error = st.getError();
    };
    for (const auto &status : health.getStatuses()) {
      const auto name = status.getName();
      if (name == "loopd") {
        apply_status(scene.recorder_loopd, status);
      } else if (name == "crashd") {
        apply_status(scene.recorder_crashd, status);
      } else if (name == "snapd") {
        apply_status(scene.recorder_snapd, status);
      }
    }
  }
  auto compute_recorder_severity = [](const UIScene::RecorderUISummary &src, bool expect_recording) -> int {
    if (src.last_msg_ms <= 0.0) {
      return 2;
    }
    const double now_ms = nanos_since_boot() / 1e6;
    const double age_ms = now_ms - src.last_msg_ms;
    int severity = 0;
    if (!src.running) severity = 2;
    if (!src.error.empty()) severity = std::max(severity, 2);
    if (age_ms > 8000.0) {
      severity = std::max(severity, 2);
    } else if (age_ms > 4000.0) {
      severity = std::max(severity, 1);
    }
    if (expect_recording && !src.recording) {
      severity = std::max(severity, 1);
    }
    if (src.lag_sec > 3.0) {
      severity = std::max(severity, 1);
    }
    return severity;
  };
  scene.recorder_loopd_severity = compute_recorder_severity(scene.recorder_loopd, true);
  scene.recorder_crashd_severity = compute_recorder_severity(scene.recorder_crashd, false);
  scene.recorder_snapd_severity = compute_recorder_severity(scene.recorder_snapd, false);
}

void ui_update_params(UIState *s) {
  auto params = Params();
  s->scene.is_metric = params.getBool("IsMetric");
  s->scene.lite = getenv("LITE");
  s->scene.display_mode = std::atoi(params.get("EOPUIDisplayMode").c_str());
  s->scene.EOPUIHideHudSpeedKph = std::atoi(params.get("EOPUIHideHudSpeedKph").c_str());
  s->scene.EOPUIRainbow = params.getBool("EOPUIRainbow");
  s->scene.EOPUIRadarTracks = params.getBool("EOPUIRadarTracks");
  s->scene.eopPlateFeatureEnabled = params.getBool("EOPPlateEnabled");
  auto read_float_param = [&params](const char *key, float default_value) -> float {
    const std::string value = params.get(key);
    if (value.empty()) {
      return default_value;
    }
    try {
      return std::stof(value);
    } catch (...) {
      return default_value;
    }
  };
  s->scene.eopPlateRoofRatio = std::clamp(read_float_param("EOPPlateRoofRatio", 8.0f), 2.0f, 15.0f);
  s->scene.eopPlateWindshieldBias = std::clamp(read_float_param("EOPPlateWindshieldBias", 0.02f), 0.0f, 0.2f);
  s->scene.eopPlateFontScale = std::clamp(read_float_param("EOPPlateFontScale", 1.0f), 0.5f, 2.0f);
}

void UIState::updateStatus() {
  if (scene.started && sm->updated("selfdriveState")) {
    auto ss = (*sm)["selfdriveState"].getSelfdriveState();
    auto state = ss.getState();
    if (state == cereal::SelfdriveState::OpenpilotState::PRE_ENABLED || state == cereal::SelfdriveState::OpenpilotState::OVERRIDING) {
      status = STATUS_OVERRIDE;
    } else {
      status = ss.getEnabled() ? STATUS_ENGAGED : STATUS_DISENGAGED;
    }
  }

  if (engaged() != engaged_prev) {
    engaged_prev = engaged();
    emit engagedChanged(engaged());
  }

  // Handle onroad/offroad transition
  if (scene.started != started_prev || sm->frame == 1) {
    if (scene.started) {
      status = STATUS_DISENGAGED;
      scene.started_frame = sm->frame;
    }
    started_prev = scene.started;
    emit offroadTransition(!scene.started);
  }
}

UIState::UIState(QObject *parent) : QObject(parent) {
  sm = std::make_unique<SubMaster>(std::vector<const char*>{
    "modelV2", "controlsState", "liveCalibration", "radarState", "deviceState",
    "carParams", "carState",
    "wideRoadCameraState", "managerState", "selfdriveState", "longitudinalPlan",
    "enhancedTrajectory",
    "eopControlsState",
    "liveTracks", "navInstruction", "navRoute", "eopPlateOverlay", "loopdState",
    "recordersHealth",
  });
  language = QString::fromStdString(Params().get("LanguageSetting"));

  // update timer
  timer = new QTimer(this);
  QObject::connect(timer, &QTimer::timeout, this, &UIState::update);
  timer->start(1000 / UI_FREQ);
}

void UIState::update() {
  update_sockets(this);
  update_state(this);
  updateStatus();

  if (sm->frame % UI_FREQ == 0) {
    watchdog_kick(nanos_since_boot());
  }
  emit uiUpdate(*this);
}

Device::Device(QObject *parent) : brightness_filter(BACKLIGHT_OFFROAD, BACKLIGHT_TS, BACKLIGHT_DT), QObject(parent) {
  try {
    Params params;
    const std::string stored = params.get("EOPScreenBrightness");
    if (!stored.empty()) {
      const int pct = std::clamp(std::stoi(stored), 0, 100);
      offroad_brightness = pct;
      brightness_filter.reset(offroad_brightness);
    } else {
      params.put("EOPScreenBrightness", std::to_string(offroad_brightness));
    }
  } catch (const std::exception &e) {
    LOGW("Failed to load stored screen brightness: %s", e.what());
  }

  setAwake(true);
  resetInteractiveTimeout();

  QObject::connect(uiState(), &UIState::uiUpdate, this, &Device::update);
}

void Device::update(const UIState &s) {
  updateBrightness(s);
  updateWakefulness(s);
}

void Device::setAwake(bool on) {
  if (on != awake) {
    awake = on;
    Hardware::set_display_power(awake);
    LOGD("setting display power %d", awake);
    emit displayPowerChanged(awake);
  }
}

void Device::resetInteractiveTimeout(int timeout) {
  if (timeout == -1) {
    timeout = (ignition_on ? 10 : 30);
  }
  interactive_timeout = timeout * UI_FREQ;
}

void Device::updateBrightness(const UIState &s) {
  float clipped_brightness = offroad_brightness;
  if (s.scene.started && s.scene.light_sensor >= 0) {
    clipped_brightness = s.scene.light_sensor;

    // CIE 1931 - https://www.photonstophotos.net/GeneralTopics/Exposure/Psychometric_Lightness_and_Gamma.htm
    if (clipped_brightness <= 8) {
      clipped_brightness = (clipped_brightness / 903.3);
    } else {
      clipped_brightness = std::pow((clipped_brightness + 16.0) / 116.0, 3.0);
    }

    // Scale back to 10% to 100%
    clipped_brightness = std::clamp(100.0f * clipped_brightness, 10.0f, 100.0f);
  }

  int brightness = brightness_filter.update(clipped_brightness);
  if (!awake) {
    brightness = 0;
  }

  if (brightness != last_brightness) {
    if (!brightness_future.isRunning()) {
      brightness_future = QtConcurrent::run(Hardware::set_brightness, brightness);
      last_brightness = brightness;
    }
  }
}

// Display Mode
// 0 Std. - Stock behavior.
// 1 MAIN+ - ACC MAIN on = Display ON
// 2 OP+ - OP enabled = Display ON
// 3 MAIN- - ACC MAIN on = Display OFF
// 4 OP- - OP enabled = Display OFF
bool Device::applyDisplayMode(const UIState &s, int timeout) {
  // standard
  if (s.scene.display_mode == 0 || !s.scene.ignition) {
    return (s.scene.ignition || timeout > 0);
  }

  bool cruise_available = false;
  bool cruise_enabled = false;

  auto &sm = *(s.sm);
  if (sm.updated("carState")) {
    auto cs = sm["carState"].getCarState().getCruiseState();
    cruise_available = cs.getAvailable();
    cruise_enabled = cs.getEnabled();
  }

  if (sm["selfdriveState"].getSelfdriveState().getAlertSize() != cereal::SelfdriveState::AlertSize::NONE) {
    resetInteractiveTimeout(5);
    return true;
  }

  // 1 MAIN+ - ACC MAIN on = Display ON
  if (s.scene.display_mode == 1 && cruise_available) {
    return s.scene.ignition;
  }

  // 2 OP+ - OP enabled = Display ON
  if (s.scene.display_mode == 2 && cruise_enabled) {
    return s.scene.ignition;
  }

  // 3 MAIN- - ACC MAIN on = Display OFF
  if (s.scene.display_mode == 3 && cruise_available) {
    return false;
  }

  // 4 OP- - OP enabled = Display OFF
  if (s.scene.display_mode == 4 && cruise_enabled) {
    return false;
  }

  if (s.scene.display_mode >= 3) {
    // 3,4
    return s.scene.ignition;
  } else {
    // 1,2
    return false;
  }
}

void Device::updateWakefulness(const UIState &s) {
  bool ignition_just_turned_off = !s.scene.ignition && ignition_on;
  ignition_on = s.scene.ignition;

  if (ignition_just_turned_off) {
    resetInteractiveTimeout();
  } else if (interactive_timeout > 0 && --interactive_timeout == 0) {
    emit interactiveTimeout();
  }

  setAwake(applyDisplayMode(s, interactive_timeout));
}

UIState *uiState() {
  static UIState ui_state;
  return &ui_state;
}

Device *device() {
  static Device _device;
  return &_device;
}
