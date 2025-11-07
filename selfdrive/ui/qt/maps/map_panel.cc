#include "selfdrive/ui/qt/maps/map_panel.h"

#include "selfdrive/ui/qt/maps/map_panel.h"

#include <QVBoxLayout>

#include "selfdrive/ui/qt/maps/map.h"
#include "selfdrive/ui/ui.h"

MapPanel::MapPanel(const QMapLibre::Settings &mapboxSettings, QWidget *parent) : QFrame(parent) {
  auto *layout = new QVBoxLayout(this);
  layout->setContentsMargins(0, 0, 0, 0);

  auto *map = new MapWindow(mapboxSettings);
  layout->addWidget(map);

  QObject::connect(uiState(), &UIState::offroadTransition, map, &MapWindow::offroadTransition);
  QObject::connect(device(), &Device::interactiveTimeout, this, [this]() {
    setVisible(false);
  });
  QObject::connect(map, &MapWindow::requestVisible, this, [this](bool visible) {
    if (visible) {
      emit mapPanelRequested();
    }
    setVisible(visible);
  });

  setVisible(false);
}
