#pragma once

#include "selfdrive/ui/qt/offroad/settings.h"

class DMonitorPanel : public ListWidget {
  Q_OBJECT
public:
  explicit DMonitorPanel(SettingsWindow *parent);
};
