#pragma once

#include <QFrame>
#include <QMapLibre/Settings>

class MapPanel : public QFrame {
  Q_OBJECT

public:
  explicit MapPanel(const QMapLibre::Settings &settings, QWidget *parent = nullptr);

signals:
  void mapPanelRequested();
};
