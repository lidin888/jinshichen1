# EnhancedPilot 🚀

EnhancedPilot is a complete driver assistance platform, specifically designed for modern vehicles with RK3588 acceleration, multi-camera fusion, and an advanced EP controller stack. It provides cutting-edge autonomous driving capabilities while maintaining compatibility with stock driving assistance systems.

**Why drivers choose it**

- Complete driver assistance platform with RK3588 acceleration built into every device.
- Advanced multi-camera awareness combining stereo depth with side-camera fusion for 360° situational context.
- EnhancedPilot (EP) controllers delivering superior longitudinal behavior and lateral safety while maintaining compatibility with stock driving assistance systems.
- Traffic Jam Assist ramp that eases every stop-and-go (0.4 → 1.2 m/s² over 2 s) while keeping the stock cruise tables beyond that window.
- Convoy Mode that locks onto a user-selected lead, lets you keep adjusting cruise speed, and surfaces lane-change/trottle prompts when a manual assist is needed.

**Need something fast?**

- [Get started checklist](#get-started) for installation.
- [Explore hardware capabilities](#technical-specifications) to understand available features.
- [Join the EnhancedPilot community](https://discord.gg/enhancedpilot) if you want help from other users.
- [View supported vehicles](docs/CARS.md) to check compatibility.

---

## Get Started

### Installation Process

1. **Check your device.** EnhancedPilot targets EnhancedPilot devices exclusively, offering various hardware configurations with different capabilities.
2. **Explore capabilities.** EnhancedPilot provides a unified platform with scalable hardware options to match your driving needs and budget.
3. **Install the EnhancedPilot software.** During device setup, use the EnhancedPilot installer:
   ```bash
   # EnhancedPilot installer
   bash <(curl -fsSL https://enhancedpilot.ai/install)
   ```
   For detailed installation guidance, refer to EnhancedPilot documentation.
4. **Verify your car and harness.** Confirm your vehicle in the [supported cars list](docs/CARS.md) and ensure you have the correct car harness for your vehicle.
5. **Join the EnhancedPilot community.** Connect with other EnhancedPilot users, share experiences, and get support in the [EnhancedPilot Discord](https://discord.gg/enhancedpilot).

### Compatibility
- **Hardware**: EnhancedPilot devices (RK3588-based)
- **Software**: Compatible with stock driving assistance systems while providing EnhancedPilot enhancements
- **Vehicles**: 319+ supported car models (see [docs/CARS.md](docs/CARS.md))
- **Return**: Switch back to stock driving assistance anytime by reinstalling from your vehicle's manufacturer system

> EnhancedPilot provides advanced driver assistance capabilities. You can always switch back to your vehicle's stock system by reinstalling the manufacturer software.

---

## Recent Updates

### EnhancedPilot 2.0+ Features
- **RK3588 NPU Acceleration**: 6 TOPS of edge computing power for real-time perception processing
- **Multi-Camera Fusion**: Stereo depth perception combined with side cameras for complete 360° situational awareness  
- **EP Advanced Controllers**: DEC (Dynamic Experimental Controller) with Kalman filtering for smooth longitudinal control
- **Road Edge Detection (RED)**: Enhanced safety for lane changes near drop-offs and road boundaries
- **Smart Offset Control (SOC)**: Stereo-assisted lateral positioning integrated into path planning
- **YOLOv8 + PP-LiteSeg**: State-of-the-art perception pipeline for object detection and segmentation
- **Traffic Jam Assist Ramp**: Configurable hold timer + gentle acceleration release after every stop so bumper gaps stay tight without lunging.
- **Convoy Lead-Follow**: Steering-wheel button locks onto a tracked lead, provides lane-change hints (signal/torque/BSM), and suppresses NOO offsets until you exit the mode.

### Performance Improvements
- Zero-copy camera data sharing with DMA-BUF optimization
- Hardware video encoding with MPP integration for efficient processing
- Optimized memory management specifically tuned for RK3588 platform
- Real-time multi-object tracking and sensor fusion across all camera inputs

---

## See It Driving

<table>
  <tr>
    <td><a href="https://youtu.be/NmBfgOanCyk" title="EnhancedPilot in action - Video By Greer Viau"><img src="https://github.com/EnhancedPilot/EnhancedPilot/assets/8762862/2f7112ae-f748-4f39-b617-fabd689c3772"></a></td>
    <td><a href="https://youtu.be/VHKyqZ7t8Gw" title="Multi-camera fusion demonstration - Video By Logan LeGrand"><img src="https://github.com/EnhancedPilot/EnhancedPilot/assets/8762862/92351544-2833-40d7-9e0b-7ef7ae37ec4c"></a></td>
    <td><a href="https://youtu.be/SUIZYzxtMQs" title="Daily driving with EnhancedPilot - A drive to Taco Bell"><img src="https://github.com/EnhancedPilot/EnhancedPilot/assets/8762862/05ceefc5-2628-439c-a9b2-89ce77dc6f63"></a></td>
  </tr>
</table>

---

## Stock Systems vs EnhancedPilot

| Capability | Stock Systems | **EnhancedPilot** |
|------------|:---------:|:---------------------:|
| RK3588 edge accelerator | ❌ | ✅ |
| Multi-camera fusion (stereo + lateral) | ❌ | ✅ |
| EP longitudinal controllers (DEC) | ❌ | ✅ |
| Smart lateral offset (SOC) | ❌ | ✅* |
| Stereo depth + YOLOv8 perception | ❌ | ✅* |
| External buzzer + CAN annunciation | ❌ | ✅ |

*Available with multi-camera hardware configurations.

---

## Controller Highlights

### Universal Features

| Feature | Description | Status |
|---------|-------------|--------|
| **DEC** | Dynamic Experimental Controller: adaptive ACC ↔ blended switching with Kalman filtering | ✅ Shipping |
| **RED** | Road Edge Detection to guard lane changes near drop-offs | ✅ Shipping |
| **Trip Tracking** | Distance, drive counter, and engagement ratios exposed via params | ✅ Shipping |
| **External Buzzer** | CAN-based audible alerts via `soundd` shim | ✅ Shipping |

### Premium Features

| Feature | Description | Availability | Status |
|---------|-------------|--------------|--------|
| **SOC** | Smart lateral offset integrated into `pathd` | Multi-camera configurations | ✅ Embedded |
| **Stereo Depth** | YOLOv8 + PP-LiteSeg stereo perception pipeline | Multi-camera configurations | ✅ stereod |
| **360° Awareness** | Blind spot plus lane change safety envelope | Multi-camera configurations | ✅ Surround coverage |

---

## Technical Specifications

### Hardware Acceleration
- **RK3588 NPU**: 6 TOPS neural processing unit
- **Memory**: 8GB LPDDR4X with optimized bandwidth
- **Storage**: 256GB+ with high-speed NVMe support
- **Connectivity**: USB-C, OBD-II, 4G LTE (premium configurations), WiFi 6, Bluetooth 5.0

### Performance Metrics
- **Perception Latency**: <50ms end-to-end processing
- **Control Frequency**: 100Hz lateral, 50Hz longitudinal
- **Camera Pipeline**: 3-camera simultaneous processing at 20fps
- **Memory Usage**: Optimized for <4GB runtime footprint
- **Power Consumption**: <15W under full load

---

## Architecture Highlights

- **RK3588 NPU:** 6 TOPS processing power running `modeld` + `stereod` with YOLOv8 + PP-LiteSeg perception pipeline.
- **PCIe accelerator:** Additional +3 TOPS dedicated to `leftd` and `rightd` processing on multi-camera configurations.
- **Hailo8 co-processor:** Extra edge capacity for advanced perception models and future enhancements on premium hardware configurations.
- **Multi-camera fusion:** Advanced `trackd → pathd` integration delivering consistent 360° situational awareness.
- **Enhanced path planning:** `pathd` integrates SOC for stereo-assisted lateral control and positioning.

---

## EnhancedPilot Branches

| Branch | Install URL | Description |
|--------|-------------|-------------|
| `release3` | https://enhancedpilot.ai | Stable EnhancedPilot release |
| `release3-staging` | https://staging.enhancedpilot.ai | Pre-release testing |
| `nightly` | https://nightly.enhancedpilot.ai | Bleeding-edge development builds |
| `nightly-dev` | https://dev.enhancedpilot.ai | Experimental features and testing |
| `feature-preview` | https://preview.enhancedpilot.ai | Early access to upcoming features |

---

## Development Setup

### Quick Start for EnhancedPilot Development
```bash
# Clone and setup
git clone https://github.com/EnhancedPilot/EnhancedPilot.git
cd enhancedpilot
tools/ep.sh setup
source .venv/bin/activate

# Build with RK3588 optimizations
scons -u -j$(nproc)
```

### Resources
- Join the [EnhancedPilot community Discord](https://discord.gg/enhancedpilot) for support
- Review [CONTRIBUTING](docs/CONTRIBUTING.md) and the [tooling directory](tools/)
- Study EnhancedPilot architecture in [docs/design/](docs/design/)
- Browse the [EnhancedPilot wiki](https://github.com/EnhancedPilot/EnhancedPilot/wiki)
- RK3588 optimization guides in [docs/optimizations/](docs/optimizations/)

### Career Opportunities
- Want to work on autonomous driving full-time? Explore career opportunities in the autonomous vehicle industry

---

## Troubleshooting & Support

### Common Issues
- **Installation Problems**: Ensure device is on latest firmware and has stable internet connection
- **Camera Issues**: Check camera connections and clean lenses for optimal performance
- **CAN Communication**: Verify car harness connection and vehicle compatibility
- **Performance**: Monitor thermal throttling under heavy loads

### Getting Help
- **Discord**: Join [EnhancedPilot community Discord](https://discord.gg/enhancedpilot) for real-time support from other users
- **Documentation**: Check EnhancedPilot documentation for detailed guides and technical information
- **GitHub Issues**: Report bugs and request features on our issue tracker
- **Wiki**: Browse community knowledge on the [EnhancedPilot wiki](https://github.com/EnhancedPilot/EnhancedPilot/wiki)

### Advanced Support
- **Developer Tools**: Use [cabana](tools/cabana/) for CAN analysis and debugging
- **Route Replay**: Analyze driving sessions with [replay tools](tools/replay/)
- **Performance Profiling**: Monitor system resources and optimization opportunities

---

## Safety & Testing

- EnhancedPilot maintains [ISO26262](https://en.wikipedia.org/wiki/ISO_26262) safety standards—see [SAFETY.md](docs/SAFETY.md).
- Continuous integration runs comprehensive tests on every commit.
- Safety-critical firmware follows rigorous development standards and testing protocols.
- Hardware-in-the-loop safety tests ensure reliable operation across all supported vehicles.
- Nightly builds undergo extensive validation testing for quality assurance.

---

## Data & Privacy

<details>
<summary>User data and EnhancedPilot account</summary>

By default, EnhancedPilot uploads drive data to EnhancedPilot servers and exposes it through [EnhancedPilot connect](https://connect.enhancedpilot.ai/).

You can disable data collection at any time. Logged channels include road-facing cameras, CAN, GPS, IMU, magnetometer, thermal sensors, crash telemetry, and OS logs. Driver-facing camera and microphone remain opt-in.

Using EnhancedPilot implies agreement with the [EnhancedPilot Privacy Policy](https://enhancedpilot.ai/privacy). EnhancedPilot may retain data to train better models—it’s on the user to comply with local regulations.

</details>

---

## License

<details>
<summary>MIT Licensed</summary>

EnhancedPilot ships under the MIT license unless otherwise noted.

Any user of this software shall indemnify and hold harmless EnhancedPilot, Inc. and its directors, officers, employees, agents, stockholders, affiliates, subcontractors and customers from and against all allegations, claims, actions, suits, demands, damages, liabilities, obligations, losses, settlements, judgments, costs and expenses (including without limitation attorneys’ fees and costs) arising from use of this software.

**THIS IS ALPHA QUALITY SOFTWARE FOR RESEARCH PURPOSES ONLY. THIS IS NOT A PRODUCT.**

**YOU ARE RESPONSIBLE FOR COMPLYING WITH LOCAL LAWS AND REGULATIONS.**

**NO WARRANTY EXPRESSED OR IMPLIED.**

</details>

---

## Advanced Driver Assistance Platform

EnhancedPilot represents a complete modern driver assistance platform built with cutting-edge technology. For documentation and community support:

- EnhancedPilot documentation: Check our comprehensive docs for feature-specific information
- Community support: [discord.gg/enhancedpilot](https://discord.gg/enhancedpilot) for EnhancedPilot user community
- Contributing: Review [docs/CONTRIBUTING.md](docs/CONTRIBUTING.md) for development guidelines
- Technical reference: [docs.enhancedpilot.ai](https://docs.enhancedpilot.ai) for detailed technical documentation
- Stock installer: Reinstall your vehicle's manufacturer software to return to stock system
