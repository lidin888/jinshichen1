# TeleopRTC (NagasPilot fork)

This bundled copy of `teleoprtc` powers NagasPilot’s remote driving stack. It handles
WebRTC offer/answer negotiation, camera streaming, bidirectional cereal messaging and
optional audio I/O between a NagasPilot device and a remote operator.

## Capabilities

* **Multi-camera video** – Request any combination of the following live streams:  
  `wideRoad`, `road`, `stereoLeft`, `stereoRight`, `left`, `right`
* **Bidirectional audio** – If a USB microphone is present, the device can stream mic
  audio outbound and play inbound audio over the speaker.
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
3. Run a sample client against a NagasPilot device:
   ```bash
  python examples/videostream_cli/cli.py \
    --host <device-ip> \
    --cameras wideRoad road \
    --services-in remoteDriveStick \
    --messaging \
    --audio
  ```
  Replace `<device-ip>` with the reachable address of your NagasPilot.

  To adjust frame rates (useful for VR headsets), include a `camera_profiles`
  field in the request body sent to `/stream`. Example payload:

  ```json
  {
    "sdp": "...",
    "cameras": ["stereoLeft", "stereoRight", "wideRoad", "left"],
    "bridge_services_in": ["remoteDriveStick"],
    "camera_profiles": {
      "stereoLeft": {"frame_divisor": 1},
      "stereoRight": {"frame_divisor": 1},
      "wideRoad": {"frame_divisor": 3},
      "left": {"frame_divisor": 4}
    }
  }
  ```

  A `frame_divisor` of 1 streams every frame (~20 Hz). Higher values drop
  intermediate frames, reducing bandwidth for secondary views. If omitted, the
  defaults are 1 for the stereo pair, 2 for `road`/`wideRoad`, and 3 for the
  remaining surround cameras.

## Device-side integration

The `system/webrtc/webrtcd.py` process uses these helpers directly and forwards
remote joystick commands into `selfdrive/controls`:

* `teleoprtc.builder.WebRTCAnswerBuilder` – responds to client offers and enforces
  the allowed camera list.
* `teleoprtc.tracks.TiciVideoStreamTrack` – subscribes to the NagasPilot livestream
  sockets and publishes H.264 packets.
* `teleoprtc.stream` – manages the WebRTC peer connection, data channel and track
  relays.
* Remote driving is gated by the persistent param `RemoteDriveEnabled`. Set it to
  `"1"` only when it is safe for a remote operator to assume control. With the flag
  set, any recent non-zero `remoteDriveStick` input overrides openpilot steering and
  longitudinal commands until the joystick returns to neutral (≈0.05 dead-zone) or
  no packets are received for ~0.3s.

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

* This fork tracks upstream `commaai/teleoprtc` but carries NagasPilot-specific
  defaults (camera list, audio autodetection). Pull upstream changes cautiously.
* Additional cameras must be added to:
  1. `cereal/services.py` (new `livestream…` sockets)
  2. `teleoprtc/tracks.py` (`SUPPORTED_CAMERA_TYPES`)
  3. `system/webrtc/device/video.py` (`camera_to_sock_mapping`)
