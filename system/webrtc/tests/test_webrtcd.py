import pytest
import asyncio
import json
# for aiortc and its dependencies
import warnings
warnings.filterwarnings("ignore", category=DeprecationWarning)
warnings.filterwarnings("ignore", category=RuntimeWarning) # TODO: remove this when google-crc32c publish a python3.12 wheel

from openpilot.system.webrtc.webrtcd import RemoteControlValidator, get_stream

import aiortc
from aiortc.mediastreams import AudioStreamTrack
from teleoprtc import WebRTCOfferBuilder
from parameterized import parameterized_class


@parameterized_class(("in_services", "out_services"), [
  (["remoteDriveStick"], ["carState"]),
  ([], ["carState"]),
  (["remoteDriveStick"], []),
  ([], []),
])
@pytest.mark.asyncio
class TestWebrtcdProc:
  async def assertCompletesWithTimeout(self, awaitable, timeout=1):
    try:
      async with asyncio.timeout(timeout):
        await awaitable
    except TimeoutError:
      pytest.fail("Timeout while waiting for awaitable to complete")

  async def test_webrtcd(self, mocker):
    mock_request = mocker.MagicMock()
    mocker.patch("openpilot.system.webrtc.device.audio.AudioInputStreamTrack.create_if_available", return_value=AudioStreamTrack())
    async def connect(offer):
      body = {'sdp': offer.sdp, 'cameras': offer.video, 'bridge_services_in': self.in_services, 'bridge_services_out': self.out_services}
      mock_request.json.side_effect = mocker.AsyncMock(return_value=body)
      response = await get_stream(mock_request)
      response_json = json.loads(response.text)
      return aiortc.RTCSessionDescription(**response_json)

    builder = WebRTCOfferBuilder(connect)
    builder.offer_to_receive_video_stream("road")
    builder.offer_to_receive_audio_stream()
    if len(self.in_services) > 0 or len(self.out_services) > 0:
      builder.add_messaging()

    stream = builder.stream()

    await self.assertCompletesWithTimeout(stream.start())
    await self.assertCompletesWithTimeout(stream.wait_for_connection())

    assert stream.has_incoming_video_track("road")
    assert stream.has_incoming_audio_track()
    assert stream.has_messaging_channel() == (len(self.in_services) > 0 or len(self.out_services) > 0)

    video_track, audio_track = stream.get_incoming_video_track("road"), stream.get_incoming_audio_track()
    await self.assertCompletesWithTimeout(video_track.recv())
    await self.assertCompletesWithTimeout(audio_track.recv())

    await self.assertCompletesWithTimeout(stream.stop())

    # cleanup, very implementation specific, test may break if it changes
    assert mock_request.app["streams"].__setitem__.called, "Implementation changed, please update this test"
    _, session = mock_request.app["streams"].__setitem__.call_args.args
    await self.assertCompletesWithTimeout(session.post_run_cleanup())


class TestRemoteControlValidator:
  def test_allows_and_clamps_joystick(self):
    validator = RemoteControlValidator(debug_mode=False, requested_services=["remoteDriveStick"])
    payload = {"type": "remoteDriveStick", "data": {"axes": [1.5, -2.0, 0.1], "buttons": [0, 1, ""]}}
    message = json.dumps(payload).encode()

    sanitized_bytes = validator.cleanse(message)
    assert sanitized_bytes is not None

    sanitized = json.loads(sanitized_bytes)
    assert sanitized["type"] == "remoteDriveStick"
    assert sanitized["data"]["axes"] == [1.0, -1.0, 0.1]
    assert sanitized["data"]["buttons"] == [False, True, False]

  def test_rejects_disallowed_type(self, caplog):
    validator = RemoteControlValidator(False, ["remoteDriveStick"])
    payload = {"type": "carControl", "data": {}}
    assert validator.cleanse(json.dumps(payload).encode()) is None
    assert any("Rejected remote command carControl" in r.message for r in caplog.records)

  def test_rate_limit(self):
    validator = RemoteControlValidator(False, ["remoteDriveStick"], min_interval_hz=500.0)
    payload = {"type": "remoteDriveStick", "data": {"axes": [0, 0], "buttons": []}}
    message = json.dumps(payload).encode()

    first = validator.cleanse(message)
    second = validator.cleanse(message)
    assert first is not None
    assert second is None
