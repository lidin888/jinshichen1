#include "selfdrive/ui/qt/offroad/openblt_update_widget.h"

#include <QVBoxLayout>
#include <QHBoxLayout>
#include <QGridLayout>
#include <QLabel>
#include <QComboBox>
#include <QProgressBar>
#include <QTextEdit>
#include <QPushButton>
#include <QGroupBox>
#include <QTimer>
#include <QMessageBox>

#include "common/params.h"
#include "common/util.h"
#include "selfdrive/ui/qt/util.h"
#include "selfdrive/ui/qt/widgets/input.h"

// Simple implementation that integrates with the existing software panel
// This provides the create_openblt_firmware_status_widget function

class SimpleOpenBLTFirmwareWidget : public QWidget {
    Q_OBJECT

public:
    explicit SimpleOpenBLTFirmwareWidget(QWidget* parent = nullptr) : QWidget(parent) {
        setupUI();
        setupConnections();
        
        // Start status update timer
        status_timer = new QTimer(this);
        connect(status_timer, &QTimer::timeout, this, &SimpleOpenBLTFirmwareWidget::updateStatus);
        status_timer->start(1000); // Update every second
        
        updateStatus();
    }

private slots:
    void updateStatus() {
        Params params;
        
        // Update firmware status
        bool update_available = params.getBool("OpenBLTUpdateAvailable");
        std::string firmware_version = params.get("OpenBLTFirmwareVersion");
        std::string device_type = params.get("OpenBLTDeviceType");
        
        if (firmware_version.empty()) {
            firmware_version = "Unknown";
        }
        if (device_type.empty()) {
            device_type = "TC275";
        }
        
        status_label->setText(QString("Device: %1, Version: %2")
            .arg(QString::fromStdString(device_type))
            .arg(QString::fromStdString(firmware_version)));
        
        if (update_available) {
            status_label->setStyleSheet("color: orange; font-weight: bold;");
            status_label->setText(status_label->text() + " - Update Available");
        } else {
            status_label->setStyleSheet("color: green;");
            status_label->setText(status_label->text() + " - Up to Date");
        }
    }

private:
    void setupUI() {
        QVBoxLayout* main_layout = new QVBoxLayout(this);
        
        // Create firmware status group
        QGroupBox* firmware_group = new QGroupBox("OpenBLT Firmware Status");
        QVBoxLayout* firmware_layout = new QVBoxLayout(firmware_group);
        
        status_label = new QLabel("Checking firmware status...");
        firmware_layout->addWidget(status_label);
        
        main_layout->addWidget(firmware_group);
        setLayout(main_layout);
    }
    
    void setupConnections() {
        // Connect to param watcher if available
        // This would be handled by the parent SoftwarePanel
    }

    QLabel* status_label;
    QTimer* status_timer;
};

// Factory function to create the widget - matches the expected interface
extern "C" QWidget* create_openblt_firmware_status_widget(QWidget* parent) {
    return new SimpleOpenBLTFirmwareWidget(parent);
}