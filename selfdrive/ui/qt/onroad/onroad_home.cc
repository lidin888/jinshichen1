#include "selfdrive/ui/qt/onroad/onroad_home.h"

#include "cereal/log.capnp.h"

#include <algorithm>

#include <QPainter>
#include <QResizeEvent>
#include <QStackedLayout>

#include "selfdrive/ui/qt/util.h"

#ifdef ENABLE_MAPS
#include "selfdrive/ui/qt/maps/map_helpers.h"
#endif

OnroadWindow::OnroadWindow(QWidget *parent) : QWidget(parent) {
  QVBoxLayout *main_layout  = new QVBoxLayout(this);
  main_layout->setMargin(UI_BORDER_SIZE);
  QStackedLayout *stacked_layout = new QStackedLayout;
  stacked_layout->setStackingMode(QStackedLayout::StackAll);
  main_layout->addLayout(stacked_layout);

  nvg = new AnnotatedCameraWidget(VISION_STREAM_ROAD, this);

  QWidget * split_wrapper = new QWidget;
  split = new QHBoxLayout(split_wrapper);
  split->setContentsMargins(0, 0, 0, 0);
  split->setSpacing(0);
  split->addWidget(nvg);

  if (getenv("DUAL_CAMERA_VIEW")) {
    CameraWidget *arCam = new CameraWidget("camerad", VISION_STREAM_ROAD, this);
    split->insertWidget(0, arCam);
  }

#ifdef ENABLE_MAPS
  if (!MAPBOX_TOKEN.isEmpty()) {
    createMapWidget();
  }
#endif

  stacked_layout->addWidget(split_wrapper);

  alerts = new OnroadAlerts(this);
  alerts->setAttribute(Qt::WA_TransparentForMouseEvents, true);
  stacked_layout->addWidget(alerts);

  // setup stacking order
  alerts->raise();

  setAttribute(Qt::WA_OpaquePaintEvent);
  QObject::connect(uiState(), &UIState::uiUpdate, this, &OnroadWindow::updateState);
  QObject::connect(uiState(), &UIState::offroadTransition, this, &OnroadWindow::offroadTransition);
}

void OnroadWindow::updateEopIndicatorSideState(bool blinker_state, bool bsm_state, bool &show, bool &show_prev, int &count, QColor &color) {
  if (!blinker_state && !bsm_state) {
    show = false;
    count = 0;
  } else {
    count += 1;
  }
  if (bsm_state && blinker_state) {
    show = count % EOP_INDICATOR_BLINK_RATE_FAST == 0 ? !show : show;
    color = EOP_INDICATOR_COLOR_BSM;
  } else if (blinker_state) {
    show = count % EOP_INDICATOR_BLINK_RATE_STD == 0 ? !show : show;
    color = EOP_INDICATOR_COLOR_BLINKER;
  } else if (bsm_state) {
    show = true;
    color = EOP_INDICATOR_COLOR_BSM;
  } else {
    show = false;
  }
}

void OnroadWindow::updateEopIndicatorStates(const UIState &s) {
  const auto cs = (*s.sm)["carState"].getCarState();
  updateEopIndicatorSideState(cs.getLeftBlinker(), cs.getLeftBlindspot(), eop_indicator_show_left, eop_indicator_show_left_prev, eop_indicator_count_left, eop_indicator_color_left);
  updateEopIndicatorSideState(cs.getRightBlinker(), cs.getRightBlindspot(), eop_indicator_show_right, eop_indicator_show_right_prev, eop_indicator_count_right, eop_indicator_color_right);
}

void OnroadWindow::updateState(const UIState &s) {
  if (!s.scene.started) {
    return;
  }

  eop_indicator_show_left_prev = eop_indicator_show_left;
  eop_indicator_show_right_prev = eop_indicator_show_right;
  updateEopIndicatorStates(s);
  bool indicator_states_changed = eop_indicator_show_left != eop_indicator_show_left_prev || eop_indicator_show_right != eop_indicator_show_right_prev;

  bool convoy_left = s.scene.convoy_active && s.scene.convoy_lane_hint == cereal::EnhancedTrajectory::ConvoyLaneChangeHint::followLeft;
  bool convoy_right = s.scene.convoy_active && s.scene.convoy_lane_hint == cereal::EnhancedTrajectory::ConvoyLaneChangeHint::followRight;
  bool noo_left = s.scene.noo_active && s.scene.noo_lane_hint == "followLeft";
  bool noo_right = s.scene.noo_active && s.scene.noo_lane_hint == "followRight";

  bool autop_left = convoy_left || noo_left;
  bool autop_right = convoy_right || noo_right;

  bool torque_needed_left = (convoy_left && s.scene.convoy_requires_torque && !s.scene.convoy_torque_confirmed) ||
                            (noo_left && s.scene.noo_requires_torque && !s.scene.noo_torque_confirmed);
  bool torque_needed_right = (convoy_right && s.scene.convoy_requires_torque && !s.scene.convoy_torque_confirmed) ||
                             (noo_right && s.scene.noo_requires_torque && !s.scene.noo_torque_confirmed);

  if (autop_left) {
    if (!eop_indicator_show_left) indicator_states_changed = true;
    eop_indicator_show_left = true;
    eop_indicator_color_left = torque_needed_left ? EOP_INDICATOR_COLOR_TORQUE : EOP_INDICATOR_COLOR_AUTOP;
  }
  if (autop_right) {
    if (!eop_indicator_show_right) indicator_states_changed = true;
    eop_indicator_show_right = true;
    eop_indicator_color_right = torque_needed_right ? EOP_INDICATOR_COLOR_TORQUE : EOP_INDICATOR_COLOR_AUTOP;
  }

  bool left_blinker = cs.getLeftBlinker();
  bool right_blinker = cs.getRightBlinker();
  VisionStreamType desired_stream = VISION_STREAM_ROAD;
  if (left_blinker && s.scene.rear_left_available && !(right_blinker && s.scene.rear_right_available)) {
    desired_stream = VISION_STREAM_REAR_LEFT;
  } else if (right_blinker && s.scene.rear_right_available && !(left_blinker && s.scene.rear_left_available)) {
    desired_stream = VISION_STREAM_REAR_RIGHT;
  }

  if (desired_stream != active_stream) {
    nvg->setStreamType(desired_stream);
    active_stream = desired_stream;
  }

  alerts->updateState(s);
  nvg->updateState(s);

  bool show_alcc_state = s.scene.alcc_active && s.status == STATUS_DISENGAGED && !s.scene.alcc_paused;
  QColor bgColor = bg_colors[show_alcc_state ? STATUS_ALCC : s.status];
  if (bg != bgColor || indicator_states_changed) {
    // repaint border
    bg = bgColor;
    update();
  }
}

void OnroadWindow::offroadTransition(bool offroad) {
  alerts->clear();
}

#ifdef ENABLE_MAPS
void OnroadWindow::createMapWidget() {
  if (map_panel != nullptr) {
    return;
  }

  map_panel = new MapPanel(get_mapbox_settings(), this);
  map_panel->setFixedWidth(std::max(0, width() / 2 - UI_BORDER_SIZE));
  split->insertWidget(0, map_panel);
  map_panel->setVisible(false);

  QObject::connect(map_panel, &MapPanel::mapPanelRequested, this, &OnroadWindow::mapPanelRequested);
}
#endif

void OnroadWindow::resizeEvent(QResizeEvent *event) {
  QWidget::resizeEvent(event);
#ifdef ENABLE_MAPS
  if (map_panel) {
    map_panel->setFixedWidth(std::max(0, width() / 2 - UI_BORDER_SIZE));
  }
#endif
}

void OnroadWindow::paintEvent(QPaintEvent *event) {
  QPainter p(this);
  p.fillRect(rect(), QColor(bg.red(), bg.green(), bg.blue(), 180));
  if (eop_indicator_show_left) p.fillRect(QRect(0, 0, width() * 0.2, height()), eop_indicator_color_left);
  if (eop_indicator_show_right) p.fillRect(QRect(width() * 0.8, 0, width() * 0.2, height()), eop_indicator_color_right);
}
