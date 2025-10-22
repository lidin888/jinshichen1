# PyQt5 UI Migration Plan

**Objective:** Replace C++ Qt UI with PyQt5 UI using nagasware as baseline

**Strategy:** Incremental migration with rollback safety at every phase

**Timeline:** 3 weeks (15 working days) → **UPDATED: 18-19 days (see gap analysis)**

**Risk Level:** MEDIUM (mitigated by phased approach with fallback)

**Gap Analysis:** See `/home/vcar/nagaspilot/porting/UI_MIGRATION_GAP_ANALYSIS.md` for comprehensive validation

---

## Migration Philosophy

### Core Principles:
1. **Never break the running system** - C++ UI stays enabled until PyQt5 is proven
2. **Incremental validation** - Each phase has acceptance criteria before proceeding
3. **Rollback safety** - Can revert to C++ UI at any point
4. **Performance gates** - Must meet CPU/memory targets before production

### Why This Order:
```
Phase 1: Clean slate (remove old Python UI cruft)
    ↓
Phase 2: Foundation (cereal, VisionIPC bridges tested independently)
    ↓
Phase 3: Structure (copy nagasware, create skeleton)
    ↓
Phase 4: Integration (connect bridges to views)
    ↓
Phase 5: Parallel testing (both UIs running, validate parity)
    ↓
Phase 6: Cutover (disable C++ UI, enable PyQt5)
    ↓
Phase 7: Optimization (RK3588 hardware acceleration)
```

---

## Phase 0: Pre-Migration Checklist (Day 0)

### Prerequisites Validation

**Hardware:**
```bash
# RK3588 platform check
uname -a | grep rk3588 || echo "⚠️ Not on RK3588"

# RGA library
test -f /usr/lib/aarch64-linux-gnu/librga.so && echo "✅ RGA available" || echo "❌ RGA missing"

# Mali GPU
test -e /dev/mali0 && echo "✅ Mali GPU found" || echo "❌ Mali GPU missing"

# DRM/KMS
test -e /dev/dri/card0 && echo "✅ DRM available" || echo "❌ DRM missing"
```

**Software:**
```bash
# PyQt5 installation
python3 -c "from PyQt5.QtWidgets import QApplication; print('✅ PyQt5 installed')" || echo "❌ PyQt5 missing"

# Cereal bindings
python3 -c "from cereal import messaging; print('✅ Cereal bindings OK')" || echo "❌ Cereal missing"

# VisionIPC
python3 -c "from msgq.visionipc import VisionIpcClient; print('✅ VisionIPC OK')" || echo "❌ VisionIPC missing"
```

**Backup:**
```bash
# Create backup branch
cd /home/vcar/nagaspilot
git checkout -b backup/pre-pyqt5-migration
git add -A
git commit -m "backup: Pre-PyQt5 migration snapshot"
git checkout think/N1

# Tag current commit
git tag pre-pyqt5-migration
```

**Acceptance:** All checks pass ✅

---

## Phase 1: Remove Old Python UI (Day 1)

### Goal: Clean up disabled Raylib UI to avoid confusion

**Current State:**
```
selfdrive/ui/
├── ui.py              # Disabled Python/Raylib UI entry point
├── raylib/            # Custom raylib bindings (if exists)
└── system/ui/         # Python UI widgets (disabled)

system/manager/process_config.py:
  PythonProcess("raylib_ui", ..., enabled=False)  # ← Currently disabled
```

**Problem:**
- Disabled Raylib UI creates confusion (is it used? can we modify it?)
- Occupies namespace that PyQt5 needs
- May have circular dependencies

### Steps:

#### 1.1 Disable Raylib UI in process config
```bash
# File: system/manager/process_config.py

# Find line 93:
# PythonProcess("raylib_ui", "selfdrive.ui.ui", always_run, enabled=False, ...)

# Comment out entirely:
# PythonProcess("raylib_ui", "selfdrive.ui.ui", always_run, enabled=False, ...),  # REMOVED - Migrating to PyQt5
```

#### 1.2 Archive Python UI files (don't delete - keep for reference)
```bash
cd /home/vcar/nagaspilot

# Create archive directory
mkdir -p archive/raylib_ui_backup_$(date +%Y%m%d)

# Move disabled UI files to archive
mv selfdrive/ui/ui.py archive/raylib_ui_backup_*/
mv selfdrive/ui/ui_state.py archive/raylib_ui_backup_*/ 2>/dev/null || true

# Move UI widgets (if they exist as separate module)
if [ -d "system/ui" ]; then
    cp -r system/ui archive/raylib_ui_backup_*/
fi

# Document what was removed
cat > archive/raylib_ui_backup_*/README.md << 'EOF'
# Raylib UI Archive

This directory contains the original Python/Raylib UI that was disabled.

**Date Archived:** $(date)
**Reason:** Migrating to PyQt5 UI based on nagasware

**Original Location:**
- selfdrive/ui/ui.py (entry point)
- selfdrive/ui/ui_state.py (state management)
- system/ui/ (widget implementations)

**Status:** Disabled since [unknown], never reached production

**Reference:** Can be used for pattern comparison during PyQt5 migration
EOF
```

#### 1.3 Clean up imports and references
```bash
# Find any code that imports the old UI
grep -r "from selfdrive.ui.ui import\|from system.ui import" selfdrive/ system/ --include="*.py"

# Expected: Should only find process_config.py (which we commented out)
# If others found, comment them out too
```

#### 1.4 Verify system still works without Python UI
```bash
# Restart manager to verify no import errors
sudo systemctl restart comma

# Check logs
journalctl -u comma -n 50 --no-pager | grep -i "error\|fail"

# C++ UI should still be running
ps aux | grep "./ui" | grep -v grep
```

### Acceptance Criteria:
- [ ] Raylib UI files archived (not deleted)
- [ ] No import errors in manager logs
- [ ] C++ UI still functional
- [ ] `ps aux | grep raylib_ui` returns nothing

**Time:** 2-3 hours

**Rollback:** `git checkout system/manager/process_config.py`

---

## Phase 2: Setup Cereal & VisionIPC Bridges (Days 2-3)

### Goal: Create and test data bridges BEFORE building UI

**Rationale:** Validate zero-copy communication works independently

### 2.1 Create PyQt5 Module Structure (Day 2 Morning)

```bash
cd /home/vcar/nagaspilot

# Create PyQt5 module structure
mkdir -p selfdrive/ui/pyqt5/{bridge,views,widgets,utils,config,resources}
mkdir -p selfdrive/ui/pyqt5/widgets/{camera,overlays}
mkdir -p selfdrive/ui/pyqt5/resources/{images,styles,fonts}

# Create __init__.py files
touch selfdrive/ui/pyqt5/__init__.py
touch selfdrive/ui/pyqt5/bridge/__init__.py
touch selfdrive/ui/pyqt5/views/__init__.py
touch selfdrive/ui/pyqt5/widgets/__init__.py
touch selfdrive/ui/pyqt5/widgets/camera/__init__.py
touch selfdrive/ui/pyqt5/widgets/overlays/__init__.py
touch selfdrive/ui/pyqt5/utils/__init__.py

# Create placeholder main.py
cat > selfdrive/ui/pyqt5/__init__.py << 'EOF'
"""
nagaspilot PyQt5 UI
Based on nagasware architecture with cereal/VisionIPC integration
"""
__version__ = "0.1.0"
EOF
```

### 2.2 Implement CerealBridge (Day 2 Afternoon)

**File:** `selfdrive/ui/pyqt5/bridge/cereal_bridge.py`

```python
#!/usr/bin/env python3
"""
Cereal Message Bridge - Translates cereal msgq to Qt signals
Zero-copy message passing with non-blocking updates
"""
from PyQt5.QtCore import QObject, QTimer, pyqtSignal, Qt
from cereal import messaging
import time

class CerealBridge(QObject):
    """Bridge between cereal messaging and PyQt5 signals"""

    # Define signals for each message type
    model_updated = pyqtSignal(object)        # modelV2
    car_state_updated = pyqtSignal(object)    # carState
    controls_updated = pyqtSignal(object)     # controlsState
    calibration_updated = pyqtSignal(object)  # liveCalibration
    radar_updated = pyqtSignal(object)        # radarState
    device_state_updated = pyqtSignal(object) # deviceState
    panda_states_updated = pyqtSignal(object) # pandaStates

    def __init__(self, update_rate_hz=30, parent=None):
        super().__init__(parent)

        # Subscribe to all UI-relevant topics
        self.topics = [
            'modelV2', 'carState', 'controlsState', 'liveCalibration',
            'radarState', 'deviceState', 'pandaStates', 'carParams',
            'roadCameraState', 'wideRoadCameraState'
        ]

        self.sm = messaging.SubMaster(self.topics)

        # Update timer (non-blocking polling)
        self.timer = QTimer()
        self.timer.timeout.connect(self.update)
        self.timer.setInterval(int(1000 / update_rate_hz))
        self.timer.setTimerType(Qt.PreciseTimer)

        # Performance tracking
        self.frame_count = 0
        self.last_log_time = time.monotonic()

    def start(self):
        """Start polling cereal messages"""
        self.timer.start()
        print(f"CerealBridge started @ {1000/self.timer.interval():.1f} Hz")

    def stop(self):
        """Stop polling"""
        self.timer.stop()
        print("CerealBridge stopped")

    def update(self):
        """Poll messages and emit signals (non-blocking)"""
        # Non-blocking poll (timeout=0)
        self.sm.update(0)

        # Emit signals only for updated messages (zero-copy)
        if self.sm.updated['modelV2']:
            self.model_updated.emit(self.sm['modelV2'])

        if self.sm.updated['carState']:
            self.car_state_updated.emit(self.sm['carState'])

        if self.sm.updated['controlsState']:
            self.controls_updated.emit(self.sm['controlsState'])

        if self.sm.updated['liveCalibration']:
            self.calibration_updated.emit(self.sm['liveCalibration'])

        if self.sm.updated['radarState']:
            self.radar_updated.emit(self.sm['radarState'])

        if self.sm.updated['deviceState']:
            self.device_state_updated.emit(self.sm['deviceState'])

        if self.sm.updated['pandaStates']:
            self.panda_states_updated.emit(self.sm['pandaStates'])

        # Performance logging (every 100 frames)
        self.frame_count += 1
        if self.frame_count % 100 == 0:
            self._log_performance()

    def _log_performance(self):
        """Log update rate"""
        now = time.monotonic()
        elapsed = now - self.last_log_time
        fps = 100 / elapsed

        if fps < 25:  # Warning if below 25 Hz
            print(f"⚠️  CerealBridge slow: {fps:.1f} Hz")

        self.last_log_time = now

    def get_data(self, topic):
        """Get latest data for a topic (compatibility API)"""
        return self.sm[topic]


if __name__ == '__main__':
    """Test CerealBridge independently"""
    from PyQt5.QtWidgets import QApplication
    import sys

    app = QApplication(sys.argv)

    bridge = CerealBridge(update_rate_hz=20)

    # Test signal connections
    bridge.model_updated.connect(lambda m: print(f"Model frame: {m.frameId}"))
    bridge.car_state_updated.connect(lambda c: print(f"Speed: {c.vEgo:.1f} m/s"))

    bridge.start()

    print("CerealBridge test running... (Ctrl+C to exit)")
    sys.exit(app.exec_())
```

**Test:**
```bash
# Run standalone test
cd /home/vcar/nagaspilot
python3 selfdrive/ui/pyqt5/bridge/cereal_bridge.py

# Expected output:
# CerealBridge started @ 20.0 Hz
# Speed: 0.0 m/s
# Model frame: 12345
# Speed: 0.0 m/s
# ...
```

### 2.3 Implement VisionIPC Thread (Day 3 Morning)

**File:** `selfdrive/ui/pyqt5/bridge/visionipc_thread.py`

```python
#!/usr/bin/env python3
"""
VisionIPC Background Thread - Receives camera frames
Zero-copy buffer passing to Qt main thread via signals
"""
from PyQt5.QtCore import QThread, pyqtSignal
from msgq.visionipc import VisionIpcClient, VisionStreamType
import numpy as np
import time

class VisionIpcThread(QThread):
    """Background thread for VisionIPC frame reception"""

    # Signal: (stream_type, frame_data, width, height, stride)
    frame_ready = pyqtSignal(int, object, int, int, int)

    def __init__(self, stream_type: VisionStreamType, parent=None):
        super().__init__(parent)
        self.stream_type = stream_type
        self.running = False
        self.vipc = None

    def run(self):
        """Main receive loop"""
        # Determine process name
        if self.stream_type in [VisionStreamType.VISION_STREAM_ROAD,
                                VisionStreamType.VISION_STREAM_WIDE_ROAD]:
            proc_name = "camerad"
        elif self.stream_type in [VisionStreamType.VISION_STREAM_REAR_LEFT,
                                   VisionStreamType.VISION_STREAM_REAR_RIGHT]:
            proc_name = "rearcamerad"
        else:
            proc_name = "camerad"

        # Create VisionIPC client with conflation (drop old frames)
        self.vipc = VisionIpcClient(proc_name, self.stream_type, conflate=True)

        # Connection retry loop
        self.running = True
        while self.running and not self.vipc.connect(False):
            print(f"VisionIPC: Waiting for {proc_name} stream {self.stream_type}...")
            time.sleep(0.2)

        if not self.running:
            return

        print(f"✅ VisionIPC connected: {proc_name} stream {self.stream_type}")

        # Main receive loop
        frame_count = 0
        while self.running:
            # Non-blocking receive with short timeout
            buf = self.vipc.recv(timeout_ms=100)

            if buf is not None:
                # Emit signal with buffer info (zero-copy)
                self.frame_ready.emit(
                    self.stream_type,
                    buf,  # Pass entire VisionBuf object
                    buf.width,
                    buf.height,
                    buf.stride
                )

                frame_count += 1
                if frame_count % 100 == 0:
                    print(f"VisionIPC: {frame_count} frames received from stream {self.stream_type}")

    def stop(self):
        """Stop the thread gracefully"""
        print(f"Stopping VisionIPC thread for stream {self.stream_type}...")
        self.running = False


if __name__ == '__main__':
    """Test VisionIPC thread independently"""
    from PyQt5.QtWidgets import QApplication
    from msgq.visionipc import VisionStreamType
    import sys

    app = QApplication(sys.argv)

    # Test road camera stream
    thread = VisionIpcThread(VisionStreamType.VISION_STREAM_ROAD)

    def on_frame(stream_type, buf, width, height, stride):
        print(f"Frame: {width}x{height}, stride={stride}, fd={buf.fd}")

    thread.frame_ready.connect(on_frame)
    thread.start()

    print("VisionIPC test running... (Ctrl+C to exit)")
    sys.exit(app.exec_())
```

**Test:**
```bash
# Ensure camerad is running
ps aux | grep camerad

# Run standalone test
python3 selfdrive/ui/pyqt5/bridge/visionipc_thread.py

# Expected output:
# VisionIPC: Waiting for camerad stream 0...
# ✅ VisionIPC connected: camerad stream 0
# Frame: 1928x1208, stride=1928, fd=42
# Frame: 1928x1208, stride=1928, fd=43
# ...
```

### 2.4 Validate Bridges (Day 3 Afternoon)

**Test Script:** `selfdrive/ui/pyqt5/bridge/test_bridges.py`

```python
#!/usr/bin/env python3
"""
Integration test: CerealBridge + VisionIPC together
Validates zero-copy communication works
"""
from PyQt5.QtWidgets import QApplication, QMainWindow, QLabel, QVBoxLayout, QWidget
from PyQt5.QtCore import pyqtSlot
from cereal_bridge import CerealBridge
from visionipc_thread import VisionIpcThread
from msgq.visionipc import VisionStreamType
import sys

class BridgeTestWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Bridge Integration Test")
        self.resize(800, 600)

        # UI labels
        layout = QVBoxLayout()
        self.model_label = QLabel("Model: Waiting...")
        self.car_label = QLabel("Car State: Waiting...")
        self.camera_label = QLabel("Camera: Waiting...")

        layout.addWidget(self.model_label)
        layout.addWidget(self.car_label)
        layout.addWidget(self.camera_label)

        container = QWidget()
        container.setLayout(layout)
        self.setCentralWidget(container)

        # Setup bridges
        self.cereal_bridge = CerealBridge(update_rate_hz=20)
        self.cereal_bridge.model_updated.connect(self.on_model_updated)
        self.cereal_bridge.car_state_updated.connect(self.on_car_state_updated)
        self.cereal_bridge.start()

        self.vipc_thread = VisionIpcThread(VisionStreamType.VISION_STREAM_ROAD)
        self.vipc_thread.frame_ready.connect(self.on_frame_ready)
        self.vipc_thread.start()

        print("✅ Bridge test started")

    @pyqtSlot(object)
    def on_model_updated(self, model):
        self.model_label.setText(f"Model: frame={model.frameId}")

    @pyqtSlot(object)
    def on_car_state_updated(self, car_state):
        self.car_label.setText(f"Car: vEgo={car_state.vEgo:.1f} m/s")

    @pyqtSlot(int, object, int, int, int)
    def on_frame_ready(self, stream_type, buf, width, height, stride):
        self.camera_label.setText(f"Camera: {width}x{height} @ {stride} stride")

    def closeEvent(self, event):
        self.cereal_bridge.stop()
        self.vipc_thread.stop()
        self.vipc_thread.wait(1000)
        super().closeEvent(event)

if __name__ == '__main__':
    app = QApplication(sys.argv)
    window = BridgeTestWindow()
    window.show()
    sys.exit(app.exec_())
```

**Run Test:**
```bash
python3 selfdrive/ui/pyqt5/bridge/test_bridges.py

# Should see window with updating labels:
# Model: frame=12345
# Car: vEgo=0.0 m/s
# Camera: 1928x1208 @ 1928 stride
```

### Acceptance Criteria (Phase 2):
- [ ] CerealBridge receives messages at 20+ Hz
- [ ] VisionIPC thread receives camera frames at 20 FPS
- [ ] No memory leaks after 5 minutes
- [ ] CPU usage <5% for bridges alone
- [ ] Test window shows live data updates

**Time:** 2 days (16 hours)

**Rollback:** Delete `selfdrive/ui/pyqt5/bridge/` directory

---

## Phase 3: Copy nagasware Files & Create Skeleton (Days 4-5)

### Goal: Import nagasware components and create basic structure

### 3.1 Copy Direct-Port Components (Day 4 Morning)

```bash
cd /home/vcar/nagaspilot

# Copy BorderOverlay (production-ready)
cp /home/vcar/nagasware/pyqt5/src/ui/components/onroad/border_overlay.py \
   selfdrive/ui/pyqt5/widgets/overlays/

# Copy Config System
cp /home/vcar/nagasware/pyqt5/shared/config/simple_config.py \
   selfdrive/ui/pyqt5/config/config_manager.py

# Copy Top/Bottom Overlays
cp /home/vcar/nagasware/pyqt5/src/ui/components/overlays/top_overlay.py \
   selfdrive/ui/pyqt5/widgets/overlays/

cp /home/vcar/nagasware/pyqt5/src/ui/components/overlays/bottom_overlay.py \
   selfdrive/ui/pyqt5/widgets/overlays/

# Create display config YAML
mkdir -p selfdrive/ui/pyqt5/config
cat > selfdrive/ui/pyqt5/config/display.yaml << 'EOF'
display:
  width: 1920
  height: 1080
  top_bar_height: 50
  bottom_bar_height: 50
  content_height: 980

panels:
  left:
    width: 400
    height: 980
    x: 10
    y: 50
  center:
    width: 1100
    height: 980
    x: 410
    y: 50
  right:
    width: 400
    height: 980
    x: 1510
    y: 50

timing:
  target_fps: 30
  fast: 100
  medium: 500
  slow: 1000

overlays:
  border:
    top_bottom_height: 50
    side_width: 50
    default_color: '#FF0000'
    default_mode: 'blink'
    blink_interval_ms: 300
    update_interval: 100
EOF
```

### 3.2 Adapt MVC Controllers (Day 4 Afternoon)

**File:** `selfdrive/ui/pyqt5/views/onroad_controller.py`

```python
#!/usr/bin/env python3
"""
Onroad Controller - Business logic for driving interface
Adapted from nagasware MVC pattern with cereal integration
"""
from PyQt5.QtCore import QObject, QTimer, pyqtSignal
from common.params import Params

class OnroadController(QObject):
    """Business logic for onroad driving view"""

    # Signals
    panel_content_changed = pyqtSignal(str, str)  # panel, content
    vehicle_state_updated = pyqtSignal(dict)

    def __init__(self, parent=None):
        super().__init__(parent)

        # Params for persistent settings
        self.params = Params()

        # Panel state
        self.panel_states = {"left": "none", "right": "none"}
        self.available_content = [
            "rear_camera_left", "rear_camera_right",
            "trip_stats", "vehicle_speed", "none"
        ]

        # Load saved panel config
        self._load_panel_config()

    def _load_panel_config(self):
        """Load panel configuration from Params"""
        left = self.params.get("PyQt5PanelLeft", encoding='utf8')
        right = self.params.get("PyQt5PanelRight", encoding='utf8')

        if left and left in self.available_content:
            self.panel_states["left"] = left
        if right and right in self.available_content:
            self.panel_states["right"] = right

    def set_panel_content(self, panel: str, content: str):
        """Set panel content and persist to Params"""
        if panel not in ["left", "right"]:
            return

        if content not in self.available_content:
            return

        # Update state
        self.panel_states[panel] = content

        # Persist to Params
        param_key = f"PyQt5Panel{panel.capitalize()}"
        self.params.put(param_key, content)

        # Emit signal
        self.panel_content_changed.emit(panel, content)

    def cycle_panel_content(self, panel: str, direction: int = 1):
        """Cycle through available content"""
        current = self.panel_states[panel]
        current_idx = self.available_content.index(current)

        # Find next valid content
        other_panel = "right" if panel == "left" else "left"
        num_types = len(self.available_content)

        for i in range(num_types):
            next_idx = (current_idx + direction * (i + 1)) % num_types
            next_content = self.available_content[next_idx]

            # Check not duplicate (unless "none")
            if next_content == "none" or self.panel_states[other_panel] != next_content:
                self.set_panel_content(panel, next_content)
                break

    def swap_panel_contents(self):
        """Swap left and right panel contents"""
        left = self.panel_states["left"]
        right = self.panel_states["right"]

        self.set_panel_content("left", right)
        self.set_panel_content("right", left)
```

### 3.3 Create Skeleton Main Window (Day 5)

**File:** `selfdrive/ui/pyqt5/main.py`

```python
#!/usr/bin/env python3
"""
nagaspilot PyQt5 UI - Main Entry Point
Based on nagasware architecture with cereal/VisionIPC integration
"""
import sys
import os
import gc
from PyQt5.QtWidgets import QApplication, QMainWindow, QStackedWidget, QVBoxLayout, QWidget
from PyQt5.QtCore import Qt, QTimer

# Configure Python GC for real-time performance
gc.set_threshold(50000, 10, 10)  # Less frequent GC
gc.disable()  # Manual GC only

# Local imports
from selfdrive.ui.pyqt5.bridge.cereal_bridge import CerealBridge
from selfdrive.ui.pyqt5.views.onroad_controller import OnroadController
from selfdrive.ui.pyqt5.widgets.overlays.border_overlay import BorderOverlay

class MainWindow(QMainWindow):
    """Main PyQt5 UI Window"""

    def __init__(self):
        super().__init__()
        self.setWindowTitle("nagaspilot PyQt5 UI")
        self.setFixedSize(1920, 1080)

        # Initialize bridges
        self.cereal_bridge = CerealBridge(update_rate_hz=30)

        # Initialize controllers
        self.onroad_controller = OnroadController()

        # Create UI
        self._setup_ui()

        # Start bridges
        self.cereal_bridge.start()

        # GC timer (manual collection when safe)
        self.gc_timer = QTimer()
        self.gc_timer.timeout.connect(self.safe_gc)
        self.gc_timer.start(10000)  # Every 10 seconds

        print("✅ PyQt5 UI initialized")

    def _setup_ui(self):
        """Setup UI structure"""
        central = QWidget()
        self.setCentralWidget(central)

        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)

        # Stacked widget for view switching
        self.stacked_widget = QStackedWidget()
        layout.addWidget(self.stacked_widget)

        # TODO: Add views in Phase 4

        # Border overlays (reused from nagasware)
        self._setup_border_overlays()

    def _setup_border_overlays(self):
        """Create border alert overlays"""
        self.border_overlays = {
            'top': BorderOverlay('top', parent=self, blink_interval_ms=300),
            'bottom': BorderOverlay('bottom', parent=self),
            'left': BorderOverlay('left', parent=self),
            'right': BorderOverlay('right', parent=self)
        }

        # Position overlays
        self.border_overlays['top'].setGeometry(0, 0, 1920, 50)
        self.border_overlays['bottom'].setGeometry(0, 1030, 1920, 50)
        self.border_overlays['left'].setGeometry(0, 0, 50, 1080)
        self.border_overlays['right'].setGeometry(1870, 0, 50, 1080)

    def safe_gc(self):
        """Manual GC when safe (car stopped)"""
        car_state = self.cereal_bridge.get_data('carState')
        if hasattr(car_state, 'vEgo') and car_state.vEgo < 0.1:
            gc.collect(0)  # Gen-0 only (fast, ~1-5ms)

    def closeEvent(self, event):
        """Cleanup on exit"""
        self.cereal_bridge.stop()
        super().closeEvent(event)


def main():
    """Application entry point"""
    # Qt environment
    os.environ['QT_QPA_PLATFORM'] = 'eglfs'  # Direct rendering (no X11)
    os.environ['QT_QPA_EGLFS_INTEGRATION'] = 'eglfs_kms'

    app = QApplication(sys.argv)
    app.setApplicationName("nagaspilot PyQt5")

    window = MainWindow()
    window.show()

    return app.exec_()


if __name__ == '__main__':
    sys.exit(main())
```

### 3.4 Test Skeleton (Day 5 Afternoon)

```bash
# Test that skeleton runs
python3 selfdrive/ui/pyqt5/main.py

# Should see window with:
# - Black background
# - Border overlays (not active yet)
# - No errors in console
# - CerealBridge printing "started @ 30 Hz"
```

### Acceptance Criteria (Phase 3):
- [ ] nagasware files copied successfully
- [ ] Skeleton window opens without errors
- [ ] CerealBridge running at 30 Hz
- [ ] Border overlays present (not triggered yet)
- [ ] Manual GC timer active
- [ ] CPU usage <10%

**Time:** 2 days (16 hours)

**Rollback:** `rm -rf selfdrive/ui/pyqt5/`

---

## Phase 4: Integration - Connect Bridges to Views (Days 6-8)

### Goal: Build functional UI with live data

### 4.1 Implement Camera Widget with VisionIPC (Day 6)

**File:** `selfdrive/ui/pyqt5/widgets/camera/vision_camera.py`

```python
#!/usr/bin/env python3
"""
VisionIPC Camera Widget - Hardware-accelerated zero-copy rendering
"""
from PyQt5.QtWidgets import QOpenGLWidget
from PyQt5.QtCore import pyqtSlot
from OpenGL.GL import *
from msgq.visionipc import VisionStreamType
from selfdrive.ui.pyqt5.bridge.visionipc_thread import VisionIpcThread
from system.ui.lib.egl import init_egl, create_egl_image, bind_egl_image_to_texture

class VisionCameraWidget(QOpenGLWidget):
    """Hardware-accelerated camera display"""

    def __init__(self, stream_type: VisionStreamType, parent=None):
        super().__init__(parent)
        self.stream_type = stream_type
        self.texture = None
        self.current_buf = None

        # Start VisionIPC thread
        self.vipc_thread = VisionIpcThread(stream_type)
        self.vipc_thread.frame_ready.connect(self.on_frame_ready)

    def initializeGL(self):
        """Initialize OpenGL resources"""
        init_egl()

        self.texture = glGenTextures(1)
        glBindTexture(GL_TEXTURE_EXTERNAL_OES, self.texture)
        glTexParameteri(GL_TEXTURE_EXTERNAL_OES, GL_TEXTURE_MIN_FILTER, GL_LINEAR)
        glTexParameteri(GL_TEXTURE_EXTERNAL_OES, GL_TEXTURE_MAG_FILTER, GL_LINEAR)

        self.vipc_thread.start()

    @pyqtSlot(int, object, int, int, int)
    def on_frame_ready(self, stream_type, buf, width, height, stride):
        """Handle new frame from VisionIPC"""
        self.current_buf = buf
        self.update()  # Trigger paintGL

    def paintGL(self):
        """Render camera frame"""
        glClearColor(0.0, 0.0, 0.0, 1.0)
        glClear(GL_COLOR_BUFFER_BIT)

        if not self.current_buf:
            return

        # Zero-copy EGL import
        egl_img = create_egl_image(
            width=self.current_buf.width,
            height=self.current_buf.height,
            stride=self.current_buf.stride,
            fd=self.current_buf.fd,
            uv_offset=self.current_buf.uv_offset
        )

        if not egl_img:
            return

        # Bind to texture (YUV→RGB in shader)
        bind_egl_image_to_texture(self.texture, egl_img)

        # Draw fullscreen quad (simplified)
        glEnable(GL_TEXTURE_EXTERNAL_OES)
        glBindTexture(GL_TEXTURE_EXTERNAL_OES, self.texture)

        glBegin(GL_QUADS)
        glTexCoord2f(0, 0); glVertex2f(-1, -1)
        glTexCoord2f(1, 0); glVertex2f(1, -1)
        glTexCoord2f(1, 1); glVertex2f(1, 1)
        glTexCoord2f(0, 1); glVertex2f(-1, 1)
        glEnd()

    def cleanup(self):
        """Cleanup resources"""
        if self.vipc_thread:
            self.vipc_thread.stop()
            self.vipc_thread.wait(1000)
        if self.texture:
            glDeleteTextures([self.texture])
```

### 4.2 Create Onroad View (Day 7)

**File:** `selfdrive/ui/pyqt5/views/onroad_view.py`

```python
#!/usr/bin/env python3
"""
Onroad View - Driving interface
Adapted from nagasware with cereal data sources
"""
from PyQt5.QtWidgets import QWidget, QVBoxLayout, QFrame
from PyQt5.QtCore import pyqtSlot
from msgq.visionipc import VisionStreamType
from selfdrive.ui.pyqt5.widgets.camera.vision_camera import VisionCameraWidget
from selfdrive.ui.pyqt5.views.onroad_controller import OnroadController

class OnroadView(QWidget):
    """Main driving view with 3-panel layout"""

    def __init__(self, parent=None):
        super().__init__(parent)

        self.controller = OnroadController()
        self.panel_widgets = {}
        self.content_widgets = {}

        self._setup_ui()
        self._connect_signals()

    def _setup_ui(self):
        """Create 3-panel layout"""
        # Left panel (400px)
        self.panel_widgets["left"] = QFrame(self)
        self.panel_widgets["left"].setGeometry(10, 50, 400, 980)

        # Center panel (1100px) - Main camera
        self.panel_widgets["center"] = QFrame(self)
        self.panel_widgets["center"].setGeometry(410, 50, 1100, 980)

        # Right panel (400px)
        self.panel_widgets["right"] = QFrame(self)
        self.panel_widgets["right"].setGeometry(1510, 50, 400, 980)

        # Setup center camera (always visible)
        self._setup_center_camera()

    def _setup_center_camera(self):
        """Setup main road camera in center"""
        camera = VisionCameraWidget(VisionStreamType.VISION_STREAM_ROAD)

        layout = QVBoxLayout(self.panel_widgets["center"])
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(camera)

        self.content_widgets["center_camera"] = camera

    def _connect_signals(self):
        """Connect controller signals"""
        self.controller.panel_content_changed.connect(self._on_panel_content_changed)

    @pyqtSlot(str, str)
    def _on_panel_content_changed(self, panel, content):
        """Handle panel content change"""
        if panel not in ["left", "right"]:
            return

        # Clear existing content
        layout = self.panel_widgets[panel].layout()
        if layout:
            while layout.count():
                item = layout.takeAt(0)
                if item.widget():
                    item.widget().deleteLater()
        else:
            layout = QVBoxLayout(self.panel_widgets[panel])
            layout.setContentsMargins(0, 0, 0, 0)

        # Create new content
        if content == "rear_camera_left":
            widget = VisionCameraWidget(VisionStreamType.VISION_STREAM_REAR_LEFT)
            layout.addWidget(widget)
        elif content == "rear_camera_right":
            widget = VisionCameraWidget(VisionStreamType.VISION_STREAM_REAR_RIGHT)
            layout.addWidget(widget)
        # TODO: Add other content types

    def cleanup(self):
        """Cleanup resources"""
        for widget in self.content_widgets.values():
            if hasattr(widget, 'cleanup'):
                widget.cleanup()
```

### 4.3 Integrate Views into Main Window (Day 8)

**Update:** `selfdrive/ui/pyqt5/main.py`

```python
# Add after imports:
from selfdrive.ui.pyqt5.views.onroad_view import OnroadView

# In __init__, replace "# TODO: Add views in Phase 4" with:
def _setup_ui(self):
    # ... existing code ...

    # Create views
    self.onroad_view = OnroadView()
    self.stacked_widget.addWidget(self.onroad_view)

    # Set default view
    self.stacked_widget.setCurrentWidget(self.onroad_view)

    # ... border overlays ...
```

### 4.4 Test Integration (Day 8 Afternoon)

```bash
# Run PyQt5 UI
python3 selfdrive/ui/pyqt5/main.py

# Should see:
# - Main road camera in center (live)
# - Left/right panels (empty by default)
# - No errors, no memory leaks

# Test panel cycling (press left panel → swipe left/right)
# Should cycle through: none → rear_camera_left → rear_camera_right → none
```

### Acceptance Criteria (Phase 4):
- [ ] Main road camera displays at 20 FPS
- [ ] Panel switching works (left/right)
- [ ] Rear cameras display when selected
- [ ] CPU usage <20%
- [ ] No memory leaks after 10 minutes
- [ ] Frame latency <50ms

**Time:** 3 days (24 hours)

**Rollback:** `git checkout selfdrive/ui/pyqt5/main.py selfdrive/ui/pyqt5/views/`

---

## Phase 5: Parallel Testing - Both UIs Running (Days 9-10)

### Goal: Validate PyQt5 UI matches C++ UI functionality

### 5.1 Enable PyQt5 in Process Config (Day 9)

**File:** `system/manager/process_config.py`

```python
# Add PyQt5 UI process (parallel with C++ UI)
procs = [
  # C++ UI (keep enabled)
  NativeProcess("ui", "selfdrive/ui", ["./ui"], always_run, watchdog_max_dt=5),

  # PyQt5 UI (NEW - runs in parallel for testing)
  PythonProcess("pyqt5_ui", "selfdrive.ui.pyqt5.main", always_run,
                enabled=True,  # Enable for parallel testing
                watchdog_max_dt=2,  # Stricter timeout
                sigkill=True),

  # Raylib UI (disabled)
  # PythonProcess("raylib_ui", ..., enabled=False),  # REMOVED
]
```

**Test:**
```bash
# Restart manager
sudo systemctl restart comma

# Verify both UIs running
ps aux | grep "./ui"        # C++ UI
ps aux | grep "pyqt5"       # PyQt5 UI

# Check logs
journalctl -u comma -f | grep -E "ui|pyqt5"
```

### 5.2 Parity Testing (Day 9-10)

**Create Test Checklist:**

```bash
# File: selfdrive/ui/pyqt5/PARITY_TEST.md

## UI Parity Test Checklist

### Camera Display
- [ ] Main road camera displays at 20 FPS (both UIs)
- [ ] Wide road camera available (if supported)
- [ ] Rear cameras display when selected
- [ ] No tearing or artifacts
- [ ] Frame latency <50ms (measure with timestamp)

### Data Display
- [ ] Speed matches between UIs (within 0.1 m/s)
- [ ] Model overlay matches (lane lines, path)
- [ ] Lead car indicator matches
- [ ] Alert messages match

### Performance
- [ ] PyQt5 CPU: <20% (target), <25% (acceptable)
- [ ] PyQt5 Memory: <110 MB (target), <130 MB (acceptable)
- [ ] PyQt5 Thermal: <70°C sustained
- [ ] Frame drops: <1% over 30 minutes

### Stability
- [ ] No crashes after 1 hour driving
- [ ] No memory leaks (RSS stable over time)
- [ ] Recovers from camera disconnect
- [ ] Handles rapid state changes (engage/disengage)

### Feature Parity
- [ ] Panel switching works (left/right)
- [ ] Border alerts trigger correctly
- [ ] Settings accessible (offroad mode)
- [ ] Gesture controls work
```

**Run Tests:**
```bash
# Performance monitoring script
cat > /tmp/monitor_pyqt5.sh << 'EOF'
#!/bin/bash
while true; do
    PID=$(pgrep -f "pyqt5_ui")
    if [ -n "$PID" ]; then
        CPU=$(ps -p $PID -o %cpu= | tr -d ' ')
        MEM=$(ps -p $PID -o rss= | awk '{print $1/1024}')
        TEMP=$(cat /sys/class/thermal/thermal_zone0/temp | awk '{print $1/1000}')
        echo "$(date +%H:%M:%S) CPU: ${CPU}% MEM: ${MEM}MB TEMP: ${TEMP}°C"
    fi
    sleep 5
done
EOF

chmod +x /tmp/monitor_pyqt5.sh
/tmp/monitor_pyqt5.sh
```

### Acceptance Criteria (Phase 5):
- [ ] All parity tests pass ✅
- [ ] PyQt5 performance within targets
- [ ] No stability issues found
- [ ] User feedback positive (if testing with driver)

**Time:** 2 days (16 hours)

**Rollback:** Set `enabled=False` in process_config.py

---

## Phase 6: Cutover - Disable C++ UI (Day 11)

### Goal: Switch to PyQt5 as primary UI

### 6.1 Disable C++ UI (Day 11 Morning)

**File:** `system/manager/process_config.py`

```python
procs = [
  # C++ UI (DISABLED - migrated to PyQt5)
  NativeProcess("ui", "selfdrive/ui", ["./ui"], always_run,
                enabled=False,  # ← Change to False
                watchdog_max_dt=5),

  # PyQt5 UI (PRIMARY)
  PythonProcess("pyqt5_ui", "selfdrive.ui.pyqt5.main", always_run,
                enabled=True,
                watchdog_max_dt=2,
                sigkill=True),
]
```

### 6.2 Validate System (Day 11)

```bash
# Restart manager
sudo systemctl restart comma

# Verify only PyQt5 running
ps aux | grep "./ui"        # Should be empty
ps aux | grep "pyqt5"       # Should show process

# Drive test
# - Engage openpilot
# - Drive for 30 minutes minimum
# - Monitor for issues

# Check logs
journalctl -u comma --since "10 minutes ago" | grep -i error
```

### 6.3 Rollback Procedure (If Issues Found)

```bash
# Emergency rollback (if PyQt5 has critical issues)
cd /home/vcar/nagaspilot
git checkout system/manager/process_config.py  # Re-enable C++ UI
sudo systemctl restart comma

# Wait for C++ UI to start
sleep 5
ps aux | grep "./ui"  # Verify C++ UI running
```

### Acceptance Criteria (Phase 6):
- [ ] PyQt5 UI runs as sole UI
- [ ] No functionality regressions
- [ ] Driving test successful (30+ minutes)
- [ ] Manager logs clean (no errors)
- [ ] Emergency rollback tested and works

**Time:** 1 day (8 hours)

**Rollback:** Re-enable C++ UI in process_config.py

---

## Phase 7: Optimization - RK3588 Hardware (Days 12-15)

### Goal: Achieve final performance targets with hardware acceleration

### 7.1 Integrate RGA for Rear Cameras (Day 12)

**File:** `selfdrive/ui/pyqt5/widgets/camera/rga_camera.py`

```python
from selfdrive.camerad.rga_resize import get_rga
from selfdrive.ui.pyqt5.widgets.camera.vision_camera import VisionCameraWidget

class RGAAcceleratedCamera(VisionCameraWidget):
    """RK3588-optimized camera with hardware resize"""

    def __init__(self, stream_type):
        super().__init__(stream_type)
        self.rga = get_rga()
        print(f"RGA available: {self.rga.available if self.rga else False}")

    def on_frame_ready(self, stream_type, buf, width, height, stride):
        """Process frame with RGA hardware acceleration"""
        if self.rga and self.rga.available:
            # TODO: Use RGA for resize/rotation
            pass
        super().on_frame_ready(stream_type, buf, width, height, stride)
```

### 7.2 Model Overlay Renderer (Day 13)

**File:** `selfdrive/ui/pyqt5/widgets/model_renderer.py`

```python
from PyQt5.QtWidgets import QWidget
from PyQt5.QtCore import pyqtSlot
from PyQt5.QtGui import QPainter, QColor, QPen, QPolygonF, QPointF
import numpy as np

class ModelRenderer(QWidget):
    """Lane lines, path, lead car visualization"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WA_TranslucentBackground)

        self.model = None
        self.calibration = None
        self.lane_polygons = []

    @pyqtSlot(object)
    def on_model_updated(self, model):
        self.model = model
        self._update_geometry()
        self.update()

    @pyqtSlot(object)
    def on_calibration_updated(self, calib):
        self.calibration = calib
        self._update_geometry()

    def _update_geometry(self):
        """Project 3D model to 2D screen"""
        if not self.model or not self.calibration:
            return

        # TODO: Implement 3D→2D projection
        # Reference: selfdrive/ui/qt/model.cc

    def paintEvent(self, event):
        """Render model overlays"""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        # Draw lane lines
        lane_pen = QPen(QColor(0, 255, 0, 180), 3)
        painter.setPen(lane_pen)
        for polygon in self.lane_polygons:
            painter.drawPolyline(polygon)
```

### 7.3 Performance Profiling (Day 14)

```bash
# Profile CPU hotspots
python3 -m cProfile -o /tmp/pyqt5_profile.stats selfdrive/ui/pyqt5/main.py

# Analyze results
python3 << EOF
import pstats
stats = pstats.Stats('/tmp/pyqt5_profile.stats')
stats.sort_stats('cumulative')
stats.print_stats(30)
EOF

# Monitor thermals
watch -n 1 'cat /sys/class/thermal/thermal_zone*/temp'

# Memory leak detection
python3 -m tracemalloc selfdrive/ui/pyqt5/main.py
```

### 7.4 Final Tuning (Day 15)

**Targets:**
- CPU: <15% @ 30 Hz
- Memory: <110 MB
- Thermal: <70°C sustained
- Frame drops: <0.5%

**Tune if needed:**
```python
# Reduce update rate if CPU high
CerealBridge(update_rate_hz=20)  # 30Hz → 20Hz

# Increase GC interval if GC pauses detected
self.gc_timer.start(15000)  # 10s → 15s

# Disable expensive overlays if thermal throttling
if thermal > 75:
    self.model_renderer.setVisible(False)
```

### Acceptance Criteria (Phase 7):
- [ ] CPU usage: ≤15% average, ≤20% peak
- [ ] Memory: ≤110 MB stable
- [ ] Thermal: ≤70°C sustained driving
- [ ] Frame rate: 30 Hz sustained, <0.5% drops
- [ ] Model overlay renders correctly
- [ ] RGA acceleration working (if applicable)

**Time:** 4 days (32 hours)

---

## Post-Migration: Documentation & Cleanup (Day 16+)

### Final Steps:

**1. Update Documentation:**
```bash
# Create migration completion document
cat > porting/MIGRATION_COMPLETE.md << 'EOF'
# PyQt5 UI Migration Complete

**Date:** $(date)
**Status:** ✅ Production Ready

## Changes Made:
- Removed: Python Raylib UI (archived)
- Added: PyQt5 UI based on nagasware
- Disabled: C++ Qt UI (kept as fallback)

## Performance Achieved:
- CPU: X% average @ 30 Hz
- Memory: X MB stable
- Thermal: X°C sustained

## Rollback Procedure:
See ui_migration_plan.md Phase 6.3
EOF
```

**2. Git Commit:**
```bash
git add -A
git commit -m "feat: PyQt5 UI migration complete

- Based on nagasware architecture
- Cereal/VisionIPC bridges implemented
- RK3588 hardware acceleration
- C++ UI archived for fallback

Performance: XX% CPU, XXX MB RAM @ 30 Hz
Testing: XX hours drive time, no issues"
```

**3. Tag Release:**
```bash
git tag pyqt5-ui-v1.0.0
git push origin think/N1 --tags
```

---

## Risk Mitigation & Rollback

### At Any Phase:

**Emergency Rollback:**
```bash
# Re-enable C++ UI immediately
cd /home/vcar/nagaspilot
git checkout system/manager/process_config.py
sudo systemctl restart comma

# Verify C++ UI running
ps aux | grep "./ui" | grep -v grep
```

**Selective Rollback:**
```bash
# Keep PyQt5 code but disable it
# Edit process_config.py: enabled=False for pyqt5_ui
# Keep all code for future debugging
```

### Known Issues & Solutions:

| Issue | Solution |
|-------|----------|
| High CPU usage | Reduce update rate to 20 Hz |
| Memory leaks | Check EGL image cleanup |
| Frame drops | Disable model overlay temporarily |
| Thermal throttling | Enter degraded mode |
| Black screen | Check VisionIPC connection |
| No cereal data | Verify msgq services running |

---

## Success Metrics

### Must-Have (P0):
- [ ] PyQt5 UI functional for driving
- [ ] Camera displays work (main + rear)
- [ ] No crashes during 1 hour drive
- [ ] CPU <25%, Memory <130 MB

### Should-Have (P1):
- [ ] Model overlay renders correctly
- [ ] Panel switching works smoothly
- [ ] Border alerts trigger correctly
- [ ] Performance targets met (CPU <15%)

### Nice-to-Have (P2):
- [ ] RK3588 RGA acceleration
- [ ] Advanced gesture controls
- [ ] Custom themes
- [ ] Navigation integration

---

## Timeline Summary

| Phase | Duration | Effort | Rollback Risk |
|-------|----------|--------|---------------|
| Phase 0: Pre-checks | 2 hours | 0.25d | None |
| Phase 1: Cleanup | 3 hours | 0.5d | Low |
| Phase 2: Bridges | 2 days | 2d | Low |
| Phase 3: Skeleton | 2 days | 2d | Low |
| Phase 4: Integration | 3 days | 3d | Medium |
| Phase 5: Testing | 2 days | 2d | Medium |
| Phase 6: Cutover | 1 day | 1d | High |
| Phase 7: Optimization | 4 days | 4d | Low |
| **Total** | **15 days** | **~120 hours** | |

**Buffer:** +3 days for unexpected issues = **18 days total**

---

## Validation Checklist (Before Production)

**Technical:**
- [ ] All acceptance criteria met
- [ ] Performance targets achieved
- [ ] No memory leaks (24 hour test)
- [ ] Thermal stability validated
- [ ] Rollback procedure tested

**Functional:**
- [ ] All C++ UI features replicated
- [ ] Camera displays work
- [ ] Model overlay accurate
- [ ] Alerts functional
- [ ] Settings accessible

**Safety:**
- [ ] Failsafe to C++ UI works
- [ ] Manager watchdog configured
- [ ] Emergency rollback tested
- [ ] No control system impact

---

**Document Status:** ✅ Complete - Ready for Phase 0

**Next Action:** Run Phase 0 pre-migration checklist