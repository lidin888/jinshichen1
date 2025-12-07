#pragma once

#include <string>

#include <QApplication>
#include <QScreen>
#include <QWidget>

#if defined(QCOM2) || defined(ROCKCHIP)
#include <qpa/qplatformnativeinterface.h>
#include <wayland-client-protocol.h>
#include <QPlatformSurfaceEvent>
#endif

#include "system/hardware/hw.h"

const QString ASSET_PATH = ":/";
const QSize DEVICE_SCREEN_SIZE = {1024, 600};
const float DEVICE_SCREEN_SCALE = std::min(DEVICE_SCREEN_SIZE.width() / 2160.0f,
                                           DEVICE_SCREEN_SIZE.height() / 1080.0f);

void setMainWindow(QWidget *w);
