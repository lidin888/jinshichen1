#include "selfdrive/ui/qt/onroad/hud.h"

#include <cmath>

#include "selfdrive/ui/qt/util.h"

constexpr int SET_SPEED_NA = 255;

HudRenderer::HudRenderer() {}

void HudRenderer::updateState(const UIState &s) {
  is_metric = s.scene.is_metric;
  status = s.status;

  const SubMaster &sm = *(s.sm);
  if (sm.rcv_frame("carState") < s.scene.started_frame) {
    is_cruise_set = false;
    set_speed = SET_SPEED_NA;
    speed = 0.0;
    return;
  }

  const auto &controls_state = sm["controlsState"].getControlsState();
  const auto &car_state = sm["carState"].getCarState();

  // Handle older routes where vCruiseCluster is not set
  set_speed = car_state.getVCruiseCluster() == 0.0 ? controls_state.getVCruiseDEPRECATED() : car_state.getVCruiseCluster();
  is_cruise_set = set_speed > 0 && set_speed != SET_SPEED_NA;
  is_cruise_available = set_speed != -1;

  if (is_cruise_set && !is_metric) {
    set_speed *= KM_TO_MILE;
  }

  // Handle older routes where vEgoCluster is not set
  v_ego_cluster_seen = v_ego_cluster_seen || car_state.getVEgoCluster() != 0.0;
  float v_ego = v_ego_cluster_seen ? car_state.getVEgoCluster() : car_state.getVEgo();
  speed = std::max<float>(0.0f, v_ego * (is_metric ? MS_TO_KPH : MS_TO_MPH));

  nav_intent_available = s.scene.nav_intent_available && !s.scene.nav_intent_description.empty();
  nav_intent_description = QString::fromStdString(s.scene.nav_intent_description);
  nav_intent_severity = QString::fromStdString(s.scene.nav_intent_severity);
  nav_intent_distance = s.scene.nav_intent_distance;
  nav_intent_requires_lane_change = s.scene.nav_intent_requires_lane_change;
  recorder_loopd_severity = s.scene.recorder_loopd_severity;
  recorder_crashd_severity = s.scene.recorder_crashd_severity;
  recorder_snapd_severity = s.scene.recorder_snapd_severity;
  recorder_storage_ok = s.scene.recorder_storage_ok;
}

void HudRenderer::draw(QPainter &p, const QRect &surface_rect) {
  p.save();

  // Draw header gradient
  QLinearGradient bg(0, UI_HEADER_HEIGHT - (UI_HEADER_HEIGHT / 2.5), 0, UI_HEADER_HEIGHT);
  bg.setColorAt(0, QColor::fromRgbF(0, 0, 0, 0.45));
  bg.setColorAt(1, QColor::fromRgbF(0, 0, 0, 0));
  p.fillRect(0, 0, surface_rect.width(), UI_HEADER_HEIGHT, bg);


  if (is_cruise_available) {
    drawSetSpeed(p, surface_rect);
  }
  drawCurrentSpeed(p, surface_rect);
  drawNavInstruction(p, surface_rect);
  drawRecorderStatus(p, surface_rect);

  p.restore();
}

void HudRenderer::drawSetSpeed(QPainter &p, const QRect &surface_rect) {
  // Draw outer box + border to contain set speed
  const QSize default_size = {172, 204};
  QSize set_speed_size = is_metric ? QSize(200, 204) : default_size;
  QRect set_speed_rect(QPoint(60 + (default_size.width() - set_speed_size.width()) / 2, 45), set_speed_size);

  // Draw set speed box
  p.setPen(QPen(QColor(255, 255, 255, 75), 6));
  p.setBrush(QColor(0, 0, 0, 166));
  p.drawRoundedRect(set_speed_rect, 32, 32);

  // Colors based on status
  QColor max_color = QColor(0xa6, 0xa6, 0xa6, 0xff);
  QColor set_speed_color = QColor(0x72, 0x72, 0x72, 0xff);
  if (is_cruise_set) {
    set_speed_color = QColor(255, 255, 255);
    if (status == STATUS_DISENGAGED) {
      max_color = QColor(255, 255, 255);
    } else if (status == STATUS_OVERRIDE) {
      max_color = QColor(0x91, 0x9b, 0x95, 0xff);
    } else {
      max_color = QColor(0x80, 0xd8, 0xa6, 0xff);
    }
  }

  // Draw "MAX" text
  p.setFont(InterFont(40, QFont::DemiBold));
  p.setPen(max_color);
  p.drawText(set_speed_rect.adjusted(0, 27, 0, 0), Qt::AlignTop | Qt::AlignHCenter, tr("MAX"));

  // Draw set speed
  QString setSpeedStr = is_cruise_set ? QString::number(std::nearbyint(set_speed)) : "–";
  p.setFont(InterFont(90, QFont::Bold));
  p.setPen(set_speed_color);
  p.drawText(set_speed_rect.adjusted(0, 77, 0, 0), Qt::AlignTop | Qt::AlignHCenter, setSpeedStr);
}

void HudRenderer::drawCurrentSpeed(QPainter &p, const QRect &surface_rect) {
  QString speedStr = QString::number(std::nearbyint(speed));

  p.setFont(InterFont(176, QFont::Bold));
  drawText(p, surface_rect.center().x(), 210, speedStr);

  p.setFont(InterFont(66));
  drawText(p, surface_rect.center().x(), 290, is_metric ? tr("km/h") : tr("mph"), 200);
}

void HudRenderer::drawText(QPainter &p, int x, int y, const QString &text, int alpha) {
  QRect real_rect = p.fontMetrics().boundingRect(text);
  real_rect.moveCenter({x, y - real_rect.height() / 2});

  p.setPen(QColor(0xff, 0xff, 0xff, alpha));
  p.drawText(real_rect.x(), real_rect.bottom(), text);
}

QString HudRenderer::formatDistance(float meters) const {
  if (!std::isfinite(meters) || meters <= 0.f) {
    return QString();
  }
  if (is_metric) {
    if (meters < 1000.f) {
      return QObject::tr("%1 m").arg(static_cast<int>(std::round(meters / 10.0f) * 10));
    }
    float km = meters / 1000.f;
    return QObject::tr("%1 km").arg(km, 0, 'f', km < 10.f ? 1 : 0);
  } else {
    float feet = meters * 3.28084f;
    if (feet < 1500.f) {
      return QObject::tr("%1 ft").arg(static_cast<int>(std::round(feet / 10.0f) * 10));
    }
    float miles = meters * 0.000621371f;
    return QObject::tr("%1 mi").arg(miles, 0, 'f', miles < 10.f ? 1 : 0);
  }
}

void HudRenderer::drawNavInstruction(QPainter &p, const QRect &surface_rect) {
  if (!nav_intent_available) return;
  QString distance_str = formatDistance(nav_intent_distance);
  if (distance_str.isEmpty() || nav_intent_description.isEmpty()) return;

  QString text = QObject::tr("%1 in %2").arg(nav_intent_description, distance_str);
  if (nav_intent_requires_lane_change) {
    text = QObject::tr("Lane change %1").arg(text);
  }

  QRect bubble(QPoint(surface_rect.center().x() - 320, 320), QSize(640, 80));
  p.setPen(Qt::NoPen);
  p.setBrush(QColor(0, 0, 0, 160));
  p.drawRoundedRect(bubble, 24, 24);

  QColor color = QColor(255, 255, 255);
  if (nav_intent_severity == "immediate") {
    color = QColor(0xff, 0x55, 0x55);
  } else if (nav_intent_severity == "near") {
    color = QColor(0xff, 0xc1, 0x2b);
  }
  p.setPen(color);
  p.setFont(InterFont(42, QFont::DemiBold));
  p.drawText(bubble, Qt::AlignCenter, text);

  QStringList debug_lines;
}

void HudRenderer::drawRecorderStatus(QPainter &p, const QRect &surface_rect) {
  const int indicator_width = 120;
  const int indicator_height = 46;
  int margin = 36;
  int x = surface_rect.right() - indicator_width - margin;
  int y = margin;

  auto severity_color = [](int severity) -> QColor {
    if (severity <= 0) return QColor("#4CD964");
    if (severity == 1) return QColor("#FFA033");
    return QColor("#FF453A");
  };

  auto draw_indicator = [&](const QString &label, int severity) {
    if (severity < 0) return;
    QRect pill(QPoint(x, y), QSize(indicator_width, indicator_height));
    p.setPen(Qt::NoPen);
    p.setBrush(QColor(0, 0, 0, 160));
    p.drawRoundedRect(pill, 18, 18);
    QRect inner = pill.adjusted(4, 4, -4, -4);
    p.setBrush(severity_color(severity));
    p.drawRoundedRect(QRect(inner.left(), inner.top(), 16, inner.height()), 8, 8);
    p.setPen(Qt::white);
    p.setFont(InterFont(30, QFont::DemiBold));
    p.drawText(inner.adjusted(24, 0, -4, 0), Qt::AlignCenter, label);
    y += indicator_height + 8;
  };

  draw_indicator("SD", recorder_storage_ok ? 0 : 2);
  draw_indicator("LOOP", recorder_loopd_severity);
  draw_indicator("CRSH", recorder_crashd_severity);
  draw_indicator("SNAP", recorder_snapd_severity);
}
