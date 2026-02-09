# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

> Think carefully and implement the most concise solution that changes as little code as possible.

## Project Overview

**EnhancedOpenPilot** is a fork of [openpilot](https://github.com/commaai/openpilot) - an open-source driver assistance system that upgrades 275+ supported cars with adaptive cruise control, lane keeping, and autonomous driving features. This fork focuses on **RK3588 hardware bring-up** with NPU acceleration for neural network inference.

- **Python**: 3.11 - 3.12 (required, see pyproject.toml)
- **Main branch for PRs**: `dev/main`
- **Current development**: Multi-camera tracking, prediction, and STARD control integration
- **Stereod enhancement**: YOLOv8n-seg + PP-LiteSeg for vehicle/hazard detection + road segmentation
- **Safety-critical**: Follows ISO26262 automotive functional safety standards

### Supported Hardware
- **Compute**: RK3588/RK3588S platforms (Orange Pi 5, Khadas Edge 2, Indiedroid Nova)
- **Cameras**: 6-camera topology (CSI0: Road+Wide OX03C10, CSI1: Zoom Stereo, DSI/CSI: Standard Stereo IMX415)
- **Peripheral**: BrownPanda Safety Module

### Supported Vehicles
- **BrownPanda Framework**: BYD (Atto 3, Dolphin), Changan (Deepal S05/SL03), MG (Mulan/MG4), XPENG, NIO, Li Auto, Zeekr
- **Tesla**: Model 3/Y (HW3/HW4) via BrownPanda integration
- See [docs/CARS.md](docs/CARS.md) for complete list

## Architecture

openpilot is an **operating system for robotics** organized as a real-time process tree:

- **`selfdrive/`** - Real-time autonomous driving processes (100Hz control loop)
  - `controlsd.py` - Main control loop (steering, acceleration)
  - `car/` - Vehicle-specific interfaces and CAN protocols
  - `modeld/` - Neural network inference (vision models)
  - `camerad/` - Camera pipeline (RGA acceleration on RK3588)
  - `plated/` - License plate recognition (RKNN)
  - `stereod/` - Stereo camera depth + object detection (YOLOv8n-seg + PP-LiteSeg)
  - `trackd/` - Multi-object tracking
  - `predictd/` - Trajectory prediction
  - `pathd/` - Path planning
  - `locationd/` - GPS and pose estimation
  - `ui/` - Driver-facing UI
- **`common/hardware/rk3588/`** - RK3588-specific hardware implementation
- **`common/hardware/pcie/`** - PCIe accelerator implementation
- **`system/`** - Device services (manager, logger, hardware daemons)
  - `hardware/` - Hardware abstraction layer and daemon
- **`common/`** - Shared utilities (params, transformations, Kalman filters)
- **`cereal/`** - Cap'n Proto message schemas for inter-process communication
- **`tools/`** - Development and debugging utilities
  - `rknn/` - RKNN model conversion tools
  - `replay/` - Route replay for integration testing
- **Key submodules**: `msgq_repo/` (message queue), `rednose_repo/` (Kalman filter), `opendbc/` (CAN protocols - Tesla only)

**Communication**: All inter-process communication via Cap'n Proto/msgq pub-sub messaging.

### Key Daemon Processes
- **camerad** - Camera pipeline (RGA acceleration on RK3588)
- **modeld** - Neural network inference (supercombo model)
- **controlsd** - Main control loop (steering, acceleration)
- **plated** - License plate recognition (RKNN)
- **stereod** - Stereo depth + object detection (YOLOv8n-seg + PP-LiteSeg)
- **trackd** - Multi-object tracking
- **predictd** - Trajectory prediction
- **pathd** - Path planning
- **locationd** - GPS and pose estimation
- **driverd** - Driver monitoring (via PCIe accelerator)
- See `selfdrive/` directory for complete list

## Essential Commands

### Setup
```bash
# First-time setup
./tools/ubuntu_setup.sh    # Install Ubuntu system dependencies
pip install -e ".[dev,testing]"  # Install Python dependencies
```

### Build
```bash
# Build after C++/schema changes
scons -u -j$(nproc)

# Advanced build options
scons --asan        # Build with AddressSanitizer (debugging memory issues)
scons --ubsan       # Build with UndefinedBehaviorSanitizer
scons --coverage    # Build with test coverage instrumentation
scons --minimal     # Minimal build (no tests/tools, faster iteration)

# CRITICAL: RK3588 model conversion (must run on x86_64 PC before deployment)
cd tools/rknn/
./convert_detection_models.sh  # Converts ONNX → .rknn for NPU
# Or for specific models:
python3 convert_yolov8_bbox.py  # YOLOv8 bounding box models
# Copy .rknn files to device: selfdrive/modeld/models/
# See tools/rknn/README.md for details
```

### Testing
```bash
pytest                    # Run all tests (auto-parallelized)
pytest -m "not slow"     # Fast iteration (skip slow tests)
pytest --lf              # Re-run last failures
pytest path/to/test.py   # Run specific test
```

### Linting
```bash
./scripts/lint/lint.sh --fast   # Quick lint (ruff only)
./scripts/lint/lint.sh          # Full lint (ruff + mypy + codespell)
ruff format .                    # Format code
```

### Running
```bash
./launch_openpilot.sh    # Full stack with environment setup
```

## Code Style & Conventions

### Python (Ruff)
- **Line length**: 160 characters
- **Indent**: 2 spaces
- **Quote style**: preserve existing
- **Naming**: `snake_case` for functions/variables, `UpperCamelCase` for classes
- **Imports**: Use `openpilot.selfdrive`, `openpilot.common`, etc. (not bare `selfdrive`)
- **Time**: Use `time.monotonic` (not `time.time`)
- **Testing**: Use `pytest` (not `unittest`)

### C++
- **Naming**: `CamelCase` for classes, `snake_case` for functions
- **Linting**: Follow `.clang-tidy` rules
- **Build**: Use SCons (not Make/CMake)

### Patterns
- **Real-time**: Fixed-rate control loops (DT_CTRL = 0.01s / 100Hz)
- **Messaging**: Pub-sub via Cap'n Proto/msgq (no direct function calls between processes)
- **Parameters**: Use `common/params.py` for persistent storage across restarts
- **Car abstraction**: Interface pattern - car-specific classes inherit from base
- **State machines**: See `selfdrived/state.py` for driving state transitions

## Testing Requirements

- **Test location**: Collocated with source (`selfdrive/test/`, `system/tests/`, `common/tests/`)
- **Test naming**: `test_<feature>.py`
- **Long tests**: Mark with `@pytest.mark.slow`
- **Integration**: Use route replays in `tools/replay/` for end-to-end tests
- **No mocks**: Use real hardware or simulation (never mock services)
- **Verbose**: Tests must be verbose for debugging
- **Coverage**: Add tests for every function

## Commit & PR Guidelines

- **Style**: Conventional commits - `feat(scope): message`, `fix(scope): message`
- **Squash**: Clean up WIP commits before PR
- **PR description**: Include summary, validation steps (tests, replays), link issues
- **UI/vision changes**: Add screenshots or route logs
- **Hardware**: Call out assumptions or calibration needs

## USE SUB-AGENTS FOR CONTEXT OPTIMIZATION

### 1. Always use the file-analyzer sub-agent when asked to read files
The file-analyzer agent provides concise, actionable summaries that preserve essential information while reducing context usage.

### 2. Always use the code-analyzer sub-agent when asked to search code, analyze code, research bugs, or trace logic flow
The code-analyzer agent is an expert in code analysis, logic tracing, and vulnerability detection.

### 3. Always use the test-runner sub-agent to run tests and analyze results
Using the test-runner agent ensures:
- Full test output captured for debugging
- Main conversation stays clean and focused
- Context usage optimized
- All issues properly surfaced
- No approval dialogs interrupt workflow

## Philosophy

### Error Handling
- **Fail fast** for critical configuration (missing text model)
- **Log and continue** for optional features (extraction model)
- **Graceful degradation** when external services unavailable
- **User-friendly messages** through resilience layer

### Testing
- Always use the test-runner agent to execute tests
- Do not use mock services for anything ever
- Do not move on to the next test until the current test is complete
- If the test fails, consider checking if the test is structured correctly before deciding we need to refactor the codebase
- Tests must be verbose so we can use them for debugging

## Tone and Behavior

- Criticism is welcome. Please tell me when I am wrong or mistaken, or even when you think I might be wrong or mistaken
- Please tell me if there is a better approach than the one I am taking
- Please tell me if there is a relevant standard or convention that I appear to be unaware of
- Be skeptical
- Be concise
- Short summaries are OK, but don't give an extended breakdown unless we are working through the details of a plan
- Do not flatter, and do not give compliments unless I am specifically asking for your judgement
- Occasional pleasantries are fine
- Feel free to ask many questions. If you are in doubt of my intent, don't guess. Ask

## ABSOLUTE RULES

- **NO PARTIAL IMPLEMENTATION** - Complete features fully
- **NO SIMPLIFICATION** - No "this is simplified stuff for now" comments
- **NO CODE DUPLICATION** - Check existing codebase to reuse functions and constants. Read files before writing new functions
- **NO DEAD CODE** - Either use or delete from codebase completely
- **IMPLEMENT TEST FOR EVERY FUNCTION**
- **NO CHEATER TESTS** - Tests must be accurate, reflect real usage, and be designed to reveal flaws. Design tests to be verbose for debugging
- **NO INCONSISTENT NAMING** - Read existing codebase naming patterns
- **NO OVER-ENGINEERING** - Don't add unnecessary abstractions, factory patterns, or middleware when simple functions would work. Don't think "enterprise" when you need "working"
- **NO MIXED CONCERNS** - Don't put validation logic inside API handlers, database queries inside UI components, etc. Proper separation of layers
- **NO RESOURCE LEAKS** - Don't forget to close database connections, clear timeouts, remove event listeners, or clean up file handles

## Project-Specific Patterns

### Module Organization
- Keep new shared code in `common/`
- Vehicle-specific code in `selfdrive/car/{brand}/`
- RK3588-specific code in `common/hardware/rk3588/`
- PCIe accelerator code in `common/hardware/pcie/`
- Hardware-specific code in `system/hardware/`
- Tests collocated with source

### EOP Controller Pattern
- **Naming**: All EnhancedOpenPilot controllers use `eop_` prefix (e.g., `eop_dec_controller.py`, `eop_lqr_controller.py`)
- **Parameters**: Controller toggles follow pattern `EOP<Feature>Enabled` (e.g., `EOPDECEnabled`, `EOPLQREnabled`)
- **Integration**: Controllers are instantiated in `controlsd.py` and accessed via params
- **UI**: Toggle controls in `selfdrive/ui/qt/offroad/eop_panel.cc` using `ParamControl` pattern
- **Active controllers**: DEC, LQR, TJA, SOC, RED, ALCC, DLP, DTSA, LCA, TSC (VTSC/MTSC unified), Buzzer, Trip

### Message Schemas (cereal)
- Regenerate bindings after schema changes: `scons -u -j$(nproc)`
- Schema files: `log.capnp`, `car.capnp`, `custom.capnp`
- Python bindings auto-generated in `cereal/messaging/`

### RK3588 Hardware
- NPU (Neural Processing Unit) for RKNN inference - 3 cores × 2 TOPS = 6 TOPS total
- Requires model conversion on x86_64 before deployment
- RGA (Raster Graphics Accelerator) for camera pipeline
- Camera pipeline implementation in `selfdrive/camerad/`
- Hardware abstraction in `common/hardware/rk3588/`
- PCIe accelerator for driverd (driver monitoring) - frees up main NPU

### NPU Budget (Confirmed Design)
| Component | Model | TOPS | FPS | Device |
|-----------|-------|------|-----|--------|
| modeld | vision + policy | 3.5 | 20 Hz | RK3588 NPU |
| driverd | driver monitoring | 0.0 | 10 Hz | PCIe accelerator |
| stereod | YOLOv8n-seg | 1.5 | 15 Hz | RK3588 NPU (stereo left) |
| stereod | PP-LiteSeg | 1.0 | 15 Hz | RK3588 NPU (stereo left) |
| leftd | YOLOv8n-seg | 0.0 | 20 Hz | PCIe accelerator (rear-left) |
| leftd | DepthAnything v2 | 0.0 | 20 Hz | PCIe accelerator (rear-left) |
| rightd | YOLOv8n-seg | 0.0 | 20 Hz | PCIe accelerator (rear-right) |
| rightd | DepthAnything v2 | 0.0 | 20 Hz | PCIe accelerator (rear-right) |
| **Main NPU** | | **6.0** | | **Perfect fit** ✅ |
| **PCIe NPU** | | **~3.0** | | **Separate budget** ✅ |

### Safety-Critical Development
- openpilot is ALPHA QUALITY research software
- Safety model lives in `panda` (written in C)
- Route replay system in `tools/replay/`
- Follow ISO26262 automotive functional safety guidelines

## Stereod Enhancement (Confirmed Design - 2024-10-24)

### Overview
Enhanced `stereod` for multi-object tracking with road surface segmentation. Uses stereo depth maps for accurate 3D positioning of vehicles, potholes, and drivable areas.

### Architecture
```
Left + Right Cameras → Stereo Match → Depth Map
Left Rectified → YOLOv8n-seg → Vehicle/Pothole instances (with pixel masks)
Left Rectified → PP-LiteSeg → Road/Lane semantic masks
All detections + Depth → 3D Projection → Temporal Tracking (SORT) → stereoObjects
```

### Key Decisions
1. **Single camera inference (LEFT)** - depth map already uses both cameras, no redundancy needed
2. **YOLOv8n-seg** - pixel-precise masks for accurate 3D positioning (median depth across mask pixels)
3. **PP-LiteSeg** - semantic road segmentation for continuous drivable surface detection
4. **SORT tracking** - CPU-based temporal tracking with separate trackers for vehicles/hazards
5. **NPU Budget**: 6.0 TOPS total (modeld 3.5 + stereod YOLO 1.5 + stereod PP-LiteSeg 1.0)

### Models Required
- **YOLOv8n-seg**: Pre-converted RKNN model (✅ available)
  - Detects: vehicles (car, truck, bus, motorcycle, bicycle) + potholes/hazards
  - Output: bounding boxes + segmentation masks
  - NPU: 1.5 TOPS @ 15 Hz
- **PP-LiteSeg**: Need ONNX → RKNN conversion on x86_64 PC
  - Detects: road, lane, background (semantic segmentation)
  - Output: per-pixel class labels
  - NPU: 1.0 TOPS @ 15 Hz

### Configuration
```bash
# Configuration (set in launch environment)
export STEREO_YOLO_MODEL="selfdrive/modeld/models/yolov8n_seg_rk3588.rknn"
export STEREO_YOLO_FORMAT="yolov8"
export STEREO_PPLITESEG_MODEL="selfdrive/modeld/models/pp_liteseg_rk3588.rknn"
export STEREO_REFERENCE_CAMERA="left"
```

### Implementation Tasks
1. Extend `yolo_rknn.py` to parse segmentation masks (not just bboxes)
2. Add PP-LiteSeg RKNN wrapper in stereod
3. Implement 3D projection using depth map + masks
4. Add SORT tracking for stable trackIds
5. Update `stereoObjects` cereal schema
6. Classify objects by 3D properties (height > 1m = vehicle, ground blob = pothole)

### References
- Design doc: `selfdrive/stereod/DESIGN.md`
- Current code: `selfdrive/stereod/stereod.py`
- YOLO detector: `selfdrive/modeld/vision/yolo_rknn.py`
- RKNN conversion: `tools/rknn/`
