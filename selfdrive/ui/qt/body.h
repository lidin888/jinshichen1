#pragma once

#include <QMovie>
#include <QLabel>
#include <QPushButton>
#include <map>
#include <QString>
#include <QJsonDocument>
#include <QJsonObject>
#include <QDateTime>

#include "common/params.h"
#include "common/util.h"
#include "selfdrive/ui/ui.h"

class SubMaster;

class RecordButton : public QPushButton {
  Q_OBJECT

public:
  RecordButton(QWidget* parent = 0);

private:
  void paintEvent(QPaintEvent*) override;
};

class BodyWindow : public QWidget {
  Q_OBJECT

public:
  BodyWindow(QWidget* parent = 0);

private:
  bool charging = false;
  FirstOrderFilter fuel_filter;
  QLabel *face;
  QMovie *awake, *sleep;
  RecordButton *btn;
  QLabel *loopd_status;
  QLabel *recorder_status;
  QLabel *snapd_status;
  QLabel *crashd_status;
  Params params;
  bool storage_available = true;
  bool recorders_enabled = true;
  void paintEvent(QPaintEvent*) override;
  void updateLoopdStatus(const SubMaster &sm);
  void updateRecorderHealth(const SubMaster &sm);
  void refreshRecorderLabel();
  void updateSnapdSummary();
  void updateCrashSummary();
  struct RecorderDisplay {
    bool running = false;
    bool recording = false;
    double lag_sec = -1.0;
    double last_msg_ms = 0.0;
    QString stream;
    QString error;
  };
  std::map<QString, RecorderDisplay> recorder_status_map;
  bool recorder_storage_ok = true;
  QString last_snap_summary;
  double last_snap_timestamp = 0.0;
  QString last_crash_summary;
  double last_crash_timestamp = 0.0;

private slots:
  void updateState(const UIState &s);
  void offroadTransition(bool onroad);
};
