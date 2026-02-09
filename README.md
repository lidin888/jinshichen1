# EnhancedOpenPilot

**EnhancedOpenPilot** is a specialized fork of openpilot designed for **RK3588-based hardware** (e.g., Orange Pi 5, Khadas Edge 2) and the **BrownPanda** Chinese EV framework.

## Supported Hardware
*   **Compute**: RK3588 / RK3588S platforms (Orange Pi 5, Khadas Edge 2, Indiedroid Nova).
*   **Cameras (6-Cam Topology)**:
    *   **CSI0**: Road + Wide (OX03C10)
    *   **CSI1**: Zoom Stereo (OX03C10 25mm) - *Reserved*
    *   **DSI/CSI**: Standard Stereo (IMX415)
*   **Peripheral**: BrownPanda Safety Module.

## Supported Cars

We rigorously support a specific set of vehicles under the BrownPanda framework.
For the full list, see [Supported Cars](docs/CARS.md).

### BrownPanda Framework (Chinese EVs)
*   **BYD**: Atto 3, Dolphin
*   **Changan**: Deepal S05, SL03
*   **MG**: Mulan / MG4
*   **XPENG, NIO, Li Auto, Zeekr** (Select models)

### Tesla
*   **Tesla Model 3/Y** (HW3/HW4) via BrownPanda integration.

## Documentation
*   [DBC Documentation](docs/dbc.md)
*   [DBC Message Classification](docs/dbc_message_classification.md)
*   [Integration Guide](docs/INTEGRATION.md)
*   [Safety Guidelines](docs/SAFETY.md)

## Missing Components Search
We are currently investigating the absence of `mpc_fool.c/.h` and `byd_atto3.c/.h`. If you have these files from a previous backup, please restore them to `selfdrive/car/byd/`.

## License
MIT License. See [LICENSE](LICENSE) for details.
