# EnhancedOpenpilot 🚀

EnhancedOpenpilot is a community build of comma's openpilot tuned for comma 3/3X devices. It adds RK3588 acceleration, multi-camera fusion, and NagasPilot safety controllers while staying install-compatible with upstream openpilot.

**Why drivers choose it**

- Drop-in upgrade for comma 3/3X with RK3588 acceleration already on the device.
- Multi-camera awareness that combines stereo depth with side-camera fusion for 360° context.
- NagasPilot controllers that smooth steering, speed, and lane changes without breaking upstream compatibility.

**Need something fast?**

- [Get started checklist](#get-started) for installation.
- [Compare product tiers](#feature-matrix) to pick the right hardware bundle.
- [Join the community](https://discord.comma.ai) if you want help from other users.

---

## Get Started

1. **Check your device.** EnhancedOpenpilot targets comma 3 / 3X hardware. EOP2 ProMax adds built-in 4G and an extra Hailo8 accelerator.
2. **Choose a product tier.** Pick from EOP2 SE, EOP2, EOP2 Pro, or EOP2 ProMax using the matrix below to match your needs.
3. **Install the software.** During device setup, paste your EnhancedOpenpilot install URL instead of `openpilot.comma.ai`. Detailed walkthroughs live at [comma.ai/setup](https://comma.ai/setup).
4. **Verify your car and harness.** Confirm your vehicle in the [supported cars list](docs/CARS.md) and grab the correct [car harness](https://comma.ai/shop/car-harness) before heading out.

> EnhancedOpenpilot rides on upstream openpilot. You can always switch back to the stock release by reinstalling `openpilot.comma.ai`.

---

## See It Driving

<table>
  <tr>
    <td><a href="https://youtu.be/NmBfgOanCyk" title="Video By Greer Viau"><img src="https://github.com/commaai/openpilot/assets/8762862/2f7112ae-f748-4f39-b617-fabd689c3772"></a></td>
    <td><a href="https://youtu.be/VHKyqZ7t8Gw" title="Video By Logan LeGrand"><img src="https://github.com/commaai/openpilot/assets/8762862/92351544-2833-40d7-9e0b-7ef7ae37ec4c"></a></td>
    <td><a href="https://youtu.be/SUIZYzxtMQs" title="A drive to Taco Bell"><img src="https://github.com/commaai/openpilot/assets/8762862/05ceefc5-2628-439c-a9b2-89ce77dc6f63"></a></td>
  </tr>
</table>

---

## openpilot vs EnhancedOpenpilot

| Capability | openpilot | **EnhancedOpenpilot** |
|------------|:---------:|:---------------------:|
| RK3588 edge accelerator | ❌ | ✅ |
| Multi-camera fusion (stereo + lateral) | ❌ | ✅ |
| NagasPilot dynamic control suite | ❌ | ✅ |
| Smart lateral offset (SOC) | ❌ | ✅* |
| Stereo depth + YOLOv8 perception | ❌ | ✅* |
| External buzzer + CAN annunciation | ❌ | ✅ |

*Available on EOP2 and above.

---

## Product Lineup

| Product | Camera Stack | NPU | Highlights |
|---------|--------------|-----|------------|
| **EOP2 SE** | modeld (forward) | RK3588 (6 TOPS) | Six NagasPilot controllers |
| **EOP2** | modeld + stereod | RK3588 (6 TOPS) | SE feature set + SOC + stereo depth |
| **EOP2 Pro** | modeld + stereod + leftd + rightd | RK3588 + PCIe | Full NagasPilot suite + 360° perception |
| **EOP2 ProMax** | modeld + stereod + leftd + rightd | RK3588 + PCIe + Hailo8 | Pro feature set + onboard 4G + extra model capacity |

---

## NagasPilot Feature Suites

### Universal (EOP2 SE and above)

| Feature | Description | Status |
|---------|-------------|--------|
| **DEC** | Dynamic mode switching (ACC ↔ blended) with Kalman filtering | ✅ Superior to DragonPilot AEM |
| **RED** | Road edge detection with Kalman filtering | ✅ Enhanced DragonPilot RED |
| **VTSC** | Vision-based turn speed control | ✅ Brand-new |
| **MTSC** | Map-driven turn speed control (GPS / OSM) | ✅ Brand-new |
| **Trip Tracking** | Distance and drive statistics | ✅ Standard |
| **External Buzzer** | CAN-based audible alerts | ✅ Hardware integrated |

### Premium add-ons (EOP2 / Pro / ProMax)

| Feature | Description | Availability | Status |
|---------|-------------|--------------|--------|
| **SOC** | Smart lateral offset for vehicle avoidance | EOP2, Pro, ProMax | ✅ Embedded in pathd |
| **Stereo Depth** | YOLOv8 object detection + depth perception | EOP2, Pro, ProMax | ✅ stereod |
| **360° Awareness** | Blind spot + lane change safety envelope | Pro, ProMax | ✅ Surround coverage |

---

## Feature Matrix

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

- Join the [comma community Discord](https://discord.comma.ai).
- Review [CONTRIBUTING](docs/CONTRIBUTING.md) and the [tooling directory](tools/).
- Study the navigation flow in [docs/design/navigation.md](docs/design/navigation.md).
- Browse the [openpilot wiki](https://github.com/commaai/openpilot/wiki).
- Want to work on openpilot full-time? [comma is hiring](https://comma.ai/jobs#open-positions) and sponsors [bounties](https://comma.ai/bounties).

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

