# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

> Think carefully and implement the most concise solution that changes as little code as possible.

## Project Overview

**EnhancedOpenPilot** is a fork of [openpilot](https://github.com/commaai/openpilot) - an open-source driver assistance system. This fork focuses on **RK3588 hardware bring-up** with NPU acceleration for neural network inference and the **BrownPanda** Chinese EV framework.

- **Python**: 3.11 - 3.12 (required, see pyproject.toml)
- **Main branch for PRs**: `dev/main`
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

openpilot is an **operating system for robotics** organized as a real-time process tree. All inter-process communication via Cap'n Proto/msgq pub-sub messaging (no direct function calls between processes).

### Directory Structure
- **`selfdrive/`** - Real-time autonomous driving processes (100Hz control loop)
  - `controls/controlsd.py` - Main control loop (steering, acceleration)
  - `controls/lib/eop_*.py` - EOP controller modules (DEC, LQR, TJA, TSC, etc.)
  - `car/` - Vehicle-specific interfaces and CAN protocols
  - `modeld/` - Neural network inference (supercombo vision model)
  - `camerad/` - Camera pipeline (RGA acceleration on RK3588)
  - `stereod/` - Stereo depth + object detection (YOLOv8n-seg + PP-LiteSeg)
  - `trackd/` - Multi-object tracking
  - `predictd/` - Trajectory prediction
  - `pathd/` - Path planning
  - `externald/` - External perception input (alternative to internal modeld/stereod)
  - `locationd/` - GPS, pose estimation, calibration, torque estimation
  - `gridd/`, `groundd/` - Occupancy grid and ground plane estimation
  - `mapd/` - OSM map data for curve speed control
  - `ui/` - Driver-facing UI (C++ Qt)
- **`system/`** - Device services
  - `manager/process_config.py` - **Central process registry** (all managed processes defined here)
  - `manager/manager.py` - Process lifecycle management
  - `hardware/` - Hardware abstraction layer and daemon
- **`common/`** - Shared utilities (params, transformations, Kalman filters)
  - `hardware/rk3588/` - RK3588-specific hardware implementation
  - `hardware/pcie/` - PCIe accelerator implementation
- **`cereal/`** - Cap'n Proto message schemas (`log.capnp`, `car.capnp`, `custom.capnp`)
- **`tools/`** - Development utilities (`rknn/` for model conversion, `replay/` for integration testing)
- **Key submodules**: `msgq_repo/` (message queue), `rednose_repo/` (Kalman filter), `opendbc/` (CAN protocols)

### Process Architecture

The process registry is in `system/manager/process_config.py`. Processes are enabled/disabled via param toggles at runtime.

**Two perception modes** (mutually exclusive, controlled by `EOPExternalPerceptionEnabled`):
- **Internal**: camerad → modeld + stereod + trackd + predictd (on-device NPU inference)
- **External**: externald (receives perception data from external ECU via network)

**NPU Budget** (RK3588 main NPU: 6 TOPS total):
- modeld (vision + policy): 3.5 TOPS @ 20 Hz
- stereod YOLOv8n-seg: 1.5 TOPS @ 15 Hz
- stereod PP-LiteSeg: 1.0 TOPS @ 15 Hz
- driverd, leftd, rightd: offloaded to PCIe accelerator (~3 TOPS separate budget)

### EOP Subsystem Toggle Pattern

All EOP subsystems use the `EOP<Feature>Enabled` param pattern (see `process_config.py`):
- `EOPExternalPerceptionEnabled` - switches between internal/external perception
- `EOPStereoEnabled`, `EOPTrackEnabled`, `EOPPredictEnabled`, `EOPGridEnabled`, `EOPGroundEnabled`
- `EOPLeftCameraEnabled`, `EOPRightCameraEnabled`
- Controller toggles: `EOPDECEnabled`, `EOPLQREnabled`, `EOPTJAEnabled`, etc.

UI toggles in `selfdrive/ui/qt/offroad/eop_panel.cc` using `ParamControl` pattern.

## Essential Commands

### Setup
```bash
./tools/ubuntu_setup.sh           # Install Ubuntu system dependencies
pip install -e ".[dev,testing]"   # Install Python dependencies
```

### Build
```bash
scons -u -j$(nproc)      # Build after C++/schema changes
scons --minimal           # Minimal build (no tests/tools, faster iteration)
scons --asan              # Build with AddressSanitizer
scons --ubsan             # Build with UndefinedBehaviorSanitizer
scons --coverage          # Build with test coverage instrumentation
```

### RK3588 Model Conversion (must run on x86_64 PC)
```bash
cd tools/rknn/
./convert_detection_models.sh     # Converts ONNX → .rknn for NPU
# Copy .rknn files to device: selfdrive/modeld/models/
```

### Testing
```bash
pytest                        # Run all tests (auto-parallelized via pytest-xdist)
pytest -m "not slow"          # Fast iteration (skip slow tests)
pytest --lf                   # Re-run last failures
pytest path/to/test.py        # Run specific test
pytest path/to/test.py -k "test_name"  # Run specific test function
```

Test config in `pyproject.toml` - tests auto-discover from `common/`, `selfdrive/`, `system/`, `tools/`. Uses `-n auto --dist=loadgroup` for parallel execution.

### Linting
```bash
./scripts/lint/lint.sh --fast   # Quick lint (ruff only)
./scripts/lint/lint.sh          # Full lint (ruff + mypy + codespell)
ruff format .                   # Format code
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

### Key Patterns
- **Real-time**: Fixed-rate control loops (DT_CTRL = 0.01s / 100Hz)
- **Messaging**: Pub-sub via Cap'n Proto/msgq (no direct function calls between processes)
- **Parameters**: Use `common/params.py` for persistent storage across restarts
- **Car abstraction**: Interface pattern - car-specific classes inherit from base in `selfdrive/car/`
- **State machines**: See `selfdrived/state.py` for driving state transitions
- **EOP controllers**: `eop_` prefix, instantiated in `controlsd.py`, toggled via `EOP<Feature>Enabled` params

## Testing Requirements

- **Test location**: Collocated with source (`selfdrive/test/`, `system/tests/`, `common/tests/`)
- **Test naming**: `test_<feature>.py`
- **Long tests**: Mark with `@pytest.mark.slow`
- **Device tests**: Mark with `@pytest.mark.tici`
- **Integration**: Use route replays in `tools/replay/` for end-to-end tests
- **No mocks**: Use real hardware or simulation (never mock services)
- **Verbose**: Tests must be verbose for debugging

## Commit & PR Guidelines

- **Style**: Conventional commits - `feat(scope): message`, `fix(scope): message`
- **Squash**: Clean up WIP commits before PR
- **PR description**: Include summary, validation steps (tests, replays), link issues
- **UI/vision changes**: Add screenshots or route logs
- **Hardware**: Call out assumptions or calibration needs

## Project-Specific Patterns

### Module Organization
- Shared code in `common/`
- Vehicle-specific code in `selfdrive/car/{brand}/`
- RK3588-specific code in `common/hardware/rk3588/`
- PCIe accelerator code in `common/hardware/pcie/`
- Hardware abstraction in `system/hardware/`

### Message Schemas (cereal)
- Regenerate bindings after schema changes: `scons -u -j$(nproc)`
- Schema files: `log.capnp`, `car.capnp`, `custom.capnp`
- Python bindings auto-generated in `cereal/messaging/`

### RK3588 Hardware
- NPU: 3 cores x 2 TOPS = 6 TOPS total, requires ONNX → RKNN conversion on x86_64
- RGA (Raster Graphics Accelerator) for camera pipeline
- PCIe accelerator for driverd (driver monitoring) - frees up main NPU
- Hardware abstraction in `common/hardware/rk3588/`

### Stereod Enhancement
Design doc with full architecture: `selfdrive/stereod/DESIGN.md`
- YOLOv8n-seg for vehicle/hazard instance segmentation
- PP-LiteSeg for road/lane semantic segmentation
- SORT tracking for temporal consistency
- Stereo depth for 3D projection

### Safety-Critical Development
- openpilot is ALPHA QUALITY research software
- Safety model lives in `panda` (written in C)
- Route replay system in `tools/replay/`

## SUB-AGENTS FOR CONTEXT OPTIMIZATION

### 1. Always use the file-analyzer sub-agent when asked to read files
Provides concise, actionable summaries that preserve essential information while reducing context usage.

### 2. Always use the code-analyzer sub-agent when asked to search code, analyze code, research bugs, or trace logic flow
Expert in code analysis, logic tracing, and vulnerability detection.

### 3. Always use the test-runner sub-agent to run tests and analyze results
Captures full test output for debugging while keeping main conversation clean and focused.

## Philosophy

### Error Handling
- **Fail fast** for critical configuration
- **Log and continue** for optional features
- **Graceful degradation** when external services unavailable

### Testing
- Always use the test-runner agent to execute tests
- Do not use mock services for anything ever
- If a test fails, check if the test is structured correctly before refactoring the codebase
- Tests must be verbose for debugging

## Tone and Behavior

- Criticism is welcome. Tell me when I am wrong or mistaken
- Tell me if there is a better approach than the one I am taking
- Tell me if there is a relevant standard or convention that I appear to be unaware of
- Be skeptical and concise
- Do not flatter or give compliments unless specifically asked for judgement
- Feel free to ask many questions. If you are in doubt of my intent, don't guess. Ask

## ABSOLUTE RULES

- **NO PARTIAL IMPLEMENTATION** - Complete features fully
- **NO SIMPLIFICATION** - No "this is simplified stuff for now" comments
- **NO CODE DUPLICATION** - Check existing codebase to reuse functions and constants. Read files before writing new functions
- **NO DEAD CODE** - Either use or delete from codebase completely
- **IMPLEMENT TEST FOR EVERY FUNCTION**
- **NO CHEATER TESTS** - Tests must be accurate, reflect real usage, and be designed to reveal flaws
- **NO INCONSISTENT NAMING** - Read existing codebase naming patterns
- **NO OVER-ENGINEERING** - Don't add unnecessary abstractions when simple functions would work
- **NO MIXED CONCERNS** - Proper separation of layers
- **NO RESOURCE LEAKS** - Close connections, clear timeouts, remove event listeners, clean up file handles
