# Phase 4 Implementation Plan - Simple Openpilot Style + Corner Overlays

**Target:** Copy existing C++ UI style, add corner camera overlays only
**Duration:** 3.5 days
**Date:** 2025-09-30

---

## 🎯 DESIGN OVERVIEW

```
┌───────────────────────────────────────────────────────┐
│ [Rear-L]                               [Rear-R]      │ ← Corner overlays
│  250x150                                250x150       │   (blinker-triggered)
│                                                       │
│            Road Camera Fullscreen 1024x600            │
│                                                       │
│        [Lane Lines] [Path] [Lead Car]                 │ ← Model overlay
│        [Speed] [Cruise] [Alerts]                      │ ← HUD
└───────────────────────────────────────────────────────┘
```

**Key Principle:** Keep existing openpilot UI, add ONE new feature (corner overlays)

---

## 📦 COMPONENT REUSE ANALYSIS

### From EnhancedOpenpilot (Existing C++ UI)

| Component | File | Status | Use For |
|-----------|------|--------|---------|
| **Model Renderer** | `ui/qt/onroad/model.cc` | ✅ Reference | Port logic to PyQt5 |
| **HUD Elements** | `ui/qt/onroad/hud.cc` | ✅ Reference | Copy visual style |
| **Alerts** | `ui/qt/onroad/alerts.cc` | ✅ Reference | Copy alert display |
| **Annotated Camera** | `ui/qt/onroad/annotated_camera.cc` | ✅ Reference | Camera + overlays pattern |

### From nagasware (PyQt5 Reference)

| Component | File | Reuse % | Action |
|-----------|------|---------|--------|
| **BorderOverlay** | `components/onroad/border_overlay.py` | ✅ 100% | **Already copied** (Phase 3) |
| **Camera Widget** | `components/onroad/hmi_camera_widget.py` | ❌ 30% | Too complex (.ui files, ROS2) |
| **Rear Camera** | `components/onroad/hmi_rear_camera_widget.py` | ❌ 30% | Same issues |
| **Base Classes** | `widgets/base/*.py` | ✅ 100% | **Already copied** (Phase 3) |

### From Existing Raylib UI (Disabled but in repo)

| Component | File | Reuse % | Action |
|-----------|------|---------|--------|
| **Model Renderer** | `ui/onroad/model_renderer.py` | ⚠️ 50% | Port Raylib → QPainter |
| **Alert Renderer** | `ui/onroad/alert_renderer.py` | ⚠️ 50% | Port Raylib → QPainter |
| **HUD** | `ui/onroad/hud_renderer.py` | ⚠️ 50% | Port Raylib → QPainter |

**Decision:** Build simple versions from scratch, reference C++ UI for accuracy

---

## 🔨 IMPLEMENTATION PHASES

### **Phase 4A: Basic Camera View (Day 1)**

**Goal:** Road camera displays fullscreen

**Tasks:**
1. Create `VisionCameraWidget` (simple, no fancy stuff)
   ```python
   # selfdrive/ui/pyqt5/widgets/camera/vision_camera.py
   class VisionCameraWidget(QWidget):
       def __init__(self, stream_type):
           # Use VisionIPC thread from Phase 2
           self.vipc_thread = VisionIpcThread(stream_type)
           self.vipc_thread.frame_ready.connect(self.on_frame)

       def on_frame(self, stream_type, buf, width, height, stride):
           # Simple QPixmap rendering (no EGL yet)
           # Convert YUV → RGB via numpy
           # Draw with QPainter
   ```

2. Integrate in `OnroadView`
   ```python
   # selfdrive/ui/pyqt5/views/onroad_view.py
   class OnroadView(QWidget):
       def __init__(self):
           self.camera = VisionCameraWidget(VISION_STREAM_ROAD)
           layout = QVBoxLayout(self)
           layout.addWidget(self.camera)
   ```

3. Update `main.py` to show OnroadView
   ```python
   # Add to MainWindow._setup_ui()
   self.onroad_view = OnroadView()
   self.setCentralWidget(self.onroad_view)
   ```

**Test:** Road camera displays at 15-20 FPS (acceptable for now)

**Files Created:**
- `selfdrive/ui/pyqt5/widgets/camera/vision_camera.py` (~80 lines)

**Time:** 1 day

---

### **Phase 4B: Model Overlay (Day 2)**

**Goal:** Lane lines and path overlay

**Approach:** Simple QPainter rendering (not pixel-perfect yet)

**Tasks:**
1. Create `ModelRenderer` widget
   ```python
   # selfdrive/ui/pyqt5/widgets/model_renderer.py
   class ModelRenderer(QWidget):
       def __init__(self, parent=None):
           super().__init__(parent)
           self.setAttribute(Qt.WA_TransparentForMouseEvents)
           self.setAttribute(Qt.WA_TranslucentBackground)
           self.model = None
           self.calibration = None

       def paintEvent(self, event):
           painter = QPainter(self)
           painter.setRenderHint(QPainter.Antialiasing)

           # Draw lane lines (simple version)
           if self.model:
               self._draw_lane_lines(painter)
               self._draw_path(painter)
               self._draw_lead_car(painter)
   ```

2. Connect to CerealBridge
   ```python
   # In OnroadView
   self.model_renderer = ModelRenderer()
   self.cereal_bridge.model_updated.connect(
       self.model_renderer.on_model_updated
   )

   # Stack over camera
   self.model_renderer.setGeometry(0, 0, 1024, 600)
   self.model_renderer.raise_()
   ```

3. **Reference C++ code for correct projection:**
   - `ui/qt/onroad/model.cc` - 3D → 2D projection
   - Copy transform matrices
   - Simple initial version OK (improve later)

**Test:** Lane lines show (even if not perfectly aligned)

**Files Created:**
- `selfdrive/ui/pyqt5/widgets/model_renderer.py` (~150 lines)

**Time:** 1 day

---

### **Phase 4C: Corner Camera Overlays (Day 3) - ONLY NEW FEATURE**

**Goal:** Rear cameras in corners when blinker active

**Tasks:**
1. Create `RearCameraOverlay` widget
   ```python
   # selfdrive/ui/pyqt5/widgets/camera/rear_camera_overlay.py
   class RearCameraOverlay(QWidget):
       def __init__(self, stream_type, position='left'):
           super().__init__()
           self.setFixedSize(250, 150)
           self.stream_type = stream_type
           self.position = position

           # VisionIPC for rear camera
           self.vipc_thread = VisionIpcThread(stream_type)
           self.vipc_thread.frame_ready.connect(self.on_frame)
           self.vipc_thread.start()

           # Initially hidden
           self.hide()

       def on_frame(self, stream_type, buf, width, height, stride):
           # Resize to 250x150
           # Draw with QPainter
           self.update()
   ```

2. Position in corners
   ```python
   # In OnroadView
   self.rear_left = RearCameraOverlay(
       VISION_STREAM_REAR_LEFT,
       position='left'
   )
   self.rear_left.setGeometry(10, 10, 250, 150)  # Top-left

   self.rear_right = RearCameraOverlay(
       VISION_STREAM_REAR_RIGHT,
       position='right'
   )
   self.rear_right.setGeometry(764, 10, 250, 150)  # Top-right
   ```

3. Connect to blinker signals
   ```python
   # In OnroadView
   self.cereal_bridge.car_state_updated.connect(self._on_car_state)

   def _on_car_state(self, car_state):
       # Show/hide based on blinker
       if car_state.leftBlinker:
           self.rear_left.show()
       else:
           self.rear_left.hide()

       if car_state.rightBlinker:
           self.rear_right.show()
       else:
           self.rear_right.hide()
   ```

**Test:**
- Left blinker → rear-left camera shows in top-left
- Right blinker → rear-right camera shows in top-right
- No blinker → overlays hidden

**Files Created:**
- `selfdrive/ui/pyqt5/widgets/camera/rear_camera_overlay.py` (~100 lines)

**Time:** 1 day

---

### **Phase 4D: HUD Elements (Day 3.5)**

**Goal:** Speed, cruise, alerts

**Tasks:**
1. Create `HudRenderer` widget
   ```python
   # selfdrive/ui/pyqt5/widgets/hud_renderer.py
   class HudRenderer(QWidget):
       def __init__(self):
           super().__init__()
           self.setAttribute(Qt.WA_TransparentForMouseEvents)
           self.setAttribute(Qt.WA_TranslucentBackground)

           self.speed = 0
           self.cruise_speed = 0
           self.enabled = False
           self.alerts = []

       def paintEvent(self, event):
           painter = QPainter(self)

           # Speed (bottom-left)
           painter.setFont(QFont('Inter', 48, QFont.Bold))
           painter.setPen(Qt.white)
           painter.drawText(50, 550, f"{int(self.speed)} mph")

           # Cruise (bottom-center)
           if self.cruise_speed > 0:
               painter.drawText(450, 550, f"SET {int(self.cruise_speed)}")

           # Alerts (top-center)
           for i, alert in enumerate(self.alerts[:3]):  # Max 3
               painter.drawText(300, 100 + i*30, alert)
   ```

2. Connect to CerealBridge
   ```python
   # In OnroadView
   self.hud = HudRenderer()
   self.hud.setGeometry(0, 0, 1024, 600)

   self.cereal_bridge.car_state_updated.connect(self.hud.on_car_state)
   self.cereal_bridge.controls_updated.connect(self.hud.on_controls)
   ```

**Test:** Speed and cruise display update

**Files Created:**
- `selfdrive/ui/pyqt5/widgets/hud_renderer.py` (~80 lines)

**Time:** 0.5 day

---

## 📊 SUMMARY

### Files to Create

| File | Lines | Complexity | Day |
|------|-------|------------|-----|
| `widgets/camera/vision_camera.py` | 80 | Low | 1 |
| `widgets/model_renderer.py` | 150 | Medium | 2 |
| `widgets/camera/rear_camera_overlay.py` | 100 | Low | 3 |
| `widgets/hud_renderer.py` | 80 | Low | 3 |
| **Total** | **410** | **Low-Medium** | **3.5** |

### What We're NOT Using from nagasware

❌ Complex `.ui` files (Qt Designer)
❌ ROS2 bridges
❌ YAML config system (too heavyweight)
❌ 3-panel layout system
❌ Complex MVC patterns
❌ Vehicle profile system
❌ Navigation overlays

### What We're Keeping Simple

✅ Direct QPainter rendering
✅ Simple VisionIPC integration (Phase 2 bridges)
✅ Minimal config (hardcoded is fine for now)
✅ Copy C++ UI visual style exactly
✅ ONE new feature (corner overlays)

---

## 🎯 ACCEPTANCE CRITERIA

**Phase 4A:**
- [ ] Road camera displays fullscreen
- [ ] Frame rate: 15-20 FPS minimum
- [ ] No crashes, no memory leaks

**Phase 4B:**
- [ ] Lane lines visible (even if not perfect)
- [ ] Path shows
- [ ] Lead car indicator (if present)
- [ ] Visual style matches C++ UI roughly

**Phase 4C:**
- [ ] Rear cameras display in corners
- [ ] Left blinker → left overlay shows
- [ ] Right blinker → right overlay shows
- [ ] Overlays hide when blinker off
- [ ] Frame rate: 10-15 FPS acceptable for overlays

**Phase 4D:**
- [ ] Speed displays correctly
- [ ] Cruise control status shows
- [ ] Alerts display
- [ ] Text readable

---

## 🚨 RISKS & MITIGATION

| Risk | Likelihood | Impact | Mitigation |
|------|------------|--------|------------|
| YUV→RGB conversion slow | Medium | High | Use numpy, optimize later |
| Model projection wrong | High | Medium | Start simple, reference C++ code |
| Rear camera FPS low | Low | Low | Acceptable for now |
| Corner overlays block view | Low | Medium | Add transparency option |

---

## 📝 TESTING PLAN

**After each sub-phase:**
1. Run `python3 selfdrive/ui/pyqt5/main.py`
2. Check FPS (print to console)
3. Check CPU usage (`htop`)
4. Drive test (if safe)

**Final Phase 4 test:**
- 30-minute drive test
- All features working
- CPU <25%, Memory <130 MB
- No crashes

---

## 🔄 NEXT PHASE

After Phase 4 complete → **Phase 5: Parallel Testing**
- Run both C++ and PyQt5 UIs side-by-side
- Validate parity
- Performance comparison

---

**Document Version:** 1.0
**Status:** Ready to implement
**Start Date:** TBD
