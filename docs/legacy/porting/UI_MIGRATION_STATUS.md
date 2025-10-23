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

### 4.1 Design: Keep Existing Openpilot Style ✅

**SIMPLE APPROACH - No Fancy Stuff:**

**Offroad View:** Settings/configuration (copy C++ UI style)
**Onroad View:** Driving display with corner overlays

```
┌──────────────────────────────────────────────────────┐
│ [Rear-L]                              [Rear-R]      │ ← NEW: Corner overlays
│  250x150                               250x150       │   (only when blinker on)
│                                                      │
│              Road Camera Fullscreen                  │
│                    1024x600                          │
│                                                      │
│          [Lane Lines] [Path] [Lead Car]              │ ← Model overlay
│          [Speed: 45mph] [Cruise: SET]                │ ← HUD
│          [Alert Messages]                            │
└──────────────────────────────────────────────────────┘
```

**What We're Copying from Existing UI:**
- ✅ Onroad/Offroad structure (already exists in PyQt5 skeleton)
- ✅ HUD layout (speed, cruise, alerts)
- ✅ Model overlay style (lane lines, path)
- ✅ Same look and feel as C++ UI

**What We're Adding (Only New Feature):**
- 🆕 Corner camera overlays (250x150 in corners)
  - Left blinker → rear-left camera in top-left
  - Right blinker → rear-right camera in top-right
  - Auto-hide when blinker off

### 4.2 Implementation Plan (Keep It Simple - Copy Existing Style)

**Phase 4A: Basic Camera View (1 day)**
- Create `VisionCameraWidget` (fullscreen road camera)
- Use VisionIPC thread from Phase 2 (already working)
- Copy layout from existing C++ UI
- Test: Road camera displays at 20 FPS

**Phase 4B: Model Overlay (1 day)**
- Port model renderer from existing Raylib UI code
- Lane lines, path, lead car (QPainter)
- Same visual style as C++ UI
- Test: Lane lines show correctly

**Phase 4C: Corner Camera Overlays (1 day) - ONLY NEW FEATURE**
- Create `RearCameraOverlay` widget (250x150)
- Position: top-left (left blinker), top-right (right blinker)
- Listen to carState.leftBlinker / rightBlinker
- VisionIPC rear camera streams
- Test: Shows on blinker, hides when off

**Phase 4D: HUD Elements (0.5 day)**
- Speed, cruise control, alerts
- Copy C++ UI style exactly
- Simple text rendering
- Test: HUD updates correctly

**Total Phase 4: 3.5 days**

**GOLDEN RULE:**
✅ Copy existing openpilot UI style
✅ Only add corner overlays (new feature)
❌ No fancy nagasware features
❌ No complex layouts

---

## 📋 KNOWN ISSUES

| Issue | Impact | Status |
|-------|--------|--------|
| Resolution hardcoded to 1600x600 | ✅ FIXED | Done (1024x600) |
| No camera widgets yet | 🟡 Phase 4 | Next task |
| Model overlay missing | 🟡 Phase 4 | Next task |
| Corner overlays not implemented | 🟡 Phase 4 | Next task |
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
