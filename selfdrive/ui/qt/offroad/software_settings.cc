#include "selfdrive/ui/qt/offroad/settings.h"

#include <cassert>
#include <cmath>
#include <string>

#include <QDebug>
#include <QLabel>

#include "common/params.h"
#include "common/util.h"
#include "selfdrive/ui/ui.h"
#include "selfdrive/ui/qt/util.h"
#include "selfdrive/ui/qt/widgets/controls.h"
#include "selfdrive/ui/qt/widgets/input.h"
#include "system/hardware/hw.h"

// Forward declaration for OpenBLT firmware widget
extern "C" {
    QWidget* createOpenBLTUpdateWidget(QWidget* parent);
}


void SoftwarePanel::checkForUpdates() {
  std::system("pkill -SIGUSR1 -f system.updated.updated");
}

void SoftwarePanel::checkForFirmwareUpdates() {
  std::system("pkill -SIGUSR1 -f system.openblt.openblt_service");
}

SoftwarePanel::SoftwarePanel(QWidget* parent) : ListWidget(parent) {
  onroadLbl = new QLabel(tr("Updates are only downloaded while the car is off."));
  onroadLbl->setStyleSheet("font-size: 50px; font-weight: 400; text-align: left; padding-top: 30px; padding-bottom: 30px;");
  addItem(onroadLbl);

  // current version
  versionLbl = new LabelControl(tr("Current Version"), "");
  addItem(versionLbl);


  // OpenBLT firmware update integration
  QWidget* firmwareWidget = createOpenBLTUpdateWidget(this);
  if (firmwareWidget) {
    addItem(firmwareWidget);
  }

  // on/off road mode switch
  onOffRoadBtn = new ButtonControl(tr("Onroad/Offroad Mode"), tr("Offroad"));
  connect(onOffRoadBtn, &ButtonControl::clicked, [&]() {
    if (ConfirmationDialog::confirm(tr("Are you sure you want to switch mode?"), tr("CONFIRM"), this)) {
      bool val = params.getBool("EOPDeviceGoOffRoad");
      params.putBool("EOPDeviceGoOffRoad", !val);
    }
  });
  addItem(onOffRoadBtn);

  // firmware update btn
  firmwareBtn = new ButtonControl(tr("Firmware Update"), tr("CHECK"));
  connect(firmwareBtn, &ButtonControl::clicked, [=]() {
    firmwareBtn->setEnabled(false);
    if (firmwareBtn->text() == tr("CHECK")) {
      checkForFirmwareUpdates();
    } else {
      std::system("pkill -SIGHUP -f system.openblt.openblt_service");
    }
  });
  addItem(firmwareBtn);

  // download update btn
  downloadBtn = new ButtonControl(tr("Software Download"), tr("CHECK"));
  connect(downloadBtn, &ButtonControl::clicked, [=]() {
    downloadBtn->setEnabled(false);
    if (downloadBtn->text() == tr("CHECK")) {
      checkForUpdates();
    } else {
      std::system("pkill -SIGHUP -f system.updated.updated");
    }
  });
  addItem(downloadBtn);

  // install update btn
  installBtn = new ButtonControl(tr("Install Update"), tr("INSTALL"));
  connect(installBtn, &ButtonControl::clicked, [=]() {
    installBtn->setEnabled(false);
    params.putBool("DoReboot", true);
  });
  addItem(installBtn);

  // branch selecting
  /*
  targetBranchBtn = new ButtonControl(tr("Target Branch"), tr("SELECT"));
  connect(targetBranchBtn, &ButtonControl::clicked, [=]() {
    auto current = params.get("GitBranch");
    QStringList branches = QString::fromStdString(params.get("UpdaterAvailableBranches")).split(",");
    for (QString b : {current.c_str(), "devel-staging", "devel", "nightly", "nightly-dev", "master"}) {
      auto i = branches.indexOf(b);
      if (i >= 0) {
        branches.removeAt(i);
        branches.insert(0, b);
      }
    }

    QString cur = QString::fromStdString(params.get("UpdaterTargetBranch"));
    QString selection = MultiOptionDialog::getSelection(tr("Select a branch"), branches, cur, this);
    if (!selection.isEmpty()) {
      params.put("UpdaterTargetBranch", selection.toStdString());
      targetBranchBtn->setValue(QString::fromStdString(params.get("UpdaterTargetBranch")));
      checkForUpdates();
    }
  });
  if (!params.getBool("IsTestedBranch")) {
    addItem(targetBranchBtn);
  }
  */

  // uninstall button removed for EnhancedOpenpilot

  fs_watch = new ParamWatcher(this);
  QObject::connect(fs_watch, &ParamWatcher::paramChanged, [=](const QString &param_name, const QString &param_value) {
    updateLabels();
  });
  
  // Watch for firmware update parameters
  fs_watch->addParam("OpenBLTUpdateAvailable");
  fs_watch->addParam("OpenBLTState");
  fs_watch->addParam("DisableOnRoadDuringUpdate");

  connect(uiState(), &UIState::offroadTransition, [=](bool offroad) {
    is_onroad = !offroad;
    updateLabels();
  });

  updateLabels();
}

void SoftwarePanel::showEvent(QShowEvent *event) {
  // nice for testing on PC
  installBtn->setEnabled(true);

  updateLabels();
}

void SoftwarePanel::updateLabels() {
  // add these back in case the files got removed
  fs_watch->addParam("LastUpdateTime");
  fs_watch->addParam("UpdateFailedCount");
  fs_watch->addParam("UpdaterState");
  fs_watch->addParam("UpdateAvailable");
  fs_watch->addParam("EOPDeviceGoOffRoad");
  fs_watch->addParam("OpenBLTUpdateAvailable");
  fs_watch->addParam("OpenBLTState");
  fs_watch->addParam("DisableOnRoadDuringUpdate");

  if (!isVisible()) {
    return;
  }

  // updater only runs offroad
  onroadLbl->setVisible(is_onroad);
  downloadBtn->setVisible(!is_onroad);
  firmwareBtn->setVisible(!is_onroad);
  
  // firmware update blocked during on-road mode
  if (params.getBool("DisableOnRoadDuringUpdate")) {
    firmwareLbl->setText(tr("Firmware Update In Progress - On-road Mode Disabled"));
    firmwareLbl->setStyleSheet("color: red; font-weight: bold;");
  } else if (params.getBool("OpenBLTUpdateAvailable")) {
    firmwareLbl->setText(tr("Firmware Update Available"));
    firmwareLbl->setStyleSheet("color: orange; font-weight: bold;");
  } else {
    firmwareLbl->setText(tr("Firmware Up To Date"));
    firmwareLbl->setStyleSheet("");
  }

  // on/off road text change
  if (params.getBool("EOPDeviceGoOffRoad")) {
    onOffRoadBtn->setText(tr("Onroad"));
  } else {
    onOffRoadBtn->setText(tr("Offroad"));
  }

  // firmware update status
  QString firmware_state = QString::fromStdString(params.get("OpenBLTState"));
  bool firmware_failed = !params.get("LastFirmwareUpdateError").empty();
  if (firmware_state != "idle") {
    firmwareBtn->setEnabled(false);
    firmwareBtn->setValue(firmware_state);
  } else {
    if (firmware_failed) {
      firmwareBtn->setText(tr("CHECK"));
      firmwareBtn->setValue(tr("firmware update failed"));
    } else if (params.getBool("OpenBLTUpdateAvailable")) {
      firmwareBtn->setText(tr("UPDATE"));
      firmwareBtn->setValue(tr("firmware update available"));
    } else {
      firmwareBtn->setText(tr("CHECK"));
      firmwareBtn->setValue(tr("firmware up to date"));
    }
    firmwareBtn->setEnabled(true);
  }

  // download update
  QString updater_state = QString::fromStdString(params.get("UpdaterState"));
  bool failed = std::atoi(params.get("UpdateFailedCount").c_str()) > 0;
  if (updater_state != "idle") {
    downloadBtn->setEnabled(false);
    downloadBtn->setValue(updater_state);
  } else {
    if (failed) {
      downloadBtn->setText(tr("CHECK"));
      downloadBtn->setValue(tr("failed to check for update"));
    } else if (params.getBool("UpdaterFetchAvailable")) {
      downloadBtn->setText(tr("DOWNLOAD"));
      downloadBtn->setValue(tr("update available"));
    } else {
      QString lastUpdate = tr("never");
      auto tm = params.get("LastUpdateTime");
      if (!tm.empty()) {
        lastUpdate = timeAgo(QDateTime::fromString(QString::fromStdString(tm + "Z"), Qt::ISODate));
      }
      downloadBtn->setText(tr("CHECK"));
      downloadBtn->setValue(tr("up to date, last checked %1").arg(lastUpdate));
    }
    downloadBtn->setEnabled(true);
  }
//  targetBranchBtn->setValue(QString::fromStdString(params.get("UpdaterTargetBranch")));

  // current + new versions
  versionLbl->setText(QString::fromStdString(params.get("UpdaterCurrentDescription")));
  versionLbl->setDescription(QString::fromStdString(params.get("UpdaterCurrentReleaseNotes")));

  installBtn->setVisible(!is_onroad && params.getBool("UpdateAvailable"));
  installBtn->setValue(QString::fromStdString(params.get("UpdaterNewDescription")));
  installBtn->setDescription(QString::fromStdString(params.get("UpdaterNewReleaseNotes")));
  
  // Block software installation if firmware update is required
  if (params.getBool("SoftwareUpdateBlocked")) {
    installBtn->setEnabled(false);
    installBtn->setValue(tr("Firmware Update Required First"));
  }

  update();
}
