#include "selfdrive/ui/qt/offroad/ep_panel.h"

#include <cstdlib>

#include "system/hardware/hw.h"
#include "selfdrive/ui/qt/widgets/controls.h"
#include "selfdrive/ui/qt/widgets/input.h"

void EpPanel::add_lateral_toggles() {
  std::vector<std::tuple<QString, QString, QString>> toggle_defs{
    {
      "",
      QString::fromUtf8("🐍 ") + tr("Lateral Ctrl"),
      "",
    },
    {
      "EPLatALCC",
      tr("Adaptive Lane Centering Control (ALCC)"),
      tr("Keeps lateral control active when cruise main is available."
         "\nALCC can optionally run without cruise and stay active at a stop."),
    },
    {
      "EPLatRoadEdgeDetection",
      tr("Road Edge Detection (RED)"),
      tr("Block lane change assist when the system detects the road edge.\nNOTE: This will show 'Car Detected in Blindspot' warning.")
    },
    {
      "EPALCCAllowAlways",
      tr("ALCC in Laneless / No Cruise"),
      tr("Allow ALCC to remain active even when cruise main is unavailable."
         "\nUseful for platforms without a dedicated LKAS button."),
    },
    {
      "EPALCCHoldAtStandstill",
      tr("ALCC Hold at Standstill"),
      tr("Keep lateral torque active while stopped if ALCC is engaged."),
    },
    {
      "EPDLPCurvesEnabled",
      tr("Dynamic Lane Profile Curve Assist"),
      tr("When using AUTO lane profile, pre-emptively switch to laneless for upcoming tight curves."),
    },
    {
      "EPLCAControllerEnabled",
      tr("Lane Change Assistant (LCA)"),
      tr("Enhanced lane change coordination with multi-camera blind spot detection.\nProvides improved safety during lane changes.\nDisabled by default for upstream compatibility."),
    },
    {
      "EPSOCControllerEnabled",
      tr("Smart Offset Control (SOC)"),
      tr("Intelligent lateral positioning based on surrounding vehicles.\nUses multi-camera fusion for optimal lane positioning.\nDisabled by default for upstream compatibility."),
    },
    {
      "EPRedControllerEnabled",
      tr("Road Edge Detection (RED)"),
      tr("Advanced road edge detection for enhanced lane keeping safety.\nUses stereo vision for precise edge localization.\nDisabled by default for upstream compatibility."),
    },
    {
      "EPAutoLaneChange",
      tr("Auto Lane Change"),
      tr("Enable automatic lane changes when turn signal is activated."),
    },
    {
      "EPOneLaneChange",
      tr("One Lane Change Only"),
      tr("Limit to one lane change per turn signal activation for safety."),
    },
  };
  auto lca_speed_toggle = new ParamSpinBoxControl("EPLatLCASpeed", tr("Lane Change Assist (LCA) Speed:"),
    tr("Off = Disable Lane Change Assist"),
    "", 0, 160, 5, tr(" km/h"), tr("Off"));
  auto alcc_brake_mode = new ButtonParamControl("EPALCCBrakeMode", QString::fromUtf8("　") + tr("ALCC Brake Behaviour"),
    tr("Choose how ALCC responds when the brake pedal is pressed."
       "\nMaintain - keep steering active."
       "\nPause - hold steering until the brake is released."
       "\nDisengage - fully release ALCC when braking."),
    "", {tr("Maintain"), tr("Pause"), tr("Disengage")});
  auto dlp_mode_control = new ButtonParamControl("EPDLPMode", QString::fromUtf8("　") + tr("Dynamic Lane Profile"),
    tr("Select which lane planner to run:"
       "\nLaneful - always use lane lines."
       "\nAuto - switch automatically using DLP heuristics."
       "\nLaneless - always use end-to-end laneless planner."),
    "", {tr("Laneful"), tr("Auto"), tr("Laneless")});
  
  // Auto Lane Change controls
  auto auto_lane_change_toggle = new ParamControl("EPAutoLaneChange", tr("Auto Lane Change"),
    tr("Enable automatic lane changes when turn signal is activated."), "", this);
  lane_change_delay_slider = new ParamDoubleSpinBoxControl("EPLaneChangeDelay", tr("Lane Change Delay:"),
    tr("Delay before executing lane change after turn signal activation."),
    "", 0.5, 5.0, 0.1, tr(" s"), tr(""));
  minimum_lane_width_slider = new ParamDoubleSpinBoxControl("EPMinimumLaneWidth", tr("Minimum Lane Width:"),
    tr("Minimum lane width required for lane change assist."),
    "", 2.0, 4.0, 0.1, tr(" m"), tr(""));
  auto one_lane_change_toggle = new ParamControl("EPOneLaneChange", tr("One Lane Change Only"),
    tr("Limit to one lane change per turn signal activation for safety."), "", this);

  QWidget *label = nullptr;
  bool has_toggle = false;

  for (auto &[param, title, desc] : toggle_defs) {
    if (param.isEmpty()) {
      label = new LabelControl(title, "");
      addItem(label);
      addItem(lca_speed_toggle);
      addItem(alcc_brake_mode);
      addItem(dlp_mode_control);
      addItem(auto_lane_change_toggle);
      addItem(lane_change_delay_slider);
      addItem(minimum_lane_width_slider);
      addItem(one_lane_change_toggle);
      has_toggle = true;
      continue;
    }

    has_toggle = true;
    auto toggle = new ParamControl(param, title, desc, "", this);
    bool locked = params.getBool((param + "Lock").toStdString());
    toggle->setEnabled(!locked);
    addItem(toggle);
    toggles[param.toStdString()] = toggle;
  }

  // If no toggles were added, hide the label
  if (!has_toggle && label) {
    label->hide();
  }

  // Persistent camera device selection
  const std::string left_default = getenv("FRONT_LEFT_CAMERA") ? getenv("FRONT_LEFT_CAMERA") : (getenv("REAR_LEFT_CAMERA") ? getenv("REAR_LEFT_CAMERA") : "/dev/video2");
  const std::string right_default = getenv("FRONT_RIGHT_CAMERA") ? getenv("FRONT_RIGHT_CAMERA") : (getenv("REAR_RIGHT_CAMERA") ? getenv("REAR_RIGHT_CAMERA") : "/dev/video3");

  auto left_cam_path = new ButtonControl(tr("Forward Left Camera Path"), tr("EDIT"),
    tr("Set a persistent device path or glob for the forward-left helper camera.\nExamples: /dev/v4l/by-id/*left*, /dev/v4l/by-path/*video-index0*"));
  auto right_cam_path = new ButtonControl(tr("Forward Right Camera Path"), tr("EDIT"),
    tr("Set a persistent device path or glob for the forward-right helper camera.\nExamples: /dev/v4l/by-id/*right*, /dev/v4l/by-path/*video-index0*"));

  auto refresh_paths = [this, left_cam_path, right_cam_path, left_default, right_default]() {
    std::string left_val = params.get("EPLeftCameraDevicePath");
    std::string right_val = params.get("EPRightCameraDevicePath");
    left_cam_path->setValue(QString::fromStdString(left_val.empty() ? left_default : left_val));
    right_cam_path->setValue(QString::fromStdString(right_val.empty() ? right_default : right_val));
  };
  refresh_paths();

  QObject::connect(left_cam_path, &ButtonControl::clicked, [this, left_default, refresh_paths]() {
    QString current = QString::fromStdString(params.get("EPLeftCameraDevicePath"));
    if (current.isEmpty()) current = QString::fromStdString(left_default);
    QString path = InputDialog::getText(tr("Left Camera Path"), this,
      tr("Enter a device path or glob.\nCurrent: %1").arg(current), false, -1, current);
    if (!path.isEmpty()) {
      params.put("EPLeftCameraDevicePath", path.toStdString());
      refresh_paths();
    }
  });

  QObject::connect(right_cam_path, &ButtonControl::clicked, [this, right_default, refresh_paths]() {
    QString current = QString::fromStdString(params.get("EPRightCameraDevicePath"));
    if (current.isEmpty()) current = QString::fromStdString(right_default);
    QString path = InputDialog::getText(tr("Right Camera Path"), this,
      tr("Enter a device path or glob.\nCurrent: %1").arg(current), false, -1, current);
    if (!path.isEmpty()) {
      params.put("EPRightCameraDevicePath", path.toStdString());
      refresh_paths();
    }
  });

  addItem(left_cam_path);
  addItem(right_cam_path);

  auto swap_cameras = new ButtonControl(tr("Swap Forward Left/Right Cameras"), tr("SWAP"),
    tr("If the forward helper cameras are plugged in opposite ports, swap their assignments here.\n"
       "Driver camera stays on webcamd and is not affected."));
  QObject::connect(swap_cameras, &ButtonControl::clicked, [this, refresh_paths]() {
    QString left_val = QString::fromStdString(params.get("EPLeftCameraDevicePath"));
    QString right_val = QString::fromStdString(params.get("EPRightCameraDevicePath"));
    if (ConfirmationDialog::confirm(tr("Swap forward left/right camera assignments?"), tr("CONFIRM"), this)) {
      params.put("EPLeftCameraDevicePath", right_val.toStdString());
      params.put("EPRightCameraDevicePath", left_val.toStdString());
      refresh_paths();
    }
  });
  addItem(swap_cameras);

  // Side radar placeholders (77 GHz door-mounted)
  auto side_radar_toggle = new ParamControl("EPSideRadarEnabled", tr("Side Radar (77 GHz)"),
    tr("Use left/right side-mounted radar over CAN for adjacent vehicles.\nRadar-first; cameras optional helpers."));

  auto left_radar_bus = new ParamSpinBoxControl("EPSideRadarLeftBus", tr("Side Radar Left CAN Bus"),
    tr("Select CAN bus index for the driver-side radar module."), "", 0, 3, 1);
  auto right_radar_bus = new ParamSpinBoxControl("EPSideRadarRightBus", tr("Side Radar Right CAN Bus"),
    tr("Select CAN bus index for the passenger-side radar module."), "", 0, 3, 1);

  addItem(side_radar_toggle);
  addItem(left_radar_bus);
  addItem(right_radar_bus);
}

void EpPanel::add_enhanced_perception_toggles() {
  std::vector<std::tuple<QString, QString, QString>> toggle_defs{
    {
      "",
      QString::fromUtf8("🔍 ") + tr("Enhanced Perception"),
      "",
    },
    {
      "EPStereoEnabled",
      tr("Stereo Depth Perception"),
      tr("Enable stereo vision for 3D object detection and depth estimation.\nEssential for accurate distance and height measurements.\nDisabled by default for upstream compatibility."),
    },
    {
      "EPLeftCameraEnabled",
      tr("Forward Left Camera Helper"),
      tr("Optional forward-left helper camera for lane change suggestions.\nBlind-spot logic uses radar; camera assists only when available."),
    },
    {
      "EPRightCameraEnabled",
      tr("Forward Right Camera Helper"),
      tr("Optional forward-right helper camera for lane change suggestions.\nBlind-spot logic uses radar; camera assists only when available."),
    },
    {
      "EPTrackEnabled",
      tr("Object Tracking (trackd)"),
      tr("Enable unlimited object tracking with persistent IDs.\nProvides 360° object awareness and trajectory prediction.\nDisabled by default for upstream compatibility."),
    },
    {
      "EPPredictEnabled",
      tr("Trajectory Prediction (predictd)"),
      tr("Enable future trajectory prediction for tracked objects.\nProvides 5-second lookahead for proactive driving.\nDisabled by default for upstream compatibility."),
    },
    {
      "EPGridEnabled",
      tr("Spatial Mapping (gridd)"),
      tr("Enable occupancy grid mapping for spatial awareness.\nCreates cost map for path planning and obstacle avoidance.\nDisabled by default for upstream compatibility."),
    },
    {
      "EPGroundEnabled",
      tr("Ground Plane Detection (groundd)"),
      tr("Enable complete ground geometry detection:\n"
         "• Road edges from PP-LiteSeg segmentation (polynomial curves)\n"
         "• Lane lines from Hough transform (polynomial curves)\n"
         "• Stop lines from Hough transform (for TLSC)\n"
         "• Terrain classification and surface quality\n"
         "Cross-checks with modelV2 for higher confidence steering.\n"
         "Disabled by default for upstream compatibility."),
    },
    {
      "EPPlateEnabled",
      tr("License Plate Overlay"),
      tr("Enable RK3588 license plate detection and onroad overlay rendering.\nShows plate confidence labels above vehicles when supported."),
    },
  };

  QWidget *label = nullptr;
  bool has_toggle = false;

  for (auto &[param, title, desc] : toggle_defs) {
    if (param.isEmpty()) {
      label = new LabelControl(title, "");
      addItem(label);
      continue;
    }

    has_toggle = true;
    auto toggle = new ParamControl(param, title, desc, "", this);
    bool locked = params.getBool((param + "Lock").toStdString());
    toggle->setEnabled(!locked);
    addItem(toggle);
    toggles[param.toStdString()] = toggle;
  }

  // If no toggles were added, hide the label
  if (!has_toggle && label) {
    label->hide();
  }
}

void EpPanel::add_longitudinal_toggles() {
  std::vector<std::tuple<QString, QString, QString>> toggle_defs{
    {
      "",
      QString::fromUtf8("🐍 ") + tr("Longitudinal Ctrl"),
      "",
    },
    {
      "EPLonExtRadar",
      tr("Use External Radar"),
      tr("See https://github.com/eFiniLan/openpilot-ext-radar-addon for more information."),
    },
    {
      "EPDecEnabled",
      tr("Dynamic Experimental Controller (DEC)"),
      tr("Enable the DEC longitudinal mode switcher (ACC ↔ blended)."),
    },
    {
      "EPTSCEnabled",
      tr("Turn Speed Control (TSC)"),
      tr("Slow down for upcoming curves using vision and map data fusion.\nCombines camera-based detection with offline OSM road geometry.\nSelf-calibrates lateral acceleration for your driving style."),
    },
    {
      "EPTLSCEnabled",
      tr("Traffic Light Speed Control (TLSC)"),
      tr("Automatically reduce speed when approaching yellow or red traffic lights.\nOnly engages when NO lead vehicle is present to avoid rear-ending.\nUses comfortable deceleration for passenger safety."),
    },
    {
      "EPConvoyEnabled",
      tr("Convoy Mode"),
      tr("Advanced lateral lead-follow: locks onto a tracked vehicle, generates lane-change hints (signal/torque/BSM), and nudges the path toward the lead. Toggle with the convoy button or altButton2."),
    },
    {
      "EPTJAEnabled",
      tr("Traffic Jam Assist Ramp"),
      tr("Limit acceleration after every stop to keep gaps tight.\nCapped at 0.25→1.2 m/s² over the first 2 seconds before returning to normal cruise."),
    },
  };

  QWidget *label = nullptr;
  bool has_toggle = false;

  for (auto &[param, title, desc] : toggle_defs) {
    if (param.isEmpty()) {
      label = new LabelControl(title, "");
      addItem(label);
      continue;
    }
    if (param == "EPLonExtRadar" && !vehicle_has_radar_unavailable) {
      continue;
    }
    if (param == "EPDecEnabled" && !vehicle_has_long_ctrl) {
      continue;
    }

    has_toggle = true;
    auto toggle = new ParamControl(param, title, desc, "", this);
    bool locked = params.getBool((param + "Lock").toStdString());
    toggle->setEnabled(!locked);
    addItem(toggle);
    toggles[param.toStdString()] = toggle;
  }

  // Add TSC lateral acceleration slider
  tsc_lat_accel_toggle = new ParamDoubleSpinBoxControl(
      "EPTSCTargetLatAccel",
      QString::fromUtf8("　") + tr("TSC Target Lateral Acceleration:"),
      tr("Maximum comfortable lateral acceleration for curve speed control.\nSelf-calibrates from your driving style. Lower = more cautious. Higher = sportier."),
      "", 1.0, 2.5, 0.1, tr(" m/s²"), tr("")
  );
  addItem(tsc_lat_accel_toggle);

  auto tja_hold_control = new ParamSpinBoxControl(
      "EPTJAMaxHoldMinutes",
      QString::fromUtf8("　") + tr("Traffic Jam Assist Hold Timer:"),
      tr("Maximum time TJA will auto-manage standstill resume before requiring driver input.\n"
         "Range: 2–20 minutes, adjustable in 2-minute increments."),
      "", 2, 20, 2, tr(" min"), tr("")
  );
  addItem(tja_hold_control);

  // If no toggles were added, hide the label
  if (!has_toggle && label) {
    label->hide();
  }
}

void EpPanel::add_ui_toggles() {
  std::vector<std::tuple<QString, QString, QString>> toggle_defs{
    {
      "",
      QString::fromUtf8("🐍 ") + tr("UI"),
      "",
    },
    {
      "EPUIRadarTracks",
      tr("Display Radar Tracks"),
      "",
    },
    {
      "EPUIRainbow",
      tr("Rainbow Driving Path"),
      tr("Why not?"),
    },
    {
      "EPUIDisplayMode",
      tr("UI Display Mode"),
      tr("Advanced UI display mode with enhanced visualizations."),
    },
  };
  auto hide_hud = new ParamSpinBoxControl("EPUIHideHudSpeedKph", tr("Hide HUD When Moves above:"), 
    tr("To prevent screen burn-in, hide Speed, MAX Speed, and Steering/DM Icons when the car moves.\nOff = Stock Behavior"), 
    "", 0, 120, 5, tr(" km/h"), tr("Off"));

  QWidget *label = nullptr;
  bool has_toggle = false;

  for (auto &[param, title, desc] : toggle_defs) {
    if (param.isEmpty()) {
      label = new LabelControl(title, "");
      addItem(label);
      addItem(hide_hud);
      has_toggle = true;
      continue;
    }
    if (param == "EPUIRadarTracks" && !vehicle_has_long_ctrl) {
      continue;
    }

    has_toggle = true;
    auto toggle = new ParamControl(param, title, desc, "", this);
    bool locked = params.getBool((param + "Lock").toStdString());
    toggle->setEnabled(!locked);
    addItem(toggle);
    toggles[param.toStdString()] = toggle;
  }

  // If no toggles were added, hide the label
  if (!has_toggle && label) {
    label->hide();
  }
}

void EpPanel::add_recording_controls() {
  auto ensure_param = [&](const std::string &key, const std::string &val) {
    if (params.get(key).empty()) {
      params.put(key, val);
    }
  };
  auto ensure_bool = [&](const std::string &key, bool val) {
    if (params.get(key).empty()) {
      params.putBool(key, val);
    }
  };

  ensure_bool("RecordersEnabled", true);

  addItem(new LabelControl(tr("📹 Recording"), tr("Enable or disable on-road recording")));

  recorders_toggle = new ParamControl("RecordersEnabled",
      tr("Enable On-Road Recording"),
      tr("When enabled and storage is present, loopd/crashd/snapd run automatically while on-road."),
      "", this);
  addItem(recorders_toggle);
}

void EpPanel::add_device_toggles() {
  std::vector<std::tuple<QString, QString, QString>> toggle_defs{
    {
      "",
      QString::fromUtf8("🐍 ") + tr("Device"),
      "",
    },
    {
      "EPDeviceIsRhd",
      tr("Enable Right-Hand Drive Mode"),
      tr("Allow openpilot to obey right-hand traffic conventions on right driver seat."),
    },
    {
      "EPDeviceBeep",
      tr("Enable Beep (Warning)"),
      "",
    }
  };
  std::vector<QString> audible_alert_mode_texts{tr("Std."), tr("Warning"), tr("Off")};
  ButtonParamControl* audible_alert_mode_setting = new ButtonParamControl("EPDeviceAudibleAlertMode", tr("Audible Alert Mode"),
                                          tr("Warning - Only emits sound when there is a warning.\nOff - Does not emit any sound at all."),
                                          "",
                                          audible_alert_mode_texts);

  auto auto_shutdown_toggle = new ParamSpinBoxControl("EPDeviceAutoShutdownIn", tr("Auto Shutdown In:"), tr("0 mins = Immediately"), "", -5, 300, 5, tr(" mins"), tr("Off"));


  QWidget *label = nullptr;
  bool has_toggle = false;

  const bool lite = getenv("LITE");
  for (auto &[param, title, desc] : toggle_defs) {
    if (param.isEmpty()) {
      label = new LabelControl(title, "");
      addItem(label);
      addItem(auto_shutdown_toggle);
      has_toggle = true;
      continue;
    }
    if ((param == "EPDeviceIsRhd" || param == "EPDeviceMonitoringDisabled" || param == "EPDeviceBeep") && !lite) {
      continue;
    }

    has_toggle = true;
    auto toggle = new ParamControl(param, title, desc, "", this);
    bool locked = params.getBool((param + "Lock").toStdString());
    toggle->setEnabled(!locked);
    addItem(toggle);
    toggles[param.toStdString()] = toggle;
  }
  if (!getenv("DISABLE_DRIVER")) { // lite check
    addItem(audible_alert_mode_setting);
    has_toggle = true;
  }

  // If no toggles were added, hide the label
  if (!has_toggle && label) {
    label->hide();
  }
}

EpPanel::EpPanel(SettingsWindow *parent) : ListWidget(parent) {
  is_metric = params.getBool("IsMetric");
  auto cp_bytes = params.get("CarParamsPersistent");
  if (!cp_bytes.empty()) {
    AlignedBuffer aligned_buf;
    capnp::FlatArrayMessageReader cmsg(aligned_buf.align(cp_bytes.data(), cp_bytes.size()));
    cereal::CarParams::Reader CP = cmsg.getRoot<cereal::CarParams>();
    brand = QString::fromStdString(CP.getBrand());
    vehicle_has_long_ctrl = hasLongitudinalControl(CP);
    vehicle_has_radar_unavailable = CP.getRadarUnavailable();
  }

  add_lateral_toggles();
  add_longitudinal_toggles();
  add_enhanced_perception_toggles();
  add_ui_toggles();
  add_device_toggles();
  add_recording_controls();


  fs_watch = new ParamWatcher(this);
  QObject::connect(fs_watch, &ParamWatcher::paramChanged, [=](const QString &param_name, const QString &param_value) {
    updateStates();
  });

  connect(uiState(), &UIState::offroadTransition, [=](bool offroad) {
    is_onroad = !offroad;
    updateStates();
  });

  updateStates();
}

void EpPanel::showEvent(QShowEvent *event) {
  updateStates();
}

void EpPanel::updateStates() {
  // do fs_watch here
  fs_watch->addParam("EPLatLCASpeed");
  fs_watch->addParam("EPLonExtRadar");
  fs_watch->addParam("EPTSCEnabled");

  if (!isVisible()) {
    return;
  }

  // do state change logic here
  if (vehicle_has_long_ctrl) {
  }

  // Show/hide TSC lateral acceleration slider based on toggle state
  tsc_lat_accel_toggle->setVisible(params.getBool("EPTSCEnabled"));

  // Add enhanced perception parameters to watcher
  fs_watch->addParam("EPStereoEnabled");
  fs_watch->addParam("EPLeftCameraEnabled");
  fs_watch->addParam("EPRightCameraEnabled");
  fs_watch->addParam("EPTrackEnabled");
  fs_watch->addParam("EPPredictEnabled");
  fs_watch->addParam("EPGridEnabled");
  fs_watch->addParam("EPGroundEnabled");
  fs_watch->addParam("EPLCAControllerEnabled");
  fs_watch->addParam("EPSOCControllerEnabled");
  fs_watch->addParam("EPRedControllerEnabled");
  fs_watch->addParam("EPPlateEnabled");

  // Add missing UI and lateral controls to watcher
  fs_watch->addParam("EPAutoLaneChange");
  fs_watch->addParam("EPLaneChangeDelay");
  fs_watch->addParam("EPMinimumLaneWidth");
  fs_watch->addParam("EPOneLaneChange");
  fs_watch->addParam("EPUIDisplayMode");
}

void EpPanel::expandToggleDescription(const QString &param) {
  toggles[param.toStdString()]->showDescription();
}
