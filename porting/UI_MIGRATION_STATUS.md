# PyQt5 UI Migration - Current Status

**Target:** Replace Python Raylib UI with PyQt5 based on nagasware
**Display:** 1024x600 (RK3588 automotive display)
**Status:** Phase 3 Complete → Starting Phase 4
**Last Update:** 2025-09-30

---

## 📊 PROGRESS OVERVIEW

| Phase | Status | Duration | Completion |
|-------|--------|----------|------------|
| Phase 1: Remove Raylib UI | ✅ DONE | 0.5d | 100% |
| Phase 2: Bridges (Cereal + VisionIPC) | ✅ DONE | 2d | 100% |
| Phase 3: Copy nagasware skeleton | ✅ DONE | 2d | 100% |
| **Phase 4: Integration** | 🔄 IN PROGRESS | 3d | 0% |
| Phase 5: Parallel testing | ⏳ PENDING | 2d | 0% |
| Phase 6: Cutover | ⏳ PENDING | 1d | 0% |
| Phase 7: Optimization | ⏳ PENDING | 4d | 0% |

**Total:** 4.5 days done / 14.5 days remaining

---

## ✅ COMPLETED WORK

### Phase 1: Cleanup (commits 02b0106, 7f8f5e8, 6c8570e)
- Removed all Raylib UI files (`selfdrive/ui/ui.py` + 27 files)
- Removed `soundd.py` (orphaned)
- Removed `watch3.py` (orphaned tool)
- Process config cleaned (no comments)

### Phase 2: Bridges (commit 46e53ee)
**Files Created:**
```
selfdrive/ui/pyqt5/bridge/
├── cereal_bridge.py        (✅ 97 lines - working)
├── visionipc_thread.py     (✅ 65 lines - working)
└── test_bridges.py         (✅ 52 lines - test harness)
```

**Features:**
- CerealBridge polls at 30 Hz (non-blocking)
- Emits Qt signals for: modelV2, carState, controlsState, etc.
- VisionIPC thread for camera streams (zero-copy)
- Tested independently (both work)

### Phase 3: Skeleton (commit 02e9f1a)
**Files Created:**
```
selfdrive/ui/pyqt5/
├── main.py                         (✅ 95 lines)
├── config/                         (✅ 16 YAML files from nagasware)
│   ├── display.yaml               (needs 1024x600 update)
│   ├── app_config.yaml
│   └── hardware_config.yaml
├── views/
│   ├── onroad_controller.py       (✅ 85 lines - MVC pattern)
│   └── onroad_view.py             (✅ 740 lines - from nagasware)
├── widgets/
│   ├── base/                      (✅ 6 base classes)
│   └── overlays/border_overlay.py (✅ 159 lines - production ready)
└── utils/                         (empty)
```

**Status:**
- Window opens (1600x600 currently - needs resize to 1024x600)
- CerealBridge running @ 30 Hz
- Border overlays positioned
- Manual GC configured
- Ready for camera widgets

---

## 🎯 CURRENT TASK: Phase 4 - Integration

**Goal:** Add camera widgets and model overlay with live data

### 4.1 Resolution Update Required (FIRST)

**Current:** 1600x600 (copied from nagasware)
**Target:** 1024x600 (your display)

**Layout Design:** FULLSCREEN CAMERA SWITCHING (simplified from nagasware)

**Behavior:**
- **Normal:** Road camera fullscreen (1024x600)
- **Left blinker:** Rear-left camera **REPLACES** screen (1024x600)
- **Right blinker:** Rear-right camera **REPLACES** screen (1024x600)
- **No blinker:** Back to road camera

**Files to Update:**
```
selfdrive/ui/pyqt5/main.py:27           → self.setFixedSize(1024, 600)
selfdrive/ui/pyqt5/main.py:62-65        → border overlay positions
selfdrive/ui/pyqt5/config/display.yaml  → fullscreen layout (no panels!)
```

**Simplified Config:**
```yaml
display:
  width: 1024
  height: 600
  fullscreen_camera: true  # Single camera at a time

# NO PANELS - just camera switching based on blinker state
```

### 4.2 Next Steps After Resolution Fix

1. **Camera Widget** (0.5 day)
   - Create `widgets/camera/vision_camera.py`
   - Use VisionIPC thread from Phase 2
   - Zero-copy EGL texture binding
   - Single fullscreen widget

2. **Camera Switcher Logic** (0.5 day)
   - Listen to carState.leftBlinker / rightBlinker
   - Switch VisionIPC stream on blinker change:
     - Normal: VISION_STREAM_ROAD
     - Left: VISION_STREAM_REAR_LEFT
     - Right: VISION_STREAM_REAR_RIGHT
   - Simple QStackedWidget with 3 camera instances

3. **Model Overlay** (1 day)
   - Create `widgets/model_renderer.py`
   - Connect to CerealBridge modelV2 signal
   - QPainter lane lines + path
   - Only show on ROAD camera (hide on rear cameras)

4. **Border Alerts** (0.5 day)
   - Keep nagasware BorderOverlay
   - Connect to collision warnings
   - Works on all camera views

**MUCH SIMPLER than nagasware's 3-panel approach!**

---

## 📋 KNOWN ISSUES

| Issue | Impact | Status |
|-------|--------|--------|
| Resolution hardcoded to 1600x600 | 🔴 BLOCKER | Fix in progress |
| No camera widgets yet | 🟡 Phase 4 | Next task |
| Model overlay missing | 🟡 Phase 4 | Next task |
| C++ UI still active | 🟢 Expected | Disable in Phase 6 |

---

## 🔧 TECHNICAL SPECS

**Platform:** RK3588 (4x Cortex-A55 @ 2.4GHz, Mali-G610 GPU)

**Display:** 1024x600 automotive panel
- Top bar: 50px
- Content: 500px
- Bottom bar: 50px

**Performance Targets:**
- CPU: <20% @ 30 Hz
- Memory: <110 MB
- Thermal: <70°C sustained

**Communication:**
- Cereal: 13+ topics @ 20-100 Hz
- VisionIPC: 5 camera streams @ 15-20 FPS
- Zero-copy message passing

---

## 📁 FILE STRUCTURE

```
selfdrive/ui/
├── pyqt5/                    # NEW - PyQt5 UI (Phase 2-3 ✅)
│   ├── bridge/              # Cereal + VisionIPC bridges ✅
│   ├── config/              # YAML configs (16 files) ✅
│   ├── views/               # MVC views ✅
│   ├── widgets/             # UI components (partial ✅)
│   │   ├── base/           # Base classes ✅
│   │   ├── camera/         # ⏳ Phase 4
│   │   └── overlays/       # Border overlay ✅
│   ├── utils/              # Empty
│   └── main.py             # Entry point ✅
│
├── qt/                      # C++ UI (keep as fallback)
└── lib/                     # Shared EGL/OpenGL code

system/manager/process_config.py:
  - ui (C++):      enabled=True   (will disable Phase 6)
  - pyqt5_ui:      NOT IN CONFIG  (will add Phase 5)
```

---

## 🚀 NEXT ACTIONS

**Immediate (TODAY):**
1. ✅ Create this status tracker
2. 🔄 Update resolution to 1024x600 (3 files)
3. 🔄 Test window opens correctly
4. ⏳ Start camera widget implementation

**This Week:**
- Complete Phase 4 integration (3 days)
- Camera + model overlay working
- Live data displayed

**Next Week:**
- Phase 5: Parallel testing (2 days)
- Phase 6: Cutover (1 day)
- Phase 7: Optimization (4 days)

---

## 📚 REFERENCE DOCUMENTS

**ACTIVE (Keep):**
- ✅ `UI_MIGRATION_STATUS.md` - THIS FILE (master tracker)
- ✅ `UI_MIGRATION_GAP_ANALYSIS.md` - Validation results

**ARCHIVE (Delete after review):**
- ❌ `pyQt5_analysis.md` - Initial feasibility (outdated, 1920x1080)
- ❌ `pyqt5_architect.md` - Architecture diagram (outdated)
- ❌ `pyqt5_nagasware_integration.md` - Component map (outdated)
- ❌ `ui_migration_plan.md` - Original 7-phase plan (outdated)
- ❌ `PHASE1_MIGRATION_PLAN.md` - Duplicate (outdated)
- ❌ `PHASE2_MIGRATION_PLAN.md` - Duplicate (outdated)

**Keep in porting/ folder:**
- `design_architect.md` - System architecture (general reference)
- `RK3588_*.md` - Hardware docs (separate from UI)

---

## ⚠️ BLOCKERS & RISKS

**None currently**

---

**Last updated:** 2025-09-30 by Claude
**Next review:** After Phase 4 completion
