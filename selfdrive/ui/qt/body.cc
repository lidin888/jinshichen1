#include "selfdrive/ui/qt/body.h"

#include <cmath>
#include <algorithm>

#include <QPainter>
#include <QStackedLayout>
#include <QStringList>

#include "common/params.h"
#include "common/timing.h"

RecordButton::RecordButton(QWidget *parent) : QPushButton(parent) {
  setCheckable(true);
  setChecked(false);
  setFixedSize(148, 148);

  QObject::connect(this, &QPushButton::toggled, [=]() {
    setEnabled(false);
  });
}

void RecordButton::paintEvent(QPaintEvent *event) {
  QPainter p(this);
  p.setRenderHint(QPainter::Antialiasing);

  QPoint center(width() / 2, height() / 2);

  QColor bg(isChecked() ? "#FFFFFF" : "#737373");
  QColor accent(isChecked() ? "#FF0000" : "#FFFFFF");
  if (!isEnabled()) {
    bg = QColor("#404040");
    accent = QColor("#FFFFFF");
  }

  if (isDown()) {
    accent.setAlphaF(0.7);
  }

  p.setPen(Qt::NoPen);
  p.setBrush(bg);
  p.drawEllipse(center, 74, 74);

  p.setPen(QPen(accent, 6));
  p.setBrush(Qt::NoBrush);
  p.drawEllipse(center, 42, 42);

  p.setPen(Qt::NoPen);
  p.setBrush(accent);
  p.drawEllipse(center, 22, 22);
}


BodyWindow::BodyWindow(QWidget *parent) : fuel_filter(1.0, 5., 1. / UI_FREQ), QWidget(parent) {
  QStackedLayout *layout = new QStackedLayout(this);
  layout->setStackingMode(QStackedLayout::StackAll);

  QWidget *w = new QWidget;
  QVBoxLayout *vlayout = new QVBoxLayout(w);
  vlayout->setMargin(45);
  layout->addWidget(w);

  // face
  face = new QLabel();
  face->setAlignment(Qt::AlignCenter);
  layout->addWidget(face);
  awake = new QMovie("../assets/body/awake.gif", {}, this);
  awake->setCacheMode(QMovie::CacheAll);
  sleep = new QMovie("../assets/body/sleep.gif", {}, this);
  sleep->setCacheMode(QMovie::CacheAll);

  // record button
  btn = new RecordButton(this);
  vlayout->addWidget(btn, 0, Qt::AlignBottom | Qt::AlignRight);
  recorders_enabled = params.getBool("RecordersEnabled");
  if (params.checkKey("ExternalStoragePresent")) {
    storage_available = params.getBool("ExternalStoragePresent");
  }
  QObject::connect(btn, &QPushButton::clicked, this, [this](bool checked) {
    params.putBool("RecordersEnabled", checked);
    btn->setEnabled(storage_available);
  });

  loopd_status = new QLabel(tr("Loopd: waiting for status"), this);
  loopd_status->setAlignment(Qt::AlignLeft | Qt::AlignVCenter);
  loopd_status->setStyleSheet("color: #FFFFFF; font-size: 24px;");
  vlayout->addWidget(loopd_status, 0, Qt::AlignLeft | Qt::AlignBottom);
  recorder_status = new QLabel(tr("Recorders: collecting status"), this);
  recorder_status->setAlignment(Qt::AlignLeft | Qt::AlignVCenter);
  recorder_status->setStyleSheet("color: #FFFFFF; font-size: 20px;");
  vlayout->addWidget(recorder_status, 0, Qt::AlignLeft | Qt::AlignBottom);
  snapd_status = new QLabel(tr("Snap: no captures yet"), this);
  snapd_status->setAlignment(Qt::AlignLeft | Qt::AlignVCenter);
  snapd_status->setStyleSheet("color: #FFFFFF; font-size: 20px;");
  vlayout->addWidget(snapd_status, 0, Qt::AlignLeft | Qt::AlignBottom);
  crashd_status = new QLabel(tr("Crash: no events yet"), this);
  crashd_status->setAlignment(Qt::AlignLeft | Qt::AlignVCenter);
  crashd_status->setStyleSheet("color: #FFFFFF; font-size: 20px;");
  vlayout->addWidget(crashd_status, 0, Qt::AlignLeft | Qt::AlignBottom);
  w->raise();

  QObject::connect(uiState(), &UIState::uiUpdate, this, &BodyWindow::updateState);
}

void BodyWindow::paintEvent(QPaintEvent *event) {
  QPainter p(this);
  p.setRenderHint(QPainter::Antialiasing);

  p.fillRect(rect(), QColor(0, 0, 0));

  // battery outline + detail
  p.translate(width() - 136, 16);
  const QColor gray = QColor("#737373");
  p.setBrush(Qt::NoBrush);
  p.setPen(QPen(gray, 4, Qt::SolidLine, Qt::RoundCap, Qt::RoundJoin));
  p.drawRoundedRect(2, 2, 78, 36, 8, 8);

  p.setPen(Qt::NoPen);
  p.setBrush(gray);
  p.drawRoundedRect(84, 12, 6, 16, 4, 4);
  p.drawRect(84, 12, 3, 16);

  // battery level
  double fuel = std::clamp(fuel_filter.x(), 0.2f, 1.0f);
  const int m = 5; // manual margin since we can't do an inner border
  p.setPen(Qt::NoPen);
  p.setBrush(fuel > 0.25 ? QColor("#32D74B") : QColor("#FF453A"));
  p.drawRoundedRect(2 + m, 2 + m, (78 - 2*m)*fuel, 36 - 2*m, 4, 4);

  // charging status
  if (charging) {
    p.setPen(Qt::NoPen);
    p.setBrush(Qt::white);
    const QPolygonF charger({
      QPointF(12.31, 0),
      QPointF(12.31, 16.92),
      QPointF(18.46, 16.92),
      QPointF(6.15, 40),
      QPointF(6.15, 23.08),
      QPointF(0, 23.08),
    });
    p.drawPolygon(charger.translated(98, 0));
  }
}

void BodyWindow::offroadTransition(bool offroad) {
  recorders_enabled = params.getBool("RecordersEnabled");
  btn->setChecked(recorders_enabled && storage_available);
  btn->setEnabled(true);
  fuel_filter.reset(1.0);
}

void BodyWindow::updateState(const UIState &s) {
  if (!isVisible()) {
    return;
  }

  const SubMaster &sm = *(s.sm);
  auto cs = sm["carState"].getCarState();

  charging = cs.getCharging();
  fuel_filter.update(cs.getFuelGauge());

  // TODO: use carState.standstill when that's fixed
  const bool standstill = std::abs(cs.getVEgo()) < 0.01;
  QMovie *m = standstill ? sleep : awake;
  if (m != face->movie()) {
    face->setMovie(m);
    face->movie()->start();
  }

  // update record button state
  bool sd_present = storage_available;
  if (params.checkKey("ExternalStoragePresent")) {
    sd_present = params.getBool("ExternalStoragePresent");
  } else {
    sd_present = true;
  }
  if (sd_present != storage_available) {
    storage_available = sd_present;
    if (!storage_available) {
      btn->setToolTip(tr("Insert SD card to enable recording"));
      if (recorders_enabled) {
        recorders_enabled = false;
        params.putBool("RecordersEnabled", false);
      }
      btn->setChecked(false);
      btn->setEnabled(false);
    } else {
      btn->setToolTip("");
      btn->setEnabled(true);
    }
  }

  if (storage_available) {
    bool enabled_now = params.getBool("RecordersEnabled");
    if (enabled_now != recorders_enabled) {
      recorders_enabled = enabled_now;
    }
    btn->setChecked(recorders_enabled);
    btn->setEnabled(true);
  }

  if (sm.frame % 5 == 0) {
    updateLoopdStatus(sm);
  }
  if (sm.updated("recordersHealth") || sm.frame % 10 == 0) {
    updateRecorderHealth(sm);
  }
  if (sm.frame % 60 == 0) {
    updateSnapdSummary();
    updateCrashSummary();
  }

  update();
}

void BodyWindow::updateLoopdStatus(const SubMaster &sm) {
  if (!loopd_status) return;
  if (sm.alive("loopdState")) {
    auto st = sm["loopdState"].getLoopdState();
    const bool recording = st.getRecording();
    const double usage = st.getStorageUsageGb();
    const double cap = st.getStorageCapGb();
    const QString age = QString::number(st.getSegmentAgeSec(), 'f', 1);
    const QString usage_str = QString::number(usage, 'f', 1);
    const QString cap_str = QString::number(cap, 'f', 1);
    const QString segment_cnt = QString::number(st.getSegmentCount());
    const double trim_age = st.getLastDeletionAgoSec();
    const double lag_sec = st.getPacketLagSec();
    const QString trim_text = trim_age < 0 ? tr("n/a") : QString::number(trim_age, 'f', 1) + tr(" s");
    const QString lag_text = lag_sec < 0 ? tr("n/a") : QString::number(lag_sec, 'f', 1) + tr(" s");
    QString text = tr("Loopd: %1 | Stream: %2 | Age: %3 s | %4 / %5 GB | Segments: %6 | Trim: %7 | Lag: %8")
      .arg(recording ? tr("Recording") : tr("Idle"))
      .arg(QString::fromStdString(st.getActiveStream()))
      .arg(age)
      .arg(usage_str)
      .arg(cap_str)
      .arg(segment_cnt)
      .arg(trim_text)
      .arg(lag_text);
    loopd_status->setText(text);
    loopd_status->setStyleSheet(recording ? "color: #4CD964; font-size: 24px;" : "color: #FFA033; font-size: 24px;");
  } else {
    loopd_status->setText(tr("Loopd: status unavailable"));
    loopd_status->setStyleSheet("color: #FF453A; font-size: 24px;");
  }
}

void BodyWindow::updateRecorderHealth(const SubMaster &sm) {
  if (!recorder_status) return;
  if (sm.updated("recordersHealth")) {
    auto health = sm["recordersHealth"].getRecordersHealth();
    recorder_storage_ok = health.getStorageOk();
    const double msg_ms = static_cast<double>(health.getTimestampMonoMs());
    auto statuses = health.getStatuses();
    for (int i = 0; i < statuses.size(); ++i) {
      const auto st = statuses[i];
      RecorderDisplay disp;
      disp.running = st.getRunning();
      disp.recording = st.getRecording();
      disp.lag_sec = st.getPacketLagSec();
      disp.stream = QString::fromStdString(st.getStream());
      disp.error = QString::fromStdString(st.getError());
      disp.last_msg_ms = msg_ms;
      recorder_status_map[QString::fromStdString(st.getName())] = disp;
    }
  }
  refreshRecorderLabel();
}

void BodyWindow::refreshRecorderLabel() {
  if (!recorder_status) return;
  const double now_ms = nanos_since_boot() / 1e6;
  auto format_status = [&](const QString &name) -> QString {
    QString display_name = name.toUpper();
    auto it = recorder_status_map.find(name);
    if (it == recorder_status_map.end()) {
      return tr("%1: none").arg(display_name);
    }
    const RecorderDisplay &info = it->second;
    const double age_ms = now_ms - info.last_msg_ms;
    const bool stale = age_ms > 3000.0;
    if (!info.running) {
      return tr("%1: stopped").arg(display_name);
    }
    if (stale) {
      return tr("%1: stale").arg(display_name);
    }
    if (!info.error.isEmpty()) {
      return tr("%1: %2").arg(display_name, info.error);
    }
    if (info.recording) {
      return tr("%1: rec (%2 s)").arg(display_name).arg(QString::number(std::max(0.0, info.lag_sec), 'f', 1));
    }
    return tr("%1: idle").arg(display_name);
  };

  QStringList names = {QStringLiteral("loopd"), QStringLiteral("crashd"), QStringLiteral("snapd")};
  QStringList parts;
  for (const auto &name : names) {
    parts << format_status(name);
  }
  QString storage_text = recorder_storage_ok ? tr("Storage OK") : tr("Storage missing");
  QString text = tr("Recorders: %1 | %2").arg(parts.join(QStringLiteral("  |  "))).arg(storage_text);

  int severity = 0; // 0 good, 1 warn, 2 bad
  for (const auto &name : names) {
    auto it = recorder_status_map.find(name);
    if (it == recorder_status_map.end()) {
      severity = std::max(severity, 2);
      continue;
    }
    const auto &info = it->second;
    double age_ms = now_ms - info.last_msg_ms;
    if (!info.running || (!info.error.isEmpty())) {
      severity = std::max(severity, 2);
    } else if (age_ms > 3000.0 || (!info.recording && name != QStringLiteral("loopd"))) {
      severity = std::max(severity, 1);
    }
  }
  QString color = "#4CD964";
  if (severity == 1) color = "#FFA033";
  if (severity >= 2) color = "#FF453A";
  recorder_status->setText(text);
  recorder_status->setStyleSheet(QString("color: %1; font-size: 20px;").arg(color));
}

void BodyWindow::updateSnapdSummary() {
  if (!snapd_status) return;
  QString payload = QString::fromStdString(params.get("LastSnapEvent"));
  if (payload.isEmpty()) {
    snapd_status->setText(tr("Snap: no captures yet"));
    snapd_status->setStyleSheet("color: #FFFFFF; font-size: 20px;");
    return;
  }
  QJsonParseError err;
  QJsonDocument doc = QJsonDocument::fromJson(payload.toUtf8(), &err);
  if (err.error != QJsonParseError::NoError || !doc.isObject()) {
    snapd_status->setText(tr("Snap: unreadable summary"));
    snapd_status->setStyleSheet("color: #FF453A; font-size: 20px;");
    return;
  }
  const QJsonObject obj = doc.object();
  const double ts = obj.value("timestamp").toDouble(0.0);
  const QString route = obj.value("route").toString();
  const QString event_dir = obj.value("event_dir").toString();
  const QString segments = obj.value("segments_dir").toString();
  double age_sec = ts > 0.0 ? (QDateTime::currentSecsSinceEpoch() - ts) : -1.0;
  QString age_text = age_sec >= 0.0 ? tr("%1 min ago").arg(age_sec / 60.0, 0, 'f', 1) : tr("unknown time");
  QString dest = !route.isEmpty() ? route : event_dir;
  QString text = tr("Snap: %1 (%2)").arg(dest.isEmpty() ? tr("unnamed") : dest, age_text);
  if (!segments.isEmpty()) {
    text += tr(" | segments: %1").arg(segments);
  }
  QString color = "#FFFFFF";
  if (age_sec < 0) {
    color = "#FFA033";
  } else if (age_sec > 3600.0) {
    color = "#FFA033";
  }
  snapd_status->setText(text);
  snapd_status->setStyleSheet(QString("color: %1; font-size: 20px;").arg(color));
}

void BodyWindow::updateCrashSummary() {
  if (!crashd_status) return;
  QString payload = QString::fromStdString(params.get("LastCrashEvent"));
  if (payload.isEmpty()) {
    crashd_status->setText(tr("Crash: no events yet"));
    crashd_status->setStyleSheet("color: #FFFFFF; font-size: 20px;");
    return;
  }
  QJsonParseError err;
  QJsonDocument doc = QJsonDocument::fromJson(payload.toUtf8(), &err);
  if (err.error != QJsonParseError::NoError || !doc.isObject()) {
    crashd_status->setText(tr("Crash: unreadable summary"));
    crashd_status->setStyleSheet("color: #FF453A; font-size: 20px;");
    return;
  }
  const QJsonObject obj = doc.object();
  const double ts = obj.value("timestamp").toDouble(0.0);
  const QString route = obj.value("route").toString();
  const QString event_dir = obj.value("event_dir").toString();
  const QString segments = obj.value("segments_dir").toString();
  double age_sec = ts > 0.0 ? (QDateTime::currentSecsSinceEpoch() - ts) : -1.0;
  QString age_text = age_sec >= 0.0 ? tr("%1 min ago").arg(age_sec / 60.0, 0, 'f', 1) : tr("unknown time");
  QString dest = !route.isEmpty() ? route : event_dir;
  QString text = tr("Crash: %1 (%2)").arg(dest.isEmpty() ? tr("unnamed") : dest, age_text);
  if (!segments.isEmpty()) {
    text += tr(" | segments: %1").arg(segments);
  }
  QString color = "#FFFFFF";
  if (age_sec < 0) {
    color = "#FFA033";
  } else if (age_sec > 86400.0) { // older than a day -> warn
    color = "#FFA033";
  }
  crashd_status->setText(text);
  crashd_status->setStyleSheet(QString("color: %1; font-size: 20px;").arg(color));
}
