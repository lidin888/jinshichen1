#include "selfdrive/ui/qt/offroad/dmonitor_panel.h"

#include <cstdlib>

#include "selfdrive/ui/qt/widgets/controls.h"
#include "selfdrive/ui/qt/widgets/input.h"

DMonitorPanel::DMonitorPanel(SettingsWindow *parent) : ListWidget(parent) {
  addItem(new LabelControl(tr("Driver Monitoring & Cameras"), ""));

  // Driver webcam (primary, non-swappable)
  const std::string webcam_default = getenv("WEBCAM_DRIVER_DEVICE") ? getenv("WEBCAM_DRIVER_DEVICE") : "/dev/video0";
  auto driver_cam_path = new ButtonControl(tr("Driver Webcam Path"), tr("EDIT"),
    tr("Primary driver webcam used by webcamd/monitoringd.\nExamples: /dev/v4l/by-id/*webcam*, /dev/v4l/by-path/*video-index0*"));

  auto refresh_webcam = [this, driver_cam_path, webcam_default]() {
    std::string val = params.get("EOPWebcamDevice");
    driver_cam_path->setValue(QString::fromStdString(val.empty() ? webcam_default : val));
  };
  refresh_webcam();

  QObject::connect(driver_cam_path, &ButtonControl::clicked, [this, refresh_webcam, webcam_default]() {
    QString current = QString::fromStdString(params.get("EOPWebcamDevice"));
    if (current.isEmpty()) current = QString::fromStdString(webcam_default);
    QString path = InputDialog::getText(tr("Driver Webcam Path"), this,
      tr("Enter a device path or glob.\nCurrent: %1").arg(current), false, -1, current);
    if (!path.isEmpty()) {
      params.put("EOPWebcamDevice", path.toStdString());
      refresh_webcam();
    }
  });
  addItem(driver_cam_path);

  // Forward helper cameras for lane-change assist
  const std::string left_default = getenv("LEFT_CAMERA") ? getenv("LEFT_CAMERA") : "/dev/video2";
  const std::string right_default = getenv("RIGHT_CAMERA") ? getenv("RIGHT_CAMERA") : "/dev/video3";

  auto left_cam_path = new ButtonControl(tr("Forward Left Camera Path"), tr("EDIT"),
    tr("Set a persistent device path or glob for the forward-left helper camera.\nExamples: /dev/v4l/by-id/*left*, /dev/v4l/by-path/*video-index0*"));
  auto right_cam_path = new ButtonControl(tr("Forward Right Camera Path"), tr("EDIT"),
    tr("Set a persistent device path or glob for the forward-right helper camera.\nExamples: /dev/v4l/by-id/*right*, /dev/v4l/by-path/*video-index0*"));

  auto refresh_paths = [this, left_cam_path, right_cam_path, left_default, right_default]() {
    std::string left_val = params.get("EOPLeftCameraDevicePath");
    std::string right_val = params.get("EOPRightCameraDevicePath");
    left_cam_path->setValue(QString::fromStdString(left_val.empty() ? left_default : left_val));
    right_cam_path->setValue(QString::fromStdString(right_val.empty() ? right_default : right_val));
  };
  refresh_paths();

  QObject::connect(left_cam_path, &ButtonControl::clicked, [this, left_default, refresh_paths]() {
    QString current = QString::fromStdString(params.get("EOPLeftCameraDevicePath"));
    if (current.isEmpty()) current = QString::fromStdString(left_default);
    QString path = InputDialog::getText(tr("Left Camera Path"), this,
      tr("Enter a device path or glob.\nCurrent: %1").arg(current), false, -1, current);
    if (!path.isEmpty()) {
      params.put("EOPLeftCameraDevicePath", path.toStdString());
      refresh_paths();
    }
  });

  QObject::connect(right_cam_path, &ButtonControl::clicked, [this, right_default, refresh_paths]() {
    QString current = QString::fromStdString(params.get("EOPRightCameraDevicePath"));
    if (current.isEmpty()) current = QString::fromStdString(right_default);
    QString path = InputDialog::getText(tr("Right Camera Path"), this,
      tr("Enter a device path or glob.\nCurrent: %1").arg(current), false, -1, current);
    if (!path.isEmpty()) {
      params.put("EOPRightCameraDevicePath", path.toStdString());
      refresh_paths();
    }
  });

  addItem(left_cam_path);
  addItem(right_cam_path);

  auto swap_button = new ButtonControl(tr("Swap Side Hardware (Radar + Cameras)"), tr("SWAP"),
    tr("Swap left/right assignments for side radar buses and forward helper cameras.\nDriver webcam is not affected."));
  QObject::connect(swap_button, &ButtonControl::clicked, [this, refresh_paths]() {
    QString left_val = QString::fromStdString(params.get("EOPLeftCameraDevicePath"));
    QString right_val = QString::fromStdString(params.get("EOPRightCameraDevicePath"));
    int left_bus = atoi(params.get("EOPSideRadarLeftBus", "2").c_str());
    int right_bus = atoi(params.get("EOPSideRadarRightBus", "3").c_str());
    if (ConfirmationDialog::confirm(tr("Swap side hardware assignments?"), tr("CONFIRM"), this)) {
      params.put("EOPLeftCameraDevicePath", right_val.toStdString());
      params.put("EOPRightCameraDevicePath", left_val.toStdString());
      params.put("EOPSideRadarLeftBus", std::to_string(right_bus));
      params.put("EOPSideRadarRightBus", std::to_string(left_bus));
      refresh_paths();
    }
  });
  addItem(swap_button);

  // Side radar placeholders (77 GHz door-mounted)
  auto side_radar_toggle = new ParamControl("EOPSideRadarEnabled", tr("Side Radar (77 GHz)"),
    tr("Use left/right side-mounted radar over CAN for adjacent vehicles.\nRadar-first; cameras optional helpers."));

  auto left_radar_bus = new ParamSpinBoxControl("EOPSideRadarLeftBus", tr("Side Radar Left CAN Bus"),
    tr("Select CAN bus index for the driver-side radar module."), "", 0, 3, 1);
  auto right_radar_bus = new ParamSpinBoxControl("EOPSideRadarRightBus", tr("Side Radar Right CAN Bus"),
    tr("Select CAN bus index for the passenger-side radar module."), "", 0, 3, 1);

  addItem(side_radar_toggle);
  addItem(left_radar_bus);
  addItem(right_radar_bus);

  // Preview placeholders
  addItem(new LabelControl(tr("Driver Webcam Preview"), tr("Live preview coming soon")));
  addItem(new LabelControl(tr("Forward Left Preview"), tr("Live preview coming soon")));
  addItem(new LabelControl(tr("Forward Right Preview"), tr("Live preview coming soon")));
}
