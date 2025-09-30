# UI Design Comparison - C++ vs PyQt5

**Date:** 2025-09-30
**Purpose:** Cross-check PyQt5 implementation against C++ UI

---

## 📊 ARCHITECTURE COMPARISON

### C++ UI (Legacy/Current)

**Structure:**
```
AnnotatedCameraWidget (main)
├── CameraWidget (camera rendering)
├── ModelRenderer (lane lines, path)
├── HudRenderer (speed, cruise)
├── OnroadAlerts (alert overlays)
├── DriverMonitoring (face detection)
└── ExperimentalButton (top-right)
```

**Files:** 72 total (C++ + headers)
- `onroad/annotated_camera.cc` - Main container
- `onroad/model.cc` - Model overlay (lane lines, path)
- `onroad/hud.cc` - Speed + cruise display
- `onroad/alerts.cc` - Alert system
- `onroad/driver_monitoring.cc` - DM face indicator
- `onroad/buttons.cc` - UI buttons

### PyQt5 UI (New)

**Structure:**
```
MainWindow
└── OnroadView
    ├── VisionCameraWidget (camera)
    ├── ModelRenderer (lane lines, path)
    ├── RearCameraOverlay (left) ← NEW
    ├── RearCameraOverlay (right) ← NEW
    ├── HudRenderer (speed, cruise, alerts)
    └── BorderOverlay (4 sides)
```

**Files:** 5 widgets (~780 lines Python)
- `widgets/camera/vision_camera.py` - Road camera
- `widgets/camera/rear_camera_overlay.py` - Corner cameras (NEW)
- `widgets/model_renderer.py` - Lane lines + path
- `widgets/hud_renderer.py` - Speed + cruise + alerts
- `views/onroad_view.py` - Main view

---

## ✅ FEATURE PARITY ANALYSIS

### Core Features

| Feature | C++ UI | PyQt5 UI | Status | Notes |
|---------|--------|----------|--------|-------|
| **Road camera** | ✅ YUV | ✅ Grayscale | ⚠️ Partial | Color in Phase 7 |
| **Lane lines** | ✅ Complex | ✅ Simple | ✅ Done | Simplified projection |
| **Path overlay** | ✅ | ✅ | ✅ Done | White line |
| **Lead car** | ✅ | ✅ | ✅ Done | Red box + distance |
| **Speed display** | ✅ | ✅ | ✅ Done | Bottom-left, mph |
| **Cruise control** | ✅ Box | ✅ Text | ⚠️ Different | Text vs box style |
| **Alerts** | ✅ Full | ✅ Simple | ⚠️ Partial | Top-center, no bg box |

### Missing from PyQt5

| Feature | C++ UI | PyQt5 UI | Priority | Plan |
|---------|--------|----------|----------|------|
| **Header gradient** | ✅ | ❌ | Low | Add in Phase 7 |
| **MAX cruise box** | ✅ | ❌ | Low | Add in Phase 7 |
| **Alert backgrounds** | ✅ | ❌ | Medium | Add in Phase 7 |
| **Driver monitoring** | ✅ | ❌ | Medium | Add in Phase 7 |
| **Experimental button** | ✅ | ❌ | Low | Add in Phase 7 |
| **Road edges** | ✅ | ❌ | Low | Add if needed |
| **Confidence bars** | ✅ | ❌ | Low | Optional |

### NEW in PyQt5

| Feature | C++ UI | PyQt5 UI | Status |
|---------|--------|----------|--------|
| **Corner rear cameras** | ❌ | ✅ | ✅ Done |
| **Blinker-triggered overlays** | ❌ | ✅ | ✅ Done |

---

## 🎨 VISUAL DESIGN COMPARISON

### HUD Layout

**C++ UI:**
```
┌────────────────────────────────────────┐
│ [Header gradient]          [Exp Btn]  │
│ ┌──────┐                               │
│ │ MAX  │         176                   │ ← Large speed
│ │  56  │         mph                   │
│ └──────┘                               │
│  (cruise box)                          │
```

**PyQt5 UI:**
```
┌────────────────────────────────────────┐
│ [Rear-L]              [Alerts] [Rear-R]│
│                                        │
│              [Lane Lines]              │
│              [Path]                    │
│                                        │
│ 45 mph        CRUISE 56                │ ← Simple text
└────────────────────────────────────────┘
```

**Key Differences:**
1. ✅ **Simpler** - No header gradient, no boxes
2. ✅ **Cleaner** - Less visual clutter
3. 🆕 **Corner cameras** - New feature
4. ⚠️ **Less polish** - No rounded boxes, gradients

### Model Overlay

**C++ UI:**
```cpp
// Proper 3D→2D projection with camera matrix
Eigen::Matrix3f video_transform;
model.setTransform(video_transform * calib_transform);
```

**PyQt5 UI:**
```python
# Simplified projection (focal length based)
screen_x = 512 + (y / x) * focal_length
screen_y = 300 + (cam_height / x) * focal_length
```

**Accuracy:**
- C++ UI: ✅ Pixel-perfect with proper calibration
- PyQt5 UI: ⚠️ Approximate (good enough for Phase 4)
- **Fix:** Phase 7 will use proper camera matrix

### Cruise Control Display

**C++ UI (hud.cc:59-94):**
```cpp
// Draw outer box + border to contain set speed
QRect set_speed_rect(QPoint(60, 45), QSize(172, 204));
p.drawRoundedRect(set_speed_rect, 32, 32);  // Rounded box

// Draw "MAX" text (40pt)
p.drawText(..., "MAX");

// Draw set speed (90pt, bold)
p.drawText(..., QString::number(set_speed));
```

**PyQt5 UI (hud_renderer.py:91-98):**
```python
# Simple text, no box
painter.setPen(QPen(QColor(0, 255, 0, 255), 2))
painter.drawText(400, 550, f"CRUISE {cruise_mph}")
```

**Impact:**
- C++ UI: More polished, iOS-style box
- PyQt5 UI: Simpler, just text
- **Decision:** Keep simple for now, polish in Phase 7

### Alert System

**C++ UI (alerts.cc:57-80):**
```cpp
// Three alert sizes: SMALL (271px), MID (420px), FULL (screen)
// Background with gradient + border radius
// Alert text1 (large) + text2 (small)
// Color-coded by status (normal/critical)
```

**PyQt5 UI (hud_renderer.py:104-114):**
```python
# Simple text overlay (top-center)
# Max 3 alerts
# Red color for visibility
# No background box
```

**Impact:**
- C++ UI: ✅ Full alert system with backgrounds
- PyQt5 UI: ⚠️ Basic text only
- **Fix:** Phase 7 - add proper alert boxes

---

## 📐 DIMENSIONAL COMPARISON

### Screen Resolution

- C++ UI: **1920x1080** (default)
- PyQt5 UI: **1024x600** (RK3588 target)
- **Impact:** Different aspect ratio, elements repositioned

### Element Positions

**C++ UI (1920x1080):**
- Cruise box: (60, 45) size 172x204
- Speed: Center (960, 210)
- Header: Full width, 240px height

**PyQt5 UI (1024x600):**
- Speed: (50, 550)
- Cruise: (400, 550)
- Alerts: (300, 100)
- Rear cameras: (10,10) and (764,10) size 250x150

---

## 🔍 CODE QUALITY COMPARISON

### C++ UI

**Pros:**
- ✅ Mature, production-tested
- ✅ Proper camera projection
- ✅ Hardware-accelerated (EGL/OpenGL)
- ✅ Low CPU usage (~12%)
- ✅ Polished UI (gradients, rounded corners)

**Cons:**
- ❌ Hard to modify (C++, large codebase)
- ❌ No rear camera overlays
- ❌ Complex build system

### PyQt5 UI

**Pros:**
- ✅ Simple, readable Python code
- ✅ Easy to modify/extend
- ✅ Rear camera overlays (NEW)
- ✅ Clean architecture (5 widgets)
- ✅ 780 lines vs 2000+ lines C++

**Cons:**
- ⚠️ Higher CPU usage (~20% expected)
- ⚠️ Simplified projection (less accurate)
- ⚠️ Missing polish (no gradients, boxes)
- ⚠️ Grayscale only (for now)

---

## 🎯 RECOMMENDATIONS

### For Phase 5 Testing

**Accept These Differences:**
1. ✅ Simple text cruise (vs fancy box)
2. ✅ Basic alerts (vs full alert system)
3. ✅ Simplified projection (vs pixel-perfect)
4. ✅ Grayscale camera (vs YUV color)

**Must Have:**
1. ✅ Speed displays correctly ← **CRITICAL**
2. ✅ Lane lines visible ← **CRITICAL**
3. ✅ Path shows ← **CRITICAL**
4. ✅ Corner cameras work ← **NEW FEATURE**
5. ✅ No crashes ← **CRITICAL**

### For Phase 7 Optimization

**Add These Features:**
1. Header gradient background
2. Proper cruise box (rounded, iOS-style)
3. Alert backgrounds (small/mid/full)
4. Proper camera matrix projection
5. YUV→RGB color conversion
6. Driver monitoring indicator (if needed)
7. Experimental button (if needed)

**Performance Targets:**
1. CPU: Reduce 20% → 15%
2. Memory: Optimize <110 MB
3. FPS: Improve to 30 Hz
4. Use RGA for image processing

---

## ✅ PHASE 5 ACCEPTANCE

**Minimum Viable Product (Phase 5):**
- ✅ Camera displays (grayscale OK)
- ✅ Lane lines + path show
- ✅ Speed + cruise display
- ✅ Corner cameras on blinkers ← NEW
- ✅ Stable (no crashes)
- ✅ Performance acceptable (<25% CPU)

**NOT Required for Phase 5:**
- ❌ Perfect visual match
- ❌ Gradients/polish
- ❌ Fancy cruise box
- ❌ Full alert system
- ❌ Color camera
- ❌ Driver monitoring
- ❌ Experimental button

**Decision:**
- If Phase 5 tests pass → **Phase 6: Cutover**
- If performance issues → **Phase 7 first, then Phase 6**

---

## 📊 SUMMARY

| Aspect | C++ UI | PyQt5 UI | Gap |
|--------|--------|----------|-----|
| **Core features** | 100% | 80% | 20% polish |
| **Visual accuracy** | 100% | 70% | Simplified |
| **Performance** | ✅ 12% CPU | ⚠️ 20% CPU | +8% |
| **NEW features** | 0 | 1 (corners) | +1 |
| **Code complexity** | High | Low | Simpler |
| **Maintainability** | Low | High | Better |

**Verdict:**
✅ **PyQt5 UI is functionally complete for Phase 5**
⚠️ **Missing polish/optimization (acceptable for testing)**
🆕 **Has new feature (corner cameras)**
📈 **Phase 7 will close remaining gaps**

---

**Document Version:** 1.0
**Last Updated:** 2025-09-30
