# `tools/bodyteleop` Overview

This directory contains the lightweight web dashboard used for remote body
teleoperation. It is designed to run in a browser (desktop or VR) and connect
to the in-vehicle `webrtcd` daemon.

## Structure

* **`web.py`** — Small aiohttp server that:
  * Serves the static assets under `static/`.
  * Exposes `/offer` to forward SDP offers to `webrtcd`. By default it requests the
    stereo pair (`stereoLeft`, `stereoRight`) and a `wideRoad` assist view, but it
    honours client-provided camera lists / profiles.
  * Plays UI sounds (`/sound`) and exposes health endpoints (`/ping`).
* **`static/index.html`** — The control panel UI (video canvas, telemetry, WASD
  keyboard overlay, etc.).
* **`static/js/webrtc.js`** — WebRTC glue code:
  * Creates the peer connection, forces low-latency H.264 settings in the SDP, and
    manages the data channel for `remoteDriveStick` commands and telemetry.
  * Sends controller/keyboard axes to the car at 50 Hz.
  * Tracks latency/battery metrics streamed back from the vehicle.
* **`static/js/controls.js`, `plots.js`** — Helper modules for input capture and
  charting.

## Usage

1. Run `python tools/bodyteleop/web.py` on the operator machine (HTTPS cert is
   generated automatically if missing).
2. Point a browser (or a WebXR-capable headset) to `https://<host>:5000/`.
3. The page negotiates with the vehicle’s `webrtcd` instance (default
   `localhost:5001`). Stereo video appears in the main canvas; the assist view can
   be swapped by sending a different camera list with `/offer`.
4. Controller/keyboard input is converted into `remoteDriveStick` messages. Button
   0 acts as emergency stop (keeping behaviour consistent with the native joystick
   tooling).

## Extending for VR / advanced clients

The existing code is intentionally minimal—just WebRTC + DOM rendering. For VR
headsets or richer control surfaces:

* Use the same `/offer` payload to request the stereo pair and optional assist view.
* Replace the DOM renderer with WebXR/WebGL or a native OpenXR/WebRTC client (Quest,
  SteamVR, etc.).
* Continue publishing `remoteDriveStick` on the data channel so the vehicle-side
  safety gating remains unchanged.
