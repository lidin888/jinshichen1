#pragma once

#include <QColor>

#include "selfdrive/ui/qt/onroad/alerts.h"
#include "selfdrive/ui/qt/onroad/annotated_camera.h"

#ifdef ENABLE_MAPS
#include "selfdrive/ui/qt/maps/map_helpers.h"
#include "selfdrive/ui/qt/maps/map_panel.h"
#endif

class OnroadWindow : public QWidget {
  Q_OBJECT

  const int EOP_INDICATOR_BLINK_RATE_STD = 8;
  const int EOP_INDICATOR_BLINK_RATE_FAST = 4;
  const QColor EOP_INDICATOR_COLOR_BLINKER = QColor(0, 0xff, 0, 255);
  const QColor EOP_INDICATOR_COLOR_BSM = QColor(0xff, 0xff, 0, 255);
  const QColor EOP_INDICATOR_COLOR_AUTOP = QColor(0x00, 0x9f, 0xff, 255);
  const QColor EOP_INDICATOR_COLOR_TORQUE = QColor(0xff, 0x8c, 0x00, 255);

public:
  OnroadWindow(QWidget* parent = 0);

signals:
  void mapPanelRequested();

private:
  void paintEvent(QPaintEvent *event);
  void resizeEvent(QResizeEvent *event) override;
  OnroadAlerts *alerts;
  AnnotatedCameraWidget *nvg;
  QColor bg = bg_colors[STATUS_DISENGAGED];
  QHBoxLayout* split;
  VisionStreamType active_stream = VISION_STREAM_ROAD;

  void updateEopIndicatorSideState(bool blinker_state, bool bsm_state, bool &show, bool &show_prev, int &count, QColor &color);
  void updateEopIndicatorStates(const UIState &s);
  // left
  int eop_indicator_count_left = 0;
  QColor eop_indicator_color_left = EOP_INDICATOR_COLOR_BLINKER;
  bool eop_indicator_show_left = false;
  bool eop_indicator_show_left_prev = false;
  // right
  int eop_indicator_count_right = 0;
  QColor eop_indicator_color_right = EOP_INDICATOR_COLOR_BLINKER;
  bool eop_indicator_show_right = false;
  bool eop_indicator_show_right_prev = false;

#ifdef ENABLE_MAPS
  void createMapWidget();
  MapPanel *map_panel = nullptr;
#endif

private slots:
  void offroadTransition(bool offroad);
  void updateState(const UIState &s);

protected:
};
