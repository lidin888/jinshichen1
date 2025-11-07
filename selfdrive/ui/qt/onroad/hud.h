#pragma once

#include <QPainter>
#include "selfdrive/ui/ui.h"

class HudRenderer : public QObject {
  Q_OBJECT

public:
  HudRenderer();
  void updateState(const UIState &s);
  void draw(QPainter &p, const QRect &surface_rect);

private:
  void drawSetSpeed(QPainter &p, const QRect &surface_rect);
  void drawCurrentSpeed(QPainter &p, const QRect &surface_rect);
  void drawText(QPainter &p, int x, int y, const QString &text, int alpha = 255);
  void drawNavInstruction(QPainter &p, const QRect &surface_rect);
  void drawRecorderStatus(QPainter &p, const QRect &surface_rect);
  QString formatDistance(float meters) const;

  float speed = 0;
  float set_speed = 0;
  bool is_cruise_set = false;
  bool is_cruise_available = true;
  bool is_metric = false;
  bool v_ego_cluster_seen = false;
  int status = STATUS_DISENGAGED;
  bool nav_intent_available = false;
  QString nav_intent_description;
  QString nav_intent_severity;
  float nav_intent_distance = NAN;
  bool nav_intent_requires_lane_change = false;
  int recorder_loopd_severity = -1;
  int recorder_crashd_severity = -1;
  int recorder_snapd_severity = -1;
  bool recorder_storage_ok = true;
};
