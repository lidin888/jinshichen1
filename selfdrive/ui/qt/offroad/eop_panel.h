#pragma once

#include "selfdrive/ui/qt/offroad/settings.h"

class LabelControl;

class EopPanel : public ListWidget {
  Q_OBJECT
public:
  explicit EopPanel(SettingsWindow *parent);

public slots:
  void expandToggleDescription(const QString &param);

private:
  Params params;
  ParamWatcher *fs_watch;
  std::map<std::string, ParamControl*> toggles;
  QString brand;
  bool is_metric;
  bool is_onroad = false;
  bool vehicle_has_long_ctrl;
  bool vehicle_has_radar_unavailable;

  void add_lateral_toggles();
  void add_longitudinal_toggles();
  void add_enhanced_perception_toggles();
  void add_recording_controls();
  void add_ui_toggles();
  void add_device_toggles();
  void updateStates();
  void showEvent(QShowEvent *event) override;

  ParamDoubleSpinBoxControl* vtsc_lat_accel_toggle;
  ParamDoubleSpinBoxControl* mtsc_lat_accel_toggle;
  ParamDoubleSpinBoxControl* lane_change_delay_slider;
  ParamDoubleSpinBoxControl* minimum_lane_width_slider;
  ParamControl *recorders_toggle = nullptr;
};
