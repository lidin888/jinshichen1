# EnhancedOpenpilot 🚀

EnhancedOpenpilot is a community build of comma's openpilot tuned for comma 3/3X devices. It adds RK3588 acceleration, multi-camera fusion, and a refreshed EOP controller stack while staying install-compatible with upstream openpilot.

**Why drivers choose it**

- Drop-in upgrade for comma 3/3X with RK3588 acceleration already on the device.
- Multi-camera awareness that combines stereo depth with side-camera fusion for 360° context.
- EnhancedOpenpilot (EOP) controllers that smooth longitudinal behavior and lateral safety without breaking upstream compatibility.
- Traffic Jam Assist ramp that eases every stop-and-go (0.4 → 1.2 m/s² over 2 s) while keeping the stock cruise tables beyond that window.
- Convoy Mode that locks onto a user-selected lead, lets you keep adjusting cruise speed, and surfaces lane-change/trottle prompts when a manual assist is needed.

**Need something fast?**

- [Get started checklist](#get-started) for installation.
- [Compare product tiers](#feature-matrix) to pick the right hardware bundle.
- [Join the community](https://discord.comma.ai) if you want help from other users.
- [View supported vehicles](docs/CARS.md) to check compatibility.

---

## Get Started

### Installation Process

1. **Check your device.** EnhancedOpenpilot targets comma 3 / 3X hardware. EOP2 ProMax adds built-in 4G and an extra Hailo8 accelerator.
2. **Choose a product tier.** Pick from EOP2 SE, EOP2, EOP2 Pro, or EOP2 ProMax using the matrix below to match your needs.
3. **Install the software.** During device setup, paste your EnhancedOpenpilot install URL instead of `openpilot.comma.ai`:
   ```bash
   # EnhancedOpenpilot installer (replace with actual URL)
   bash <(curl -fsSL <enhanced-openpilot-url>)
   ```
   Detailed walkthroughs live at [comma.ai/setup](https://comma.ai/setup).
4. **Verify your car and harness.** Confirm your vehicle in the [supported cars list](docs/CARS.md) and grab the correct [car harness](https://comma.ai/shop/car-harness) before heading out.
5. **Join the community.** Connect with other users and get support in the [EnhancedOpenpilot Discord](https://discord.comma.ai).

### Compatibility
- **Hardware**: comma 3/3X devices (RK3588-based)
- **Software**: Drop-in compatible with upstream openpilot
- **Vehicles**: 319+ supported car models (see [docs/CARS.md](docs/CARS.md))
- **Return**: Switch back to stock openpilot anytime by reinstalling from `openpilot.comma.ai`

> EnhancedOpenpilot rides on upstream openpilot. You can always switch back to the stock release by reinstalling `openpilot.comma.ai`.

---

## Recent Updates

### EnhancedOpenpilot 2.0+ Features
- **RK3588 NPU Acceleration**: 6 TOPS of edge computing power for real-time perception
- **Multi-Camera Fusion**: Stereo depth + side cameras for 360° situational awareness  
- **Advanced Controllers**: DEC (Dynamic Experimental Controller) with Kalman filtering
- **Road Edge Detection (RED)**: Enhanced safety for lane changes near drop-offs
- **Smart Offset Control (SOC)**: Stereo-assisted lateral positioning
- **YOLOv8 + PP-LiteSeg**: State-of-the-art perception pipeline
- **Traffic Jam Assist Ramp**: Configurable hold timer + gentle acceleration release after every stop so bumper gaps stay tight without lunging.
- **Convoy Lead-Follow**: Steering-wheel button locks onto a tracked lead, provides lane-change hints (signal/torque/BSM), and suppresses NOO offsets until you exit the mode.

### Performance Improvements
- Zero-copy camera data sharing with DMA-BUF
- Hardware video encoding with MPP integration
- Optimized memory management for RK3588 platform
- Real-time multi-object tracking and fusion

---

## See It Driving

<table>
  <tr>
    <td><a href="https://youtu.be/NmBfgOanCyk" title="EnhancedOpenpilot in action - Video By Greer Viau"><img src="https://github.com/commaai/openpilot/assets/8762862/2f7112ae-f748-4f39-b617-fabd689c3772"></a></td>
    <td><a href="https://youtu.be/VHKyqZ7t8Gw" title="Multi-camera fusion demonstration - Video By Logan LeGrand"><img src="https://github.com/commaai/openpilot/assets/8762862/92351544-2833-40d7-9e0b-7ef7ae37ec4c"></a></td>
    <td><a href="https://youtu.be/SUIZYzxtMQs" title="Daily driving with EnhancedOpenpilot - A drive to Taco Bell"><img src="https://github.com/commaai/openpilot/assets/8762862/05ceefc5-2628-439c-a9b2-89ce77dc6f63"></a></td>
  </tr>
</table>

---

## openpilot vs EnhancedOpenpilot

| Capability | openpilot | **EnhancedOpenpilot** |
|------------|:---------:|:---------------------:|
| RK3588 edge accelerator | ❌ | ✅ |
| Multi-camera fusion (stereo + lateral) | ❌ | ✅ |
| EOP longitudinal controllers (DEC) | ❌ | ✅ |
| Smart lateral offset (SOC) | ❌ | ✅* |
| Stereo depth + YOLOv8 perception | ❌ | ✅* |
| External buzzer + CAN annunciation | ❌ | ✅ |

*Available on EOP2 and above.

---

## Product Lineup

| Product | Camera Stack | NPU | Highlights |
|---------|--------------|-----|------------|
| **EOP2 SE** | modeld (forward) | RK3588 (6 TOPS) | DEC + RED + trip tracking |
| **EOP2** | modeld + stereod | RK3588 (6 TOPS) | SE feature set + SOC + stereo depth |
| **EOP2 Pro** | modeld + stereod + leftd + rightd | RK3588 + PCIe | Full EOP suite + 360° perception |
| **EOP2 ProMax** | modeld + stereod + leftd + rightd | RK3588 + PCIe + Hailo8 | Pro feature set + onboard 4G + extra model capacity |

---

## Controller Highlights

### Universal (EOP2 SE and above)

| Feature | Description | Status |
|---------|-------------|--------|
| **DEC** | Dynamic Experimental Controller: adaptive ACC ↔ blended switching with Kalman filtering | ✅ Shipping |
| **RED** | Road Edge Detection to guard lane changes near drop-offs | ✅ Shipping |
| **Trip Tracking** | Distance, drive counter, and engagement ratios exposed via params | ✅ Shipping |
| **External Buzzer** | CAN-based audible alerts via `soundd` shim | ✅ Shipping |

### Premium add-ons (EOP2 / Pro / ProMax)

| Feature | Description | Availability | Status |
|---------|-------------|--------------|--------|
| **SOC** | Smart lateral offset integrated into `pathd` | EOP2, Pro, ProMax | ✅ Embedded |
| **Stereo Depth** | YOLOv8 + PP-LiteSeg stereo perception pipeline | EOP2, Pro, ProMax | ✅ stereod |
| **360° Awareness** | Blind spot plus lane change safety envelope | Pro, ProMax | ✅ Surround coverage |

---

## Feature Matrix

| Feature | EOP2 SE | EOP2 | EOP2 Pro | EOP2 ProMax |
|---------|:-------:|:----:|:--------:|:-----------:|
| DEC | ✅ | ✅ | ✅ | ✅ |
| RED | ✅ | ✅ | ✅ | ✅ |
| Trip Tracking | ✅ | ✅ | ✅ | ✅ |
| External Buzzer | ✅ | ✅ | ✅ | ✅ |
| SOC | ❌ | ✅ | ✅ | ✅ |
| Stereo Depth | ❌ | ✅ | ✅ | ✅ |
| 360° Awareness | ❌ | ❌ | ✅ | ✅ |
| PCIe NPU Expansion | ❌ | ❌ | ✅ | ✅ |
| Peripheral Camera Pair (leftd/rightd) | ❌ | ❌ | ✅ | ✅ |
| Integrated 4G Connectivity | ❌ | ❌ | ❌ | ✅ |
| Additional Hailo8 Acceleration | ❌ | ❌ | ❌ | ✅ |
| Future Flagship Enhancements | ❌ | ❌ | ❌ | 🚧 In development |

---

## Technical Specifications

### Hardware Acceleration
- **RK3588 NPU**: 6 TOPS neural processing unit
- **Memory**: 8GB LPDDR4X with optimized bandwidth
- **Storage**: 256GB+ with high-speed NVMe support
- **Connectivity**: USB-C, OBD-II, 4G LTE (ProMax), WiFi 6, Bluetooth 5.0

### Performance Metrics
- **Perception Latency**: <50ms end-to-end processing
- **Control Frequency**: 100Hz lateral, 50Hz longitudinal
- **Camera Pipeline**: 3-camera simultaneous processing at 20fps
- **Memory Usage**: Optimized for <4GB runtime footprint
- **Power Consumption**: <15W under full load

---

## Architecture Highlights

- **RK3588 NPU:** 6 TOPS running `modeld` + `stereod` (YOLOv8 + PP-LiteSeg).
- **PCIe accelerator:** +3 TOPS for `driverd`, `leftd`, and `rightd` on EOP2 Pro.
- **Hailo8 co-processor:** Extra edge capacity reserved for upcoming perception models on EOP2 ProMax.
- **Multi-camera fusion:** `trackd → pathd` integration for consistent situational awareness.
- **STARD replacement:** `pathd` embeds SOC for stereo-assisted lateral control.

---

## Branches

| Branch | Install URL | Description |
|--------|-------------|-------------|
| `release3` | openpilot.comma.ai | Stable release cadence |
| `release3-staging` | openpilot-test.comma.ai | Pre-release testing |
| `nightly` | openpilot-nightly.comma.ai | Bleeding-edge development |
| `nightly-dev` | installer.comma.ai/commaai/nightly-dev | Nightly + experimental features |
| `secretgoodopenpilot` | installer.comma.ai/commaai/secretgoodopenpilot | Early access to new driving models |

---

## Development Setup

### Quick Start for EnhancedOpenpilot Development
```bash
# Clone and setup
git clone https://github.com/commaai/openpilot.git
cd openpilot
tools/op.sh setup
source .venv/bin/activate

# Build with RK3588 optimizations
scons -u -j$(nproc)
```

### Resources
- Join the [comma community Discord](https://discord.comma.ai) for support
- Review [CONTRIBUTING](docs/CONTRIBUTING.md) and the [tooling directory](tools/)
- Study EnhancedOpenpilot architecture in [docs/design/navigation.md](docs/design/navigation.md)
- Browse the [openpilot wiki](https://github.com/commaai/openpilot/wiki)
- RK3588 optimization guides in [docs/optimizations/](docs/optimizations/)

### Career Opportunities
- Want to work on openpilot full-time? [comma is hiring](https://comma.ai/jobs#open-positions) and sponsors [bounties](https://comma.ai/bounties)

---

## Troubleshooting & Support

### Common Issues
- **Installation Problems**: Ensure device is on latest firmware and has stable internet connection
- **Camera Issues**: Check camera connections and clean lenses for optimal performance
- **CAN Communication**: Verify car harness connection and vehicle compatibility
- **Performance**: Monitor thermal throttling under heavy loads

### Getting Help
- **Discord**: Join [comma community Discord](https://discord.comma.ai) for real-time support
- **Documentation**: Check [docs.comma.ai](https://docs.comma.ai) for detailed guides
- **GitHub Issues**: Report bugs and request features on our issue tracker
- **Wiki**: Browse community knowledge on the [openpilot wiki](https://github.com/commaai/openpilot/wiki)

### Advanced Support
- **Developer Tools**: Use [cabana](tools/cabana/) for CAN analysis and debugging
- **Route Replay**: Analyze driving sessions with [replay tools](tools/replay/)
- **Performance Profiling**: Monitor system resources and optimization opportunities

---

## Safety & Testing

- openpilot follows [ISO26262](https://en.wikipedia.org/wiki/ISO_26262) guidance—see [SAFETY.md](docs/SAFETY.md).
- Continuous integration runs [.github/workflows/selfdrive_tests.yaml](.github/workflows/selfdrive_tests.yaml) on every commit.
- The safety-critical `panda` firmware lives in C—read about [code rigor](https://github.com/commaai/panda#code-rigor).
- `panda` also ships hardware-in-the-loop [safety tests](https://github.com/commaai/panda/tree/master/tests/safety).
- comma soaks nightly builds on a closet of comma devices replaying routes 24/7.

---

## Data & Privacy

<details>
<summary>User data and comma account</summary>

By default, openpilot uploads drive data to comma servers and exposes it through [comma connect](https://connect.comma.ai/).

You can disable data collection at any time. Logged channels include road-facing cameras, CAN, GPS, IMU, magnetometer, thermal sensors, crash telemetry, and OS logs. Driver-facing camera and microphone remain opt-in.

Using openpilot implies agreement with the [comma Privacy Policy](https://comma.ai/privacy). comma may retain data to train better models—it’s on the user to comply with local regulations.

</details>

---

## License

<details>
<summary>MIT Licensed</summary>

openpilot ships under the MIT license unless otherwise noted.

Any user of this software shall indemnify and hold harmless Comma.ai, Inc. and its directors, officers, employees, agents, stockholders, affiliates, subcontractors and customers from and against all allegations, claims, actions, suits, demands, damages, liabilities, obligations, losses, settlements, judgments, costs and expenses (including without limitation attorneys’ fees and costs) arising from use of this software.

**THIS IS ALPHA QUALITY SOFTWARE FOR RESEARCH PURPOSES ONLY. THIS IS NOT A PRODUCT.**

**YOU ARE RESPONSIBLE FOR COMPLYING WITH LOCAL LAWS AND REGULATIONS.**

**NO WARRANTY EXPRESSED OR IMPLIED.**

</details>

---

## Built on openpilot

EnhancedOpenpilot starts from comma's open-source [openpilot](https://github.com/commaai/openpilot) project. If you need upstream documentation or want to compare with the stock release, these links help:

- Official docs: [docs.comma.ai](https://docs.comma.ai).
- Roadmap: [docs.comma.ai/contributing/roadmap](https://docs.comma.ai/contributing/roadmap/).
- Contributing guide: [docs/CONTRIBUTING.md](docs/CONTRIBUTING.md).
- Community Discord: [discord.comma.ai](https://discord.comma.ai).
- Device store: [comma.ai/shop](https://comma.ai/shop).
- Stock installer command: `bash <(curl -fsSL openpilot.comma.ai)`.
