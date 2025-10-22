# PyQt5 Architecture for nagaspilot

**Concise Reference:** Single-page architecture diagram and design principles

**Target:** RK3588 CPU Core 3 (GUI + Navigation @ 64% peak)

**Last Updated:** 2025-09-30

---

## System Context

```
┌─────────────────────────────────────────────────────────────────────┐
│                    RK3588 SYSTEM ARCHITECTURE                       │
│                   (4 CPU Cores + 3 NPU Cores)                       │
└─────────────────────────────────────────────────────────────────────┘

CPU Core 0: Legacy ADAS (70%)      CPU Core 1: Camera Pipeline (85%)
    • controlsd, plannerd               • stereod, sided
    • modelV2 → trajectory              • NPU 1+2 → depth/objects

CPU Core 2: Fusion (88% RT)        CPU Core 3: GUI + Nav (64% peak) ◄── PyQt5
    • fusiond @ 20Hz                    • PyQt5 UI @ 15Hz (15%)
    • Occupancy grid fusion             • Mapbox/Valhalla (49% peak)
    • Trajectory validation             • Controllable GC

┌─────────────────────────────────────────────────────────────────────┐
│                 PYQT5 UI ARCHITECTURE (CPU Core 3)                  │
└─────────────────────────────────────────────────────────────────────┘

         Backend (UNCHANGED)           PyQt5 Frontend (NEW)
              ↓                               ↓
    ┌──────────────────────┐      ┌──────────────────────────┐
    │ cereal msgq          │      │  Main Window             │
    │ ─────────────        │      │  ────────────            │
    │ • modelV2            │──┐   │                          │
    │ • carState           │  │   │  ┌───────────────────┐   │
    │ • controlsState      │  │   │  │  Top Overlay      │   │
    │ • fusionTrajectory   │  │   │  │  (ADAS Icons)     │   │
    │ • (13+ topics)       │  │   │  └───────────────────┘   │
    │                      │  │   │  ┌───────────────────┐   │
    │ VisionIPC            │  │   │  │  Content Area     │   │
    │ ─────────            │  └──►│  │  ──────────────   │   │
    │ • ROAD camera        │      │  │  OffRoad/Onroad   │   │
    │ • WIDE_ROAD          │      │  │  (Stacked Views)  │   │
    │ • DRIVER monitor     │      │  └───────────────────┘   │
    │ • REAR_LEFT/RIGHT    │      │  ┌───────────────────┐   │
    └──────────────────────┘      │  │  Bottom Overlay   │   │
                                  │  │  (Version/Info)   │   │
         RK3588 Hardware          │  └───────────────────┘   │
              ↓                   │                          │
    ┌──────────────────────┐      │  Border Overlays         │
    │ RGA (2D Engine)      │      │  (Collision Alerts)      │
    │ • Resize @ 200 MP/s  │──────┼─────────────────────────►│
    │ • <2% CPU per stream │      │                          │
    │                      │      └──────────────────────────┘
    │ Mali-G610 GPU        │
    │ • EGL zero-copy      │
    │ • YUV→RGB shader     │──────► Camera Widgets (OpenGL)
    │ • 0% CPU conversion  │
    └──────────────────────┘
```

---

## Architecture Layers

### Layer 1: Backend Communication (Bridge)

**Purpose:** Translate cereal/VisionIPC → Qt signals

```python
CerealBridge (QObject)
    ├── SubMaster(13+ topics)
    ├── QTimer @ 30Hz
    └── pyqtSignal emissions
        ├── model_updated
        ├── car_state_updated
        ├── controls_updated
        └── fusion_updated

VisionIpcThread (QThread)
    ├── VisionIpcClient(conflate=True)
    ├── recv() in background
    └── frame_ready signal
```

**Key Pattern:** Non-blocking polling, Qt signals for thread safety

---

### Layer 2: Views (MVC Pattern)

```
MainWindow (QMainWindow)
    ├── Top/Bottom Overlays (Status bars)
    ├── QStackedWidget
    │   ├── OffRoadView (Settings)
    │   │   ├── Device settings
    │   │   ├── Network config
    │   │   └── Feature toggles
    │   │
    │   └── OnroadView (Driving HUD)
    │       ├── Camera panels (3-panel layout)
    │       ├── Model overlay (lanes/path)
    │       └── HUD (speed/cruise/lead)
    │
    └── Border Overlays (4 sides, blink alerts)
```

**Switching Logic:**
- `vEgo > 0.5` → OnroadView
- `vEgo < 0.1` → OffRoadView
- Gesture: Swipe up/down toggles

---

### Layer 3: Widgets (Hardware-Accelerated)

#### Camera Widget (Zero-Copy)
```python
VisionCameraWidget(QOpenGLWidget)
    ├── initializeGL()
    │   ├── init_egl()
    │   ├── glGenTextures(GL_TEXTURE_EXTERNAL_OES)
    │   └── VisionIpcThread.start()
    │
    └── paintGL()
        ├── buf = vipc.recv(timeout_ms=0)
        ├── egl_img = create_egl_image(buf.fd)  # Zero-copy
        ├── bind_egl_image_to_texture(tex, egl_img)
        └── draw_textured_quad()  # YUV→RGB in shader
```

**Performance:** 0% CPU (GPU handles YUV→RGB), 20 FPS sustained

#### Model Overlay (Lanes/Path)
```python
ModelRenderer(QWidget)
    ├── on_model_updated(modelV2)
    │   └── _project_3d_to_2d(laneLines, calibration)
    │
    └── paintEvent()
        ├── QPainter.drawPolyline(lane_polygons)
        └── QPainter.drawPolygon(path_polygon)
```

#### Rear Camera Overlay (Blinker-Triggered)
```python
RearCameraOverlay(VisionCameraWidget)
    ├── REAR_LEFT/RIGHT stream
    ├── visible = blinker_state
    └── RGA resize 640x360 (<2% CPU)
```

---

### Layer 4: Hardware Integration

**RK3588 Accelerators:**

| Accelerator | Purpose | Performance | Integration |
|-------------|---------|-------------|-------------|
| **RGA** | Image resize/convert | 200 MP/s, <2% CPU | `selfdrive/camerad/rga_resize.py` |
| **Mali-G610** | YUV→RGB, OpenGL | 0% CPU conversion | `system/ui/lib/egl.py` |
| **VOP/DRM** | Display composition | Hardware overlays | Qt EGLFS backend |

**Critical Requirements:**
1. Qt EGLFS backend (NOT X11/Wayland)
2. EGL zero-copy for camera textures
3. RGA for all image resize operations

**Environment:**
```bash
export QT_QPA_PLATFORM=eglfs
export QT_QPA_EGLFS_INTEGRATION=eglfs_kms
export QT_QPA_EGLFS_KMS_CONFIG=/path/to/kms_config.json
```

---

## Performance Targets

| Metric | Target | Current Status |
|--------|--------|----------------|
| **CPU usage** | <15% @ 30Hz | C++ UI: 12% @ 20Hz |
| **Memory** | <110 MB | C++ UI: 70 MB |
| **Update rate** | 30 Hz | C++ UI: 20 Hz |
| **Frame drops** | <1% | TBD |
| **Thermal** | <70°C sustained | TBD |

**Resource Budget (CPU Core 3):**
```
PyQt5 UI:           15% (30 Hz update)
Navigation (idle):   5% (GPS + tiles)
Navigation (route): 49% (Valhalla routing)
GC overhead:         5% (manual collection)
─────────────────────────────────────────
Total:              64% peak, 25% average
Headroom:           36%
```

---

## Critical Design Patterns

### Pattern 1: Cereal Bridge
```python
class CerealBridge(QObject):
    model_updated = pyqtSignal(object)  # Pass capnp object, not dict

    def update(self):
        self.sm.update(0)  # Non-blocking
        if self.sm.updated['modelV2']:
            self.model_updated.emit(self.sm['modelV2'])  # Zero-copy
```

**Anti-pattern:** `model.to_dict()` (copies 20KB, causes GC pressure)

---

### Pattern 2: Hardware-Accelerated Camera
```python
class CameraWidget(QOpenGLWidget):
    def paintGL(self):
        buf = vipc.recv(timeout_ms=0)
        egl_img = create_egl_image(buf.fd)  # DMA-BUF import
        bind_egl_image_to_texture(self.tex, egl_img)
        # Shader handles YUV→RGB automatically
        self.draw_quad()
```

**Anti-pattern:** `cv2.cvtColor(yuv, cv2.COLOR_YUV2RGB_NV12)` (15-20% CPU!)

---

### Pattern 3: Controllable GC
```python
import gc
gc.disable()  # No automatic GC

class PyQt5UI(QMainWindow):
    def __init__(self):
        self.gc_timer = QTimer()
        self.gc_timer.timeout.connect(self.safe_gc)
        self.gc_timer.start(10000)  # Every 10s

    def safe_gc(self):
        if self.sm['carState'].vEgo < 0.1:  # Only when stopped
            gc.collect(0)  # Gen-0 only (fast ~1-5ms)
```

**Rationale:** Prevent GC pauses during driving (frame drops)

---

### Pattern 4: Performance Monitoring
```python
class HardwarePerformanceMonitor:
    def get_thermals(self):
        return {
            'cpu_temp': read_temp('/sys/class/thermal/thermal_zone0/temp'),
            'gpu_temp': read_temp('/sys/class/thermal/thermal_zone1/temp'),
        }

    def check_thermal_throttling(self):
        return any(temp > 80.0 for temp in self.get_thermals().values())
```

**Action:** Enter degraded mode if throttling (30Hz → 20Hz, disable fancy graphics)

---

## Implementation Phases

### Phase 1: POC (1 week)
- [ ] CerealBridge with basic signals
- [ ] VisionCameraWidget (EGL zero-copy)
- [ ] Display modelV2 path (simple projection)
- [ ] Show car speed from carState
- [ ] **Goal:** 30 FPS @ <25% CPU, no crashes

### Phase 2: Core Views (2 weeks)
- [ ] OffRoadView (settings panels)
- [ ] OnroadView (camera + HUD)
- [ ] Model overlay (proper 3D→2D)
- [ ] **Goal:** Feature parity with C++ UI

### Phase 3: Advanced (2 weeks)
- [ ] Rear camera overlays (blinker-triggered)
- [ ] Border alerts (collision warnings)
- [ ] Gesture controls
- [ ] **Goal:** nagasware features integrated

### Phase 4: Production (1 week)
- [ ] Performance profiling
- [ ] 24-hour endurance test
- [ ] Memory leak validation
- [ ] **Goal:** Deployment-ready

**Total:** 6 weeks to production

---

## Risk Mitigation

### High Risks

**1. Python GC Pauses**
- **Impact:** 10-100ms frame drops
- **Mitigation:** `gc.disable()`, manual Gen-0 when stopped

**2. Thermal Throttling**
- **Impact:** System instability, performance degradation
- **Mitigation:** Hardware acceleration MANDATORY (RGA + GPU)

**3. Memory Leaks**
- **Impact:** Gradual OOM, crash after hours
- **Mitigation:** Qt lifecycle management, explicit `cleanup()`

### Degraded Mode Triggers
```python
if cpu_percent > 30:             # Excessive CPU
    timer.setInterval(50)        # 30Hz → 20Hz
if fps < 20:                     # Frame drops
    disable_model_overlay()      # Hide expensive graphics
if temp > 80:                    # Thermal throttling
    disable_rear_cameras()       # Reduce load
```

---

## File Structure

```
selfdrive/ui/pyqt5/
├── __init__.py
├── main.py                      # Entry point
├── bridge/
│   ├── cereal_bridge.py         # Cereal → Qt signals
│   ├── visionipc_thread.py      # VisionIPC background thread
│   └── params_manager.py        # Params read/write
├── views/
│   ├── offroad_view.py          # Settings
│   ├── onroad_view.py           # Driving HUD
│   └── base_view.py             # Common patterns
├── widgets/
│   ├── camera/
│   │   ├── vision_camera.py     # EGL zero-copy widget
│   │   └── rear_camera.py       # USB camera with RGA
│   ├── overlays/
│   │   ├── top_overlay.py       # Status bar
│   │   ├── bottom_overlay.py    # Info bar
│   │   └── border_overlay.py    # Alert borders
│   ├── model_renderer.py        # Lane lines, path
│   └── hud_renderer.py          # Speed, cruise
└── utils/
    ├── performance.py           # Monitoring
    ├── config.py                # YAML config loader
    └── geometry.py              # 3D→2D projection
```

---

## Process Configuration

```python
# system/manager/process_config.py
def setup_pyqt5_environment():
    os.environ['QT_QPA_PLATFORM'] = 'eglfs'
    os.environ['QT_QPA_EGLFS_INTEGRATION'] = 'eglfs_kms'
    os.environ['QT_QPA_EGLFS_KMS_CONFIG'] = '/path/to/kms_config.json'

procs = [
    # Disable C++ UI
    NativeProcess("ui", "selfdrive/ui", ["./ui"], always_run, enabled=False),

    # Enable PyQt5 UI
    PythonProcess("pyqt5_ui", "selfdrive.ui.pyqt5.main", always_run,
                  enabled=True,
                  watchdog_max_dt=2,  # Stricter than C++ (2s vs 5s)
                  before_start=setup_pyqt5_environment),
]
```

---

## Validation Checklist

**Before Deployment:**
- [ ] RGA library available: `/usr/lib/aarch64-linux-gnu/librga.so`
- [ ] Mali GPU detected: `/dev/mali0`
- [ ] EGL extensions: `EGL_EXT_image_dma_buf_import`
- [ ] CPU usage <22% @ 30 Hz sustained
- [ ] Memory usage <110 MB after 1 hour
- [ ] Thermals <70°C during driving
- [ ] No frame drops (<1%) over 30 minutes
- [ ] No memory leaks over 24 hours
- [ ] Graceful degradation works (thermal test)

---

## Key Takeaways

### ✅ Do This
1. Use Qt EGLFS backend (not X11)
2. EGL zero-copy for cameras (not cv2.cvtColor)
3. RGA for all resizing (not cv2.resize)
4. Manual GC when car stopped (not automatic)
5. Monitor thermals continuously

### ❌ Never Do This
1. Software YUV→RGB conversion (15-20% CPU waste)
2. Software resize (7-8% CPU per camera waste)
3. Convert cereal messages to dicts (`to_dict()` copies)
4. Run on X11/Wayland (8-12% compositor overhead)
5. Allow automatic GC during driving (frame drops)

---

## References

- **Full Analysis:** `/home/vcar/nagaspilot/porting/pyQt5_analysis.md`
- **Hardware Integration:** `/home/vcar/nagaspilot/docs/pyQt5_RK3588_hardware_integration.md`
- **System Architecture:** `/home/vcar/nagaspilot/porting/design_architect.md`
- **nagasware Patterns:** `/home/vcar/nagasware/pyqt5/main.py`

---

**Status:** ✅ Architecture Complete - Ready for Phase 1 POC
**Last Updated:** 2025-09-30