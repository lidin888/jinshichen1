# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

> Think carefully and implement the most concise solution that changes as little code as possible.

## Project Overview

**NagasPilot** is a fork of [openpilot](https://github.com/commaai/openpilot) - an open-source driver assistance system that upgrades 275+ supported cars with adaptive cruise control, lane keeping, and autonomous driving features. This fork focuses on **RK3588 hardware bring-up** with NPU acceleration for neural network inference.

- **Main branch for PRs**: `C3L`
- **Current development**: Multi-camera tracking, prediction, and STARD control integration
- **Safety-critical**: Follows ISO26262 automotive functional safety standards

## Architecture

openpilot is an **operating system for robotics** organized as a real-time process tree:

- **`selfdrive/`** - Real-time autonomous driving processes (100Hz control loop)
  - `controlsd.py` - Main control loop (steering, acceleration)
  - `car/` - Vehicle-specific interfaces and CAN protocols
  - `modeld/` - Neural network inference (vision models)
  - `locationd/` - GPS and pose estimation
  - `ui/` - Driver-facing UI
- **`nagaspilot/`** - RK3588-specific overrides (NPU inference, RGA camera pipeline)
- **`system/`** - Device services (manager, logger, hardware daemons)
- **`common/`** - Shared utilities (params, transformations, Kalman filters)
- **`cereal/`** - Cap'n Proto message schemas for inter-process communication
- **Key submodules**: `msgq_repo/` (message queue), `rednose_repo/` (Kalman filter), `opendbc_repo/` (CAN protocols)

**Communication**: All inter-process communication via Cap'n Proto/msgq pub-sub messaging.

## Essential Commands

### Setup
```bash
pip install -e ".[dev,testing]"
```

### Build
```bash
# Build after C++/schema changes
scons -u -j$(nproc)

# CRITICAL: RK3588 model conversion (must run on x86_64 PC before deployment)
python3 tools/rknn/convert_models.py  # Converts ONNX → .rknn for NPU
# Copy .rknn files to device: selfdrive/modeld/models/
# See selfdrive/modeld/models/README_RKNN.md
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
- RK3588-specific code in `nagaspilot/`
- Hardware-specific code in `system/hardware/`
- Tests collocated with source

### Message Schemas (cereal)
- Regenerate bindings after schema changes: `scons -u -j$(nproc)`
- Schema files: `log.capnp`, `car.capnp`, `custom.capnp`
- Python bindings auto-generated in `cereal/messaging/`

### RK3588 Hardware
- NPU (Neural Processing Unit) for RKNN inference
- Requires model conversion on x86_64 before deployment
- RGA (Raster Graphics Accelerator) for camera pipeline
- Special camera pipeline in `nagaspilot/selfdrive/camerad/`

### Safety-Critical Development
- openpilot is ALPHA QUALITY research software
- Safety model lives in `panda` (written in C)
- Continuous testing in "testing closet" with 10 real devices
- Route replay system in `tools/replay/`
- Follow ISO26262 automotive functional safety guidelines
