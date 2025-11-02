<div align="center" style="text-align: center;">

<h1>openpilot</h1>

<p>
  <b>openpilot is an operating system for robotics.</b>
  <br>
  Currently, it upgrades the driver assistance system in 300+ supported cars.
</p>

<h3>
  <a href="https://docs.comma.ai">Docs</a>
  <span> · </span>
  <a href="docs/VOICE_COMMAND_PIPELINE.md">Voice/Webcam Pipeline</a>
  <span> · </span>
  <a href="https://docs.comma.ai/contributing/roadmap/">Roadmap</a>
  <span> · </span>
  <a href="https://github.com/commaai/openpilot/blob/master/docs/CONTRIBUTING.md">Contribute</a>
  <span> · </span>
  <a href="https://discord.comma.ai">Community</a>
  <span> · </span>
  <a href="https://comma.ai/shop">Try it on a comma 3X</a>
</h3>

Quick start: `bash <(curl -fsSL openpilot.comma.ai)`

[![openpilot tests](https://github.com/commaai/openpilot/actions/workflows/selfdrive_tests.yaml/badge.svg)](https://github.com/commaai/openpilot/actions/workflows/selfdrive_tests.yaml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![X Follow](https://img.shields.io/twitter/follow/comma_ai)](https://x.com/comma_ai)
[![Discord](https://img.shields.io/discord/469524606043160576)](https://discord.comma.ai)

</div>

<table>
  <tr>
    <td><a href="https://youtu.be/NmBfgOanCyk" title="Video By Greer Viau"><img src="https://github.com/commaai/openpilot/assets/8762862/2f7112ae-f748-4f39-b617-fabd689c3772"></a></td>
    <td><a href="https://youtu.be/VHKyqZ7t8Gw" title="Video By Logan LeGrand"><img src="https://github.com/commaai/openpilot/assets/8762862/92351544-2833-40d7-9e0b-7ef7ae37ec4c"></a></td>
    <td><a href="https://youtu.be/SUIZYzxtMQs" title="A drive to Taco Bell"><img src="https://github.com/commaai/openpilot/assets/8762862/05ceefc5-2628-439c-a9b2-89ce77dc6f63"></a></td>
  </tr>
</table>

---

<div align="center" style="text-align: center;">

<h1>EnhancedOpenpilot 🚀</h1>

[![Enhanced Docs](https://img.shields.io/badge/Docs-Navigation%20Design-blue)](docs/design/navigation.md)
[![NPU Accelerated](https://img.shields.io/badge/RK3588-NPU%20Accelerated-orange)](#-architecture-highlights)
[![Stereo Fusion](https://img.shields.io/badge/Multi--camera-Fusion-brightgreen)](#-architecture-highlights)
[![Community](https://img.shields.io/badge/Discord-comma.ai-5865F2?logo=discord&logoColor=white)](https://discord.comma.ai)

</div>

---

**EnhancedOpenpilot** layers NagasPilot intelligence, RK3588 hardware acceleration, and multi-camera depth perception on top of upstream openpilot. The goal is simple: deliver richer situational awareness and smoother planning while staying compatible with the broader openpilot ecosystem.

### openpilot vs **EnhancedOpenpilot**

| Capability | openpilot | **EnhancedOpenpilot** |
|------------|:---------:|:---------------------:|
| RK3588 edge accelerator | ❌ | ✅ |
| Multi-camera fusion (stereo + lateral) | ❌ | ✅ |
| NagasPilot dynamic control suite | ❌ | ✅ |
| Smart lateral offset (SOC) | ❌ | ✅* |
| Stereo depth + YOLOv8 perception | ❌ | ✅* |
| External buzzer + CAN annunciation | ❌ | ✅ |

*Available on EOP2 and above.

### 📦 Product Lineup

| Product | Camera Stack | NPU | Highlights |
|---------|--------------|-----|------------|
| **EOP2 SE** | modeld (forward) | RK3588 (6 TOPS) | Six NagasPilot controllers |
| **EOP2** | modeld + stereod | RK3588 (6 TOPS) | SE feature set + SOC + stereo depth |
| **EOP2 Pro** | modeld + stereod + leftd + rightd | RK3588 + PCIe | Full NagasPilot suite + 360° perception |
| **EOP2 ProMax** | modeld + stereod + leftd + rightd | RK3588 + PCIe + Hailo8 | Pro feature set + onboard 4G + extra model capacity |

### 🧠 NagasPilot Feature Suites

**Universal (EOP2 SE and above)**

| Feature | Description | Status |
|---------|-------------|--------|
| **DEC** | Dynamic mode switching (ACC ↔ blended) with Kalman filtering | ✅ Superior to DragonPilot AEM |
| **RED** | Road edge detection with Kalman filtering | ✅ Enhanced DragonPilot RED |
| **VTSC** | Vision-based turn speed control | ✅ Brand-new |
| **MTSC** | Map-driven turn speed control (GPS / OSM) | ✅ Brand-new |
| **Trip Tracking** | Distance and drive statistics | ✅ Standard |
| **External Buzzer** | CAN-based audible alerts | ✅ Hardware integrated |

**Premium Add-ons (EOP2 / Pro / ProMax)**

| Feature | Description | Availability | Status |
|---------|-------------|--------------|--------|
| **SOC** | Smart lateral offset for vehicle avoidance | EOP2, Pro, ProMax | ✅ Embedded in pathd |
| **Stereo Depth** | YOLOv8 object detection + depth perception | EOP2, Pro, ProMax | ✅ stereod |
| **360° Awareness** | Blind spot + lane change safety envelope | Pro, ProMax | ✅ Surround coverage |

### 🗂️ Feature Matrix

| Feature | EOP2 SE | EOP2 | EOP2 Pro | EOP2 ProMax |
|---------|:-------:|:----:|:--------:|:-----------:|
| DEC | ✅ | ✅ | ✅ | ✅ |
| RED | ✅ | ✅ | ✅ | ✅ |
| VTSC | ✅ | ✅ | ✅ | ✅ |
| MTSC | ✅ | ✅ | ✅ | ✅ |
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

### 🏗️ Architecture Highlights

- **RK3588 NPU:** 6 TOPS running `modeld` + `stereod` (YOLOv8 + PP-LiteSeg)
- **PCIe Accelerator:** +3 TOPS for `driverd`, `leftd`, and `rightd` on EOP2 Pro
- **Hailo8 Co-processor:** Extra edge capacity reserved for upcoming perception models on EOP2 ProMax
- **Multi-camera fusion:** `trackd → pathd` integration for consistent situational awareness
- **STARD replacement:** `pathd` embeds SOC for stereo-assisted lateral control

---

### ⚙️ Getting on the Road

To drive with openpilot (and EnhancedOpenpilot), you need:
1. **Device:** comma 3 / 3X from [comma.ai/shop](https://comma.ai/shop/comma-3x)
2. **Software:** install via `openpilot.comma.ai` or your EnhancedOpenpilot fork URL
3. **Supported vehicle:** check the [275+ supported cars](docs/CARS.md)
4. **Harness:** pick the right [car harness](https://comma.ai/shop/car-harness)

Install instructions live at [comma.ai/setup](https://comma.ai/setup). Advanced users can target other hardware—expect extra integration work.

### 🪵 Branches

| Branch | Install URL | Description |
|--------|-------------|-------------|
| `release3` | openpilot.comma.ai | Stable release cadence |
| `release3-staging` | openpilot-test.comma.ai | Pre-release testing |
| `nightly` | openpilot-nightly.comma.ai | Bleeding-edge development |
| `nightly-dev` | installer.comma.ai/commaai/nightly-dev | Nightly + experimental features |
| `secretgoodopenpilot` | installer.comma.ai/commaai/secretgoodopenpilot | Early access to new driving models |

### 🧰 Development Setup

- Join the [comma community Discord](https://discord.comma.ai)
- Review [CONTRIBUTING](docs/CONTRIBUTING.md) and the [tooling directory](tools/)
- Study the navigation flow in [docs/design/navigation.md](docs/design/navigation.md)
- Browse the [openpilot wiki](https://github.com/commaai/openpilot/wiki)
- Want to work on openpilot full-time? [comma is hiring](https://comma.ai/jobs#open-positions) and sponsors [bounties](https://comma.ai/bounties)

### 🛡️ Safety & Testing

- openpilot follows [ISO26262](https://en.wikipedia.org/wiki/ISO_26262) guidance—see [SAFETY.md](docs/SAFETY.md)
- Continuous integration runs [.github/workflows/selfdrive_tests.yaml](.github/workflows/selfdrive_tests.yaml) on every commit
- The safety-critical `panda` firmware lives in C—read about [code rigor](https://github.com/commaai/panda#code-rigor)
- `panda` also ships hardware-in-the-loop [safety tests](https://github.com/commaai/panda/tree/master/tests/safety)
- comma soaks nightly builds on a closet of comma devices replaying routes 24/7

### 🔏 Data & Privacy

<details>
<summary>User data and comma account</summary>

By default, openpilot uploads drive data to comma servers and exposes it through [comma connect](https://connect.comma.ai/).

You can disable data collection at any time. Logged channels include road-facing cameras, CAN, GPS, IMU, magnetometer, thermal sensors, crash telemetry, and OS logs. Driver-facing camera and microphone remain opt-in.

Using openpilot implies agreement with the [comma Privacy Policy](https://comma.ai/privacy). comma may retain data to train better models—it’s on the user to comply with local regulations.

</details>

### 📜 License

<details>
<summary>MIT Licensed</summary>

openpilot ships under the MIT license unless otherwise noted.

Any user of this software shall indemnify and hold harmless Comma.ai, Inc. and its directors, officers, employees, agents, stockholders, affiliates, subcontractors and customers from and against all allegations, claims, actions, suits, demands, damages, liabilities, obligations, losses, settlements, judgments, costs and expenses (including without limitation attorneys’ fees and costs) arising from use of this software.

**THIS IS ALPHA QUALITY SOFTWARE FOR RESEARCH PURPOSES ONLY. THIS IS NOT A PRODUCT.**

**YOU ARE RESPONSIBLE FOR COMPLYING WITH LOCAL LAWS AND REGULATIONS.**

**NO WARRANTY EXPRESSED OR IMPLIED.**

</details>
