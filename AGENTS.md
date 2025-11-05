# EnhancedOpenpilot Development Guide

EnhancedOpenpilot is a community build of comma's openpilot tuned for comma 3/3X devices. It adds RK3588 acceleration, multi-camera fusion, and a refreshed EOP controller stack while staying install-compatible with upstream openpilot.

## Project Overview

EnhancedOpenpilot (EOP) is an open-source driver assistance system that extends comma's openpilot with:
- **RK3588 NPU acceleration** (6 TOPS) for enhanced perception
- **Multi-camera fusion** combining stereo depth with side-camera fusion for 360° context
- **EnhancedOpenpilot (EOP) controllers** for improved longitudinal and lateral control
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
│   ├── pathd/       # Path planning and lateral control
│   ├── controls/    # Longitudinal and lateral control
│   ├── locationd/   # Localization and mapping
│   ├── sensord/     # Sensor data processing
│   └── ui/          # User interface
├── system/          # System services and hardware abstraction
│   ├── manager/     # Process orchestration
│   ├── loggerd/     # Data logging
│   ├── camerad/     # Camera management
│   └── hardware/    # Hardware-specific code
├── opendbc/         # CAN database and car interfaces
├── tools/           # Development and debugging tools
└── third_party/     # External dependencies
```

### Key Components

#### Perception Pipeline
- **modeld**: Forward-facing camera neural network processing
- **stereod**: Stereo depth perception (EOP2+)
- **leftd/rightd**: Side camera perception (EOP2 Pro+)
- **trackd**: Multi-object tracking and fusion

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
- **aarch64**: Native builds for comma 3/3X devices (RK3588)
- **x86_64**: Development builds for Linux hosts
- **Darwin**: macOS development support

### RK3588 Optimizations
- **NPU acceleration**: 6 TOPS for model inference
- **DMA-BUF**: Zero-copy camera data sharing
- **MPP integration**: Hardware video encoding
- **RGA library**: 2D graphics acceleration

## Testing Strategy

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
```

### Test Types
- **Unit tests**: Component-level testing
- **Integration tests**: Service interaction testing
- **Process replay**: Route-based regression testing
- **Hardware-in-the-loop**: Real hardware validation
- **Performance tests**: Latency and throughput validation

### Continuous Integration
- Automated testing on every commit
- Multi-platform build verification
- Safety-critical code analysis
- Route replay validation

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
- **replay**: Route replay and debugging
- **plotjuggler**: Log visualization
- **joystick**: Manual vehicle control
- **sim**: Simulation environment

### Code Quality
- **ruff**: Python linting and formatting
- **mypy**: Type checking
- **codespell**: Spell checking
- **pre-commit**: Git hooks for quality gates

## Safety Considerations

### Safety Requirements
1. **Driver override**: Brake pedal or cancel button immediately retakes control
2. **Trajectory limits**: Actuator constraints prevent unsafe maneuvers
3. **ISO 26262 compliance**: Following automotive safety standards
4. **MISRA C:2012**: Strict coding guidelines for safety-critical code

### Validation Process
- Software-in-the-loop testing
- Hardware-in-the-loop validation
- In-vehicle testing before releases
- Continuous monitoring and data collection

## Product Tiers

| Feature | EOP2 SE | EOP2 | EOP2 Pro | EOP2 ProMax |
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
# During comma device setup, use:
bash <(curl -fsSL <enhanced-openpilot-url>)
```

### Branches
- **release3**: Stable release (openpilot.comma.ai)
- **release3-staging**: Pre-release testing
- **nightly**: Development builds
- **master**: Main development branch

## Security Notes

This is **alpha quality software for research purposes only**. Users are responsible for:
- Complying with local laws and regulations
- Maintaining driver alertness at all times
- Understanding system limitations
- No warranty is expressed or implied

For detailed safety information, see [docs/SAFETY.md](docs/SAFETY.md).