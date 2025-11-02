# nagasware → EnhancedOpenpilot PyQt5 Integration Guide

**Purpose:** Reuse nagasware PyQt5 components in EnhancedOpenpilot with minimal modifications

**Portability:** 60% Direct | 30% Adaptable | 10% Build from Scratch

---

## Component Reusability Matrix

| Component | Status | Files | Effort | Priority |
|-----------|--------|-------|--------|----------|
| **BorderOverlay** | ✅ Copy-paste | `border_overlay.py` | 0.5d | P0 |
| **MVC Pattern** | ✅ Adopt | `onroad_view.py` controller | 1d | P0 |
| **Panel System** | ⚠️ Adapt | `onroad_view.py` layout | 2d | P1 |
| **YAML Config** | ✅ Copy-paste | Config system | 0.5d | P2 |
| **CameraWidget** | ❌ Rebuild | Hardware path needed | 3d | P0 |
| **Data Bridge** | ❌ Rebuild | Cereal integration | 2d | P0 |

---

## Part 1: Direct Ports (Copy-Paste Ready)

### 1.1 BorderOverlay System

**Source:** `/home/vcar/nagasware/pyqt5/src/ui/components/onroad/border_overlay.py`

**Destination:** `/home/vcar/eop/selfdrive/ui/pyqt5/widgets/overlays/border_overlay.py`

**Modifications:** NONE - Works as-is

```python
# Usage in EnhancedOpenpilot (identical to nagasware):
from selfdrive.ui.pyqt5.widgets.overlays.border_overlay import BorderOverlay

class MainWindow(QMainWindow):
    def __init__(self):
        self.border_overlays = {
            'top': BorderOverlay('top', parent=self,
                               blink_interval_ms=300,
                               color_theme='#FF0000',
                               mode='blink'),
            'bottom': BorderOverlay('bottom', parent=self),
            'left': BorderOverlay('left', parent=self),
            'right': BorderOverlay('right', parent=self)
        }

    def on_collision_warning(self):
        # Enable top border on forward collision
        self.border_overlays['top'].set_enabled(True)
```

**Dependencies:** Pure PyQt5, no external deps

---

### 1.2 MVC Controller Pattern

**Source:** `/home/vcar/nagasware/pyqt5/src/ui/views/onroad_view.py:39-235`

**Key Pattern:**
```python
class OnroadController(QObject):
    """Business logic separated from UI"""

    # Signals for view updates
    panel_content_changed = pyqtSignal(str, str)
    blinker_state_changed = pyqtSignal(bool, bool)
    vehicle_state_updated = pyqtSignal(dict)

    def __init__(self):
        self.panel_states = {"left": "none", "right": "none"}

    def set_panel_content(self, panel: str, content_type: str):
        """Pure business logic - no UI code"""
        self.panel_states[panel] = content_type
        self.panel_content_changed.emit(panel, content_type)

class OnroadView(QWidget):
    """UI rendering - no business logic"""

    def __init__(self):
        self.controller = OnroadController(self)
        self.controller.panel_content_changed.connect(
            self._update_panel_content
        )
```

**Adaptation for EnhancedOpenpilot:**
```python
class OnroadController(QObject):
    # Add EnhancedOpenpilot-specific signals
    model_updated = pyqtSignal(object)  # modelV2 data
    car_state_updated = pyqtSignal(object)  # carState

    def __init__(self):
        super().__init__()

        # Replace nagasware's file bridge with cereal
        from selfdrive.ui.pyqt5.bridge.cereal_bridge import CerealBridge
        self.cereal = CerealBridge()
        self.cereal.model_updated.connect(self.model_updated.emit)
        self.cereal.car_state_updated.connect(self.car_state_updated.emit)

        # Keep nagasware's panel management
        self.panel_states = {"left": "none", "right": "none"}
```

---

### 1.3 YAML Configuration System

**Source:** `/home/vcar/nagasware/pyqt5/shared/config/config_manager.py`

**Pattern:**
```python
from shared.config.simple_config import get_config_manager

config = get_config_manager()
width = config.get('display.width', 1600)
panel_left = config.get('onroad.panels.left', 'none')
```

**Integration with EnhancedOpenpilot Params:**
```python
# UI-specific config → YAML (static, structured)
config = get_config_manager()
display_layout = config.get('display')

# Runtime vehicle params → Params (dynamic)
from common.params import Params
params = Params()
is_engaged = params.get_bool('Engaged')
cruise_speed = params.get_int('LongitudinalPersonality')
```

**Why both?**
- YAML: UI layouts, theme config (version controlled)
- Params: Runtime vehicle state (persisted in /data/params)

---

## Part 2: Adaptable Components

### 2.1 Panel Layout System

**nagasware Pattern:**
```python
display_config = {
    "panels": {
        "left": {"width": 400, "x": 100, "y": 50},
        "center": {"width": 600, "x": 500, "y": 50},
        "right": {"width": 400, "x": 1100, "y": 50}
    }
}

# Create panels
self.panel_widgets["left"] = QFrame(self)
self.panel_widgets["left"].setFixedSize(400, 500)
self.panel_widgets["left"].move(100, 50)
```

**EnhancedOpenpilot Needs:**
- Flexible resolution (1080x1920 portrait, 1920x1080 landscape)
- Model overlay must cover full camera view
- Panels should be overlays, not containers

**Unified Approach:**
```python
class AdaptiveLayoutManager:
    def __init__(self, screen_size):
        self.width = screen_size.width()
        self.height = screen_size.height()

    def get_layout_mode(self):
        """Detect optimal layout for screen"""
        if self.width >= 1600:
            return "three_panel"  # nagasware style
        elif self.height > self.width:
            return "portrait_fullscreen"  # Phone style
        else:
            return "landscape_fullscreen"  # Tablet style

    def get_panel_geometry(self, panel_name):
        mode = self.get_layout_mode()

        if mode == "three_panel":
            # nagasware layout
            return {"left": {"x": 100, "width": 400}, ...}
        elif mode == "portrait_fullscreen":
            # Side panels collapse to 80px wide strips
            return {"left": {"x": 0, "width": 80}, ...}
        else:
            # Traditional comma style
            return {"center": {"x": 0, "width": self.width}}
```

---

### 2.2 Data Bridge Architecture

**nagasware:** SharedFolderBridge (JSON files)
```python
class PyQt5SharedInterface:
    def get_unified_data(self) -> Dict[str, Any]:
        data = self.bridge.read_current_data('unified_status.json')
        return data
```

**EnhancedOpenpilot:** CerealBridge (msgq)
```python
class CerealBridge(QObject):
    """Cereal msgq → Qt signals (API compatible with nagasware)"""

    model_updated = pyqtSignal(object)
    car_state_updated = pyqtSignal(object)

    def __init__(self):
        from cereal import messaging
        self.sm = messaging.SubMaster([
            'modelV2', 'carState', 'controlsState',
            'liveCalibration', 'radarState', 'deviceState'
        ])

        self.timer = QTimer()
        self.timer.timeout.connect(self.update)
        self.timer.start(33)  # 30 Hz

    def update(self):
        """Poll cereal messages (non-blocking)"""
        self.sm.update(0)

        if self.sm.updated['modelV2']:
            # Pass capnp object directly (zero-copy)
            self.model_updated.emit(self.sm['modelV2'])

        if self.sm.updated['carState']:
            self.car_state_updated.emit(self.sm['carState'])

    def get_unified_data(self) -> Dict[str, Any]:
        """Compatibility API for nagasware code"""
        return {
            'model': self.sm['modelV2'],
            'car': self.sm['carState'],
            'controls': self.sm['controlsState']
        }
```

**Key Differences:**
| Aspect | nagasware | EnhancedOpenpilot CerealBridge |
|--------|-----------|-------------------------|
| **Latency** | 5-10ms (file I/O) | <1ms (shared memory) |
| **Data format** | JSON dicts | Capnp objects (zero-copy) |
| **Update model** | File mtime polling | Frame counters |
| **Threading** | Main thread reads | QTimer in main thread |

---

## Part 3: Build from Scratch

### 3.1 VisionIPC Camera Widget

**nagasware Pattern:**
```python
class CameraStreamOverlay(QWidget):
    def _load_static_image(self, image_path):
        pixmap = QPixmap(image_path)
        self.stream_display.setPixmap(pixmap)
```

**EnhancedOpenpilot Requirements:**
- VisionIPC zero-copy buffers
- EGL image binding
- Hardware YUV→RGB conversion

**New Implementation:**
```python
from PyQt5.QtWidgets import QOpenGLWidget
from msgq.visionipc import VisionIpcClient, VisionStreamType
from system.ui.lib.egl import init_egl, create_egl_image, bind_egl_image_to_texture

class VisionCameraWidget(QOpenGLWidget):
    """Hardware-accelerated camera display"""

    def __init__(self, stream_type: VisionStreamType):
        super().__init__()
        self.stream_type = stream_type
        self.texture = None
        self.vipc = None

    def initializeGL(self):
        # Initialize EGL
        init_egl()

        # Create texture for GL_TEXTURE_EXTERNAL_OES
        self.texture = glGenTextures(1)
        glBindTexture(GL_TEXTURE_EXTERNAL_OES, self.texture)

        # Connect to VisionIPC
        proc = "camerad" if self.stream_type == VISION_STREAM_ROAD else "rearcamerad"
        self.vipc = VisionIpcClient(proc, self.stream_type, conflate=True)
        self.vipc.connect(False)

    def paintGL(self):
        # Get latest frame (non-blocking)
        buf = self.vipc.recv(timeout_ms=0)
        if not buf:
            return

        # Zero-copy EGL import
        egl_img = create_egl_image(
            width=buf.width,
            height=buf.height,
            stride=buf.stride,
            fd=buf.fd,
            uv_offset=buf.uv_offset
        )

        # Bind to texture (YUV→RGB in shader)
        bind_egl_image_to_texture(self.texture, egl_img)

        # Draw textured quad
        self.draw_fullscreen_quad()
```

**Migration Path:**
1. Keep nagasware's widget lifecycle (startStream/stopStream)
2. Replace QPixmap rendering with OpenGL
3. Add RGA integration for RK3588 (see section 3.2)

---

### 3.2 RK3588 Hardware Acceleration

**Not in nagasware - Must add for EnhancedOpenpilot**

```python
from selfdrive.camerad.rga_resize import get_rga

class RGAAcceleratedCameraWidget(VisionCameraWidget):
    """RK3588-optimized camera widget"""

    def __init__(self, stream_type):
        super().__init__(stream_type)
        self.rga = get_rga()

    def process_frame(self, frame_bgr):
        """Hardware-accelerated transform"""
        if self.rga.available:
            # RGA resize: <2% CPU vs 7-8% software
            resized = self.rga.resize(frame_bgr, 640, 360)
            return resized
        else:
            # Fallback to software
            import cv2
            return cv2.resize(frame_bgr, (640, 360))
```

**Critical for rear cameras:**
- Side cameras: 1280x720 → 640x360 (15 FPS)
- Software: 7-8% CPU per camera = 14-16% total
- RGA: <2% CPU per camera = <4% total
- **Savings: 10-12% CPU**

---

### 3.3 Model Overlay Renderer

**Not in nagasware - Must port from EnhancedOpenpilot C++**

```python
class ModelRenderer(QWidget):
    """Lane lines, path, lead car visualization"""

    def __init__(self):
        super().__init__()
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WA_TranslucentBackground)

        self.model = None
        self.calibration = None

    def on_model_updated(self, model_msg):
        """Handle modelV2 cereal message"""
        self.model = model_msg
        self._update_geometry()
        self.update()

    def on_calibration_updated(self, calib_msg):
        """Handle liveCalibration message"""
        self.calibration = calib_msg
        self._update_geometry()

    def _update_geometry(self):
        """Project 3D model points to 2D screen coords"""
        if not self.model or not self.calibration:
            return

        # Get extrinsic matrix from calibration
        calib_matrix = np.array(self.calibration.extrinsicMatrix).reshape(3, 4)

        # Project lane lines
        self.lane_polygons = []
        for lane in self.model.laneLines:
            points_3d = [(p.x, p.y, p.z) for p in lane.points]
            points_2d = self._project_points(points_3d, calib_matrix)

            polygon = QPolygonF([QPointF(x, y) for x, y in points_2d])
            self.lane_polygons.append(polygon)

    def _project_points(self, points_3d, calib_matrix):
        """3D → 2D projection with calibration"""
        # Convert to homogeneous coords
        points_homo = np.array([[x, y, z, 1] for x, y, z in points_3d])

        # Apply camera matrix
        projected = calib_matrix @ points_homo.T

        # Perspective divide
        projected = projected[:2, :] / projected[2, :]

        # Convert to screen coords (with FOV scaling)
        screen_x = projected[0, :] * self.width() / 2 + self.width() / 2
        screen_y = projected[1, :] * self.height() / 2 + self.height() / 2

        return list(zip(screen_x, screen_y))

    def paintEvent(self, event):
        """Render model overlays"""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        # Draw lane lines
        lane_pen = QPen(QColor(0, 255, 0, 180), 3)
        painter.setPen(lane_pen)
        for polygon in self.lane_polygons:
            painter.drawPolyline(polygon)

        # Draw path (planned trajectory)
        if self.path_polygon:
            path_pen = QPen(QColor(255, 255, 0, 200), 5)
            painter.setPen(path_pen)
            painter.drawPolyline(self.path_polygon)
```

**Integration with nagasware layout:**
```python
class OnroadView(BasePage):
    def _setup_center_panel(self):
        """Center panel with camera + model overlay"""
        # Camera widget (bottom layer)
        self.camera_widget = VisionCameraWidget(VISION_STREAM_ROAD)

        # Model overlay (top layer, transparent)
        self.model_renderer = ModelRenderer()

        # Stack them
        layout = QVBoxLayout()
        layout.setStackingMode(QStackedLayout.StackAll)
        layout.addWidget(self.camera_widget)
        layout.addWidget(self.model_renderer)

        self.panel_widgets["center"].setLayout(layout)
```

---

## Part 4: Integration Strategy

### Phase 1: Foundation (Week 1)
**Copy nagasware structure:**
```bash
cp -r nagasware/pyqt5/src/ui/components/onroad/border_overlay.py \
      EnhancedOpenpilot/selfdrive/ui/pyqt5/widgets/overlays/

cp nagasware/pyqt5/shared/config/* \
   EnhancedOpenpilot/selfdrive/ui/pyqt5/config/
```

**Create bridges:**
```bash
# New files to create:
selfdrive/ui/pyqt5/bridge/cereal_bridge.py    # Cereal → Qt signals
selfdrive/ui/pyqt5/bridge/visionipc_thread.py # VisionIPC background thread
```

**Test:**
```python
# Minimal POC
app = QApplication([])

bridge = CerealBridge()
bridge.model_updated.connect(lambda m: print(f"Model: {m.frameId}"))
bridge.car_state_updated.connect(lambda c: print(f"Speed: {c.vEgo}"))

app.exec_()
```

---

### Phase 2: Views (Week 2)
**Adapt nagasware MVC:**
```python
# Inherit from nagasware controller
from nagasware.pyqt5.src.ui.views.onroad_view import OnroadController

class EnhancedOpenpilotOnroadController(OnroadController):
    def __init__(self):
        super().__init__()

        # Add cereal integration
        self.cereal = CerealBridge()
        self.cereal.model_updated.connect(self._on_model_updated)
        self.cereal.car_state_updated.connect(self._on_car_state_updated)

    def _on_model_updated(self, model):
        # Forward to model renderer
        self.model_updated.emit(model)

    def _on_car_state_updated(self, car_state):
        # Update vehicle state (already in nagasware base)
        self.current_vehicle_state['speed'] = car_state.vEgo
        self.vehicle_state_updated.emit(self.current_vehicle_state)
```

**Test:**
- Panel cycling (reuse nagasware logic)
- Blinker-triggered camera overlays (reuse nagasware)
- Add model overlay rendering (new)

---

### Phase 3: Hardware Optimization (Week 3)
**Add RK3588 paths:**
```python
class HardwareOptimizedCameraWidget(VisionCameraWidget):
    def __init__(self, stream_type, use_rga=True):
        super().__init__(stream_type)

        if use_rga:
            from selfdrive.camerad.rga_resize import get_rga
            self.rga = get_rga()
        else:
            self.rga = None
```

**Performance targets:**
- CPU: <15% @ 30 Hz (vs nagasware's 25% w/ files)
- Memory: <110 MB (vs nagasware's 90 MB + cereal overhead)
- Thermal: <70°C sustained

---

### Phase 4: Production Hardening (Week 4)
**Add missing features:**
1. GC management (not in nagasware)
2. Performance monitoring (thermal, CPU)
3. Degraded mode (frame drop recovery)
4. Watchdog integration (manager process)

```python
import gc
gc.disable()  # No automatic GC

class MainWindow(QMainWindow):
    def __init__(self):
        # Manual GC when safe
        self.gc_timer = QTimer()
        self.gc_timer.timeout.connect(self.safe_gc)
        self.gc_timer.start(10000)  # Every 10s

    def safe_gc(self):
        # Only GC when stopped
        if self.car_state.vEgo < 0.1:
            gc.collect(0)  # Gen-0 only (fast)
```

---

## Part 5: Critical Warnings

### ❌ Don't Do This

**1. Use nagasware's file bridge directly**
```python
# BAD - 5-10ms latency, can't do 30 Hz
from nagasware import SharedFolderBridge
bridge = SharedFolderBridge()
```

**2. Use QPixmap for camera rendering**
```python
# BAD - 15-20% CPU for YUV→RGB
pixmap = QPixmap.fromImage(QImage(frame_data, ...))
```

**3. Convert cereal messages to dicts**
```python
# BAD - 20KB copy per message
model_dict = sm['modelV2'].to_dict()
```

### ✅ Do This Instead

**1. Use CerealBridge adapter**
```python
# GOOD - <1ms latency, zero-copy
bridge = CerealBridge()
bridge.model_updated.connect(self.on_model_updated)
```

**2. Use OpenGL textures**
```python
# GOOD - 0% CPU (GPU converts YUV→RGB)
egl_img = create_egl_image(buf.fd, ...)
bind_egl_image_to_texture(tex, egl_img)
```

**3. Use capnp objects directly**
```python
# GOOD - zero-copy field access
position_y = model.position.y
lane_points = model.laneLines[0].points
```

---

## Summary: What to Copy from nagasware

### ✅ Direct Ports (60%)
- BorderOverlay system (production-ready)
- MVC controller pattern (cleaner than EnhancedOpenpilot)
- Panel management logic (better UX)
- YAML config system (structured UI config)
- Gesture handling (swipe, hold)
- Top/Bottom overlays (status bars)

### ⚠️ Adapt (30%)
- Panel layout (merge with EnhancedOpenpilot needs)
- Data bridge API (keep interface, replace impl)
- Camera widget lifecycle (keep structure, rebuild rendering)

### ❌ Build New (10%)
- VisionIPC integration (zero-copy buffers)
- Model overlay renderer (lane lines, path)
- RK3588 RGA integration (hardware resize)
- GC management (real-time constraints)

**Total Integration Effort:** 2-3 weeks to production-ready UI

---

**Next Steps:**
1. Copy BorderOverlay → Test in EnhancedOpenpilot
2. Create CerealBridge → Validate 30 Hz updates
3. Build VisionCameraWidget → Verify zero-copy works
4. Port MVC pattern → Merge nagasware + EnhancedOpenpilot logic
5. Add RK3588 optimizations → Hit <15% CPU target
