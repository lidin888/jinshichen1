# TeleopRTC (EnhancedOpenPilot)

This bundled copy of `teleoprtc` powers EnhancedOpenPilot’s remote driving stack. It handles
WebRTC offer/answer negotiation, camera streaming, bidirectional cereal messaging and
optional audio I/O between a EnhancedOpenPilot device and a remote operator.

## Capabilities

* **Multi-camera video** – Request any combination of the following live streams:  
  `driver`, `road`, `wideRoad`, `stereoLeft`, `stereoRight`, `left`, `right`
* **Always-on voice audio** – The outbound stream is sourced from `voiceAudioChunk`
  (produced by `voiced`), so wake-word capture stays active even when a physical
  microphone is absent or muted. Inbound audio is still supported via the speaker.
* **Control + telemetry bridge** – Remote clients send vetted cereal messages
  (`remoteDriveStick` for steering/throttle) while the device publishes telemetry
  (`carState`, `modelV2`, …) over a WebRTC data channel.

## Quickstart (client side)

1. Install Python ≥ 3.10 and the usual teleop dependencies (`aiortc`, `aiohttp`,
   `opencv-python`, `pygame`, `pyaudio`).
2. Activate your environment inside the `teleoprtc` folder:  
   ```
   pip install -e .
   ```
3. When posting to `/stream`, always request the stereo pair and (optionally) one
   assist camera. Example JSON body:

  ```json
  {
    "sdp": "...",
    "cameras": ["stereoLeft", "stereoRight", "driver"],
    "bridge_services_in": ["remoteDriveStick"],
    "bridge_services_out": ["carState"],
    "camera_profiles": {}
  }
  ```

  The default assist view is `road`. Swap it for `wideRoad`, `left`, or `right`
  to change the secondary feed; omit it entirely to stream only the stereo pair.

  To trim bandwidth, populate the optional `camera_profiles` map with
  `frame_divisor` overrides for non-stereo cameras. A divisor of 1 streams every
  frame (~20 Hz). Larger values drop intermediate frames for that view while the
  stereo pair stays full-rate.

## Latency Notes & Roadmap

* Glass-to-glass latency is bounded primarily by the hardware encoders. Streams
  run without software buffering; we immediately forward the newest frame to
  WebRTC.
* SDP is rewritten client-side to prefer baseline H.264 (`profile-level-id=42e01f`)
  and packetization-mode 1 so browsers/headsets use low-latency decode paths.
* Upcoming work (tracked separately) will move scaling/re-encode into the RK3588
  hardware pipeline (RGA + MPP) for additional savings while keeping the stereo
  feeds at full resolution. Until that lands, keep the stereo pair untouched and
  throttle only the assist feed if you need to shed bandwidth.

## Device-side integration

The `system/webrtc/webrtcd.py` process uses these helpers directly and forwards
remote joystick commands into `selfdrive/controls`:

* `teleoprtc.builder.WebRTCAnswerBuilder` – responds to client offers and enforces
  the allowed camera list.
* `teleoprtc.tracks.TiciVideoStreamTrack` – subscribes to the EnhancedOpenPilot livestream
  sockets and publishes H.264 packets.
* `teleoprtc.stream` – manages the WebRTC peer connection, data channel and track
  relays.
* Remote driving is gated by the persistent param `RemoteDriveEnabled`. Set it to
  `"1"` only when it is safe for a remote operator to assume control. With the flag
  set, any recent non-zero `remoteDriveStick` input overrides EnhancedOpenPilot steering and
  longitudinal commands until the joystick returns to neutral (≈0.05 dead-zone) or
  no packets are received for ~0.3s. The first button in the payload (`buttons[0]`)
  triggers an emergency stop: EnhancedOpenPilot reverts to local control and
  `RemoteDriveEnabled` is cleared, requiring a local operator to re-arm remote
  drive.

No additional configuration is required once `webrtcd` is running via the manager.

## Testing Checklist

* Run the unit tests (needs `aiortc` and the compiled `openpilot.common.params_pyx`):
  ```
  python -m pytest \
    system/webrtc/tests/test_stream_session.py \
    system/webrtc/tests/test_webrtcd.py
  ```
* From a remote machine, request each camera stream to verify video negotiation.
* Send joystick (or equivalent) control cereal messages and confirm they reach
  openpilot (messages are clamped and rate limited in `webrtcd`). With
  `RemoteDriveEnabled=1`, verify the vehicle hands control to the remote operator
  and automatically returns to autonomy when inputs stop or the timeout elapses.
* If using audio, verify outbound mic capture and inbound speaker playback.

## Notes

* This implementation tracks upstream `commaai/teleoprtc` but carries EnhancedOpenPilot-specific
  defaults (camera list, audio autodetection). Pull upstream changes cautiously.
* Additional cameras must be added to:
  1. `cereal/services.py` (new `livestream…` sockets)
  2. `teleoprtc/tracks.py` (`SUPPORTED_CAMERA_TYPES`)
  3. `system/webrtc/device/video.py` (`camera_to_sock_mapping`)
