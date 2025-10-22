#pragma once

#include <algorithm>
#include <cmath>
#include <optional>
#include <vector>

#include <QDateTime>
#include <QFileSystemWatcher>
#include <QPainter>
#include <QPixmap>
#include <QSurfaceFormat>
#include <QWidget>

#include "cereal/gen/cpp/car.capnp.h"
#include "common/params.h"
#include "selfdrive/ui/qt/qt_window.h"

QString getVersion();
QString getBrand();
QString getUserAgent();
std::optional<QString> getDongleId();
QMap<QString, QString> getSupportedLanguages();
void setQtSurfaceFormat();
void sigTermHandler(int s);
QString timeAgo(const QDateTime &date);
void swagLogMessageHandler(QtMsgType type, const QMessageLogContext &context, const QString &msg);
void initApp(int argc, char *argv[], bool disable_hidpi = true);
QWidget* topWidget(QWidget* widget);
QPixmap loadPixmap(const QString &fileName, const QSize &size = {}, Qt::AspectRatioMode aspectRatioMode = Qt::KeepAspectRatio);
QPixmap bootstrapPixmap(const QString &id);
bool hasLongitudinalControl(const cereal::CarParams::Reader &car_params);

struct InterFont : public QFont {
  InterFont(int pixel_size, QFont::Weight weight = QFont::Normal) : QFont("Inter") {
    int scaled = std::max(1, int(std::round(pixel_size * DEVICE_SCREEN_SCALE)));
    setPixelSize(scaled);
    setWeight(weight);
  }
};

inline int scaledSize(int value) {
  return std::max(1, int(std::round(value * DEVICE_SCREEN_SCALE)));
}

class ParamWatcher : public QObject {
  Q_OBJECT

public:
  ParamWatcher(QObject *parent);
  void addParam(const QString &param_name);

signals:
  void paramChanged(const QString &param_name, const QString &param_value);

private:
  void fileChanged(const QString &path);

  QFileSystemWatcher *watcher;
  QHash<QString, QString> params_hash;
  Params params;
};
