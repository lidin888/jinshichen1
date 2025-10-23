# `system/webrtc` Overview

This package bridges the vehicle and remote operators over WebRTC. It exposes
camera streams, audio, and bidirectional cereal messaging (control/telemetry).

## Main components

* **`webrtcd.py`** — The HTTP/WebRTC daemon:
  * Accepts `/stream` requests (`StreamRequestBody`) describing the desired video
    tracks, messaging bridges, and optional per-camera profiles (e.g. frame divisors).
  * Instantiates a `StreamSession` per remote client. Each session negotiates the SDP,
    starts `LiveStreamVideoStreamTrack` instances for every requested camera, tunnels
    audio, and wires the cereal bridges.
  * Runs `RemoteControlValidator`, which whitelists the `remoteDriveStick` command,
    clamps payloads, rate-limits to 50 Hz, and drops malformed traffic before it
    reaches the bus.

* **`device/video.py`** — Wraps the existing livestream sockets:
  * Subscribes to the `livestream*EncodeData` cereal services (conflate mode).
  * Emits H.264 `av.Packet`s directly to aiortc with minimal buffering.
  * Supports optional frame skipping per camera (used to down-throttle assist views).

* **`device/audio.py`** — Uses PyAudio to capture/play audio and bridges it into the
  WebRTC tracks.

* **`tests/`** — Unit tests for the stream session, WebRTC negotiation, and command
  validator.

## Typical call flow

1. Client posts `/stream` with desired cameras (`stereoLeft`, `stereoRight`, etc.),
   optional `camera_profiles`, `bridge_services_in/out`, and the offer SDP.
2. `StreamSession` builds aiortc tracks:
   * Video: `LiveStreamVideoStreamTrack` objects pulling from the corresponding cereal
     sockets.
   * Audio: `AudioInputStreamTrack` / `AudioOutputSpeaker` if requested.
   * Messaging: attaches cereal bridges when `bridge_services_in/out` are non-empty.
3. Session waits for connection, relays frames and messages until disconnection, then
   cleans up all tracks/tasks.

## Remote control integration

Remote operators send `remoteDriveStick` JSON blobs on the WebRTC data channel. The
validator sanitises the payload, and `StreamSession` forwards the approved messages
into `messaging.PubMaster`, which ultimately feeds `controlsd`.

## Latency considerations

* Video tracks read directly from the shared-memory sockets and yield to the event
  loop without artificial sleeps (except `await asyncio.sleep(0)` when idle).
* SDP offers are rewritten client-side to request baseline H.264 and low-latency
  packetisation.
* Future work (tracked separately) will introduce hardware-accelerated scaling and
  re-encode via the RK3588 RGA + MPP pipeline; the `camera_profiles` hook is designed
  to make that swap transparent.
