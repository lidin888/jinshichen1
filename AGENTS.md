# EnhancedOpenpilot Development Guide

EnhancedOpenpilot is a community build of comma's openpilot tuned for EnhancedPilot devices. It adds RK3588 acceleration, multi-camera fusion, and a refreshed EP controller stack while staying install-compatible with upstream openpilot.

## Project Overview

EnhancedOpenpilot (EOP) is an open-source driver assistance system that extends comma's openpilot with:
- **RK3588 NPU acceleration** (6 TOPS) for enhanced perception
- **Multi-camera fusion** combining stereo depth with side-camera fusion for 360° context
- **EnhancedPilot (EP) controllers** for improved longitudinal and lateral control
- **Drop-in compatibility** with upstream openpilot installation process

## Technology Stack

### Core Technologies
- **Python 3.11-3.12**: Primary development language
- **C++17**: Performance-critical components and safety code
- **SCons**: Build system with cross-platform support
- **Cap'n Proto**: High-performance messaging framework
- **Qt5**: User interface framework
- **ONNX**: Neural network model format

### Key Dependencies
- **Computer Vision**: OpenCV, libyuv for image processing
- **Machine Learning**: ONNX Runtime, numpy for model inference
- **Controls**: acados for MPC optimization, casadi for symbolic computation
- **Hardware**: libusb, spidev for device communication
- **Networking**: zmq, aiohttp for inter-process communication

## Architecture

### Directory Structure
```
EnhancedOpenpilot/
├── cereal/           # Messaging definitions and generated code
├── common/           # Shared utilities and libraries
├── selfdrive/        # Core driving functionality
│   ├── modeld/      # Neural network perception
│   ├── stereod/     # Stereo depth perception (EP2+)
│   ├── leftd/       # Left camera perception (EP2 Pro+)
│   ├── rightd/      # Right camera perception (EP2 Pro+)
│   ├── pathd/       # Path planning and lateral control
│   ├── controls/    # Longitudinal and lateral control
│   ├── locationd/   # Localization and mapping
│   ├── sensord/     # Sensor data processing
│   ├── trackd/      # Multi-object tracking and fusion
│   └── ui/          # User interface
├── system/          # System services and hardware abstraction
│   ├── manager/     # Process orchestration
│   ├── loggerd/     # Data logging
│   ├── camerad/     # Camera management
│   └── hardware/    # Hardware-specific code
├── opendbc/         # CAN database and car interfaces
├── tools/           # Development and debugging tools
│   ├── cabana/      # CAN message analysis
│   ├── replay/      # Route replay and debugging
│   └── plotjuggler/ # Log visualization
└── third_party/     # External dependencies
```

### Key Components

#### Perception Pipeline
- **modeld**: Forward-facing camera neural network processing
- **stereod**: Stereo depth perception (EP2+)
- **leftd/rightd**: Side camera perception (EP2 Pro+)
- **trackd**: Multi-object tracking and fusion
- **plated**: License plate detection (RKNN optimized)

#### Control Systems
- **pathd**: Path planning with Smart Offset Control (SOC)
- **controls**: Longitudinal and lateral MPC controllers
- **DEC**: Dynamic Experimental Controller for adaptive ACC
- **RED**: Road Edge Detection for safety

#### System Services
- **manager**: Process lifecycle management
- **loggerd**: Data recording and upload
- **camerad**: Camera capture and preprocessing
- **sensord**: IMU and sensor fusion

## Build System

### Build Commands
```bash
# Full build
scons -u -j$(nproc)

# Minimal build (no tests/tools)
scons -u --minimal

# Build with specific options
scons -u --asan          # Address sanitizer
scons -u --ubsan         # Undefined behavior sanitizer
scons -u --coverage      # Test coverage
scons -u --clazy         # Static analysis
```

### Platform Support
- **aarch64**: Native builds for EnhancedPilot devices (RK3588)
- **x86_64**: Development builds for Linux hosts
- **Darwin**: macOS development support

### RK3588 Optimizations
- **NPU acceleration**: 6 TOPS for model inference
- **DMA-BUF**: Zero-copy camera data sharing
- **MPP integration**: Hardware video encoding
- **RGA library**: 2D graphics acceleration

## Testing Strategy

### Test Configuration
The project uses pytest with a comprehensive configuration in `pyproject.toml`:
- **Parallel testing**: `pytest -n auto` for distributed execution
- **Test markers**: `slow`, `tici`, `skip_tici_setup` for selective testing
- **Coverage reporting**: Integrated with build system
- **Mock environments**: Clean test isolation with `conftest.py`

### Test Categories
```bash
# Run all tests
pytest

# Skip slow tests
pytest -m "not slow"

# Device-specific tests
pytest -m tici

# Parallel testing
pytest -n auto

# Run specific test categories
pytest common/          # Common utilities
pytest selfdrive/       # Core driving functionality
pytest system/          # System services
pytest tools/           # Development tools
```

### Test Types
- **Unit tests**: Component-level testing with mocked dependencies
- **Integration tests**: Service interaction testing
- **Process replay**: Route-based regression testing using recorded data
- **Hardware-in-the-loop**: Real hardware validation on target devices
- **Performance tests**: Latency and throughput validation

### Test Structure
```
Test files follow naming convention: test_*.py
Key test directories:
- common/tests/         # Shared utility tests
- selfdrive/*/tests/    # Component-specific tests
- system/*/tests/       # System service tests
- opendbc/*/tests/      # CAN and car interface tests
- tools/*/tests/        # Development tool tests
```

## Development Workflow

### Setup
```bash
# 1. Clone repository
git clone https://github.com/commaai/openpilot.git
cd openpilot

# 2. Run setup script
tools/op.sh setup

# 3. Activate Python environment
source .venv/bin/activate

# 4. Build
scons -u -j$(nproc)
```

### Development Tools
- **cabana**: CAN message analysis and plotting
  ```bash
  # Analyze CAN messages from a route
  tools/cabana/cabana <route-name>
  
  # Demo mode with sample data
  tools/cabana/cabana --demo
  ```

- **replay**: Route replay and debugging
  ```bash
  # Replay a driving session
  tools/replay/replay <route-name>
  
  # Use demo route
  tools/replay/replay --demo
  ```

- **plotjuggler**: Log visualization
  ```bash
  # Stream data from replay
  tools/plotjuggler/juggle.py --stream
  ```

### Code Quality
- **ruff**: Python linting and formatting (configured in pyproject.toml)
- **mypy**: Type checking with strict configuration
- **codespell**: Spell checking with custom word lists
- **pre-commit**: Git hooks for quality gates
- **clang-tidy**: C++ static analysis

### Code Style Guidelines
- **Python**: Follow ruff configuration in pyproject.toml
- **C++**: C++17 standard with clang-format enforcement
- **Line length**: 160 characters for Python, varies for C++
- **Import organization**: Enforced by ruff with module-specific restrictions
- **Type hints**: Required for all Python code, checked by mypy

### Import Conventions
```python
# Use full module paths as enforced by ruff
from openpilot.common.params import Params
from openpilot.system.hardware import HARDWARE
from openpilot.selfdrive.controls.lib.lateral_mpc_lib import LateralMpc
```

## Safety Considerations

### Safety Requirements
1. **Driver override**: Brake pedal or cancel button immediately retakes control
2. **Trajectory limits**: Actuator constraints prevent unsafe maneuvers
3. **ISO 26262 compliance**: Following automotive safety standards
4. **MISRA C:2012**: Strict coding guidelines for safety-critical code

### Validation Process
- Software-in-the-loop testing with simulated environments
- Hardware-in-the-loop validation on real hardware
- In-vehicle testing before releases
- Continuous monitoring and data collection
- Process replay validation against recorded scenarios

### Safety-Critical Components
- **safety**: Safety monitoring and enforcement
- **controls**: Control algorithms with safety bounds
- **pathd**: Path planning with safety constraints
- **locationd**: Localization with fault detection

## Product Tiers

| Feature | EP2 SE | EP2 | EP2 Pro | EP2 ProMax |
|---------|:-------:|:----:|:--------:|:-----------:|
| RK3588 NPU | ✅ | ✅ | ✅ | ✅ |
| DEC/RED Controllers | ✅ | ✅ | ✅ | ✅ |
| Stereo Depth | ❌ | ✅ | ✅ | ✅ |
| 360° Awareness | ❌ | ❌ | ✅ | ✅ |
| PCIe Expansion | ❌ | ❌ | ✅ | ✅ |
| Hailo8 Accelerator | ❌ | ❌ | ❌ | ✅ |

## Key Enhancements

### Enhanced Controllers
- **DEC**: Dynamic Experimental Controller with Kalman filtering
- **RED**: Road Edge Detection for lane change safety
- **SOC**: Smart Offset Control for lateral positioning

### Multi-Camera Fusion
- Stereo depth estimation
- Side camera integration
- 360° situational awareness
- YOLOv8 + PP-LiteSeg perception pipeline

### Hardware Acceleration
- RK3588 NPU utilization
- DMA-BUF zero-copy data flow
- Optimized memory management
- Hardware video encoding

## Contributing Guidelines

### Pull Request Requirements
- Clear stated purpose
- Every line contributes to the goal
- Verification and testing documentation
- Performance benchmarks for optimizations
- CI test passage

### What Gets Merged
- Simple, well-tested bug fixes
- Car model/brand ports
- Code cleanup and refactoring
- Documentation improvements

### What Doesn't Get Merged
- Style changes without functional improvement
- Large PRs (>500 lines)
- UI design changes
- New features without clear justification
- Code with negative expected value

## Deployment

### Installation
```bash
# During EnhancedPilot device setup, use:
bash <(curl -fsSL <enhanced-pilot-url>)
```

### Branches
- **release3**: Stable release (enhancedpilot.ai)
- **release3-staging**: Pre-release testing
- **nightly**: Development builds (nightly.enhancedpilot.ai)
- **nightly-dev**: Experimental features (dev.enhancedpilot.ai)
- **master**: Main development branch

## Security Notes

This is **alpha quality software for research purposes only**. Users are responsible for:
- Complying with local laws and regulations
- Maintaining driver alertness at all times
- Understanding system limitations
- No warranty is expressed or implied

For detailed safety information, see [docs/SAFETY.md](docs/SAFETY.md).

## Development Environment Variables

```bash
# Core environment variables
export OPENPILOT_PREFIX=""          # Test isolation prefix
export LOG_ROOT="/data/media/0/realdata"  # Log storage location
export PARAMS_ROOT="/data/params"   # Parameter storage
export COMMA_CACHE="/tmp/comma_download_cache"  # Download cache

# Development flags
export ZMQ=1                          # Use ZMQ instead of MSGQ
export SCONS_PROGRESS=1               # Show build progress
export SCONS_CACHE_DIR=".scons_cache"  # Build cache location
```

## Common Development Tasks

### Adding a New Car Model
1. Add platform definition to `opendbc/car/<brand>/`
2. Implement car interface in `selfdrive/car/<brand>/`
3. Add tests in `opendbc/car/<brand>/tests/`
4. Update documentation in `docs/CARS.md`

### Debugging CAN Messages
```bash
# Use cabana for visual analysis
tools/cabana/cabana <route-name>

# Live CAN monitoring from device
cabana --zmq <device-ip>

# Replay CAN messages
tools/replay/can_replay.py <route-name>
```

### Performance Profiling
```bash
# Build with profiling
scons -u --coverage

# Run performance tests
pytest -m "not slow" --durations=10

# Profile specific components
python -m cProfile -o profile.stats <script.py>
```