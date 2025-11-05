import asyncio

import av
from cereal import messaging
from openpilot.common.realtime import DT_MDL

from teleoprtc.tracks import TiciVideoStreamTrack


class LiveStreamVideoStreamTrack(TiciVideoStreamTrack):
  camera_to_sock_mapping = {
    "wideRoad": "livestreamWideRoadEncodeData",
    "road": "livestreamRoadEncodeData",
    "driver": "livestreamDriverEncodeData",
    "stereoLeft": "livestreamStereoLeftEncodeData",
    "stereoRight": "livestreamStereoRightEncodeData",
    "rearLeft": "livestreamRearLeftEncodeData",
    "rearRight": "livestreamRearRightEncodeData",
  }
  default_frame_divisors = {
    "stereoLeft": 1,
    "stereoRight": 1,
    "road": 1,
    "wideRoad": 1,
    "driver": 1,
    "rearLeft": 1,
    "rearRight": 1,
  }

  def __init__(self, camera_type: str, frame_divisor: int = 1):
    super().__init__(camera_type, DT_MDL)

    self._sock = messaging.sub_sock(self.camera_to_sock_mapping[camera_type], conflate=True)
    self._pts = 0
    self._frame_divisor = max(1, frame_divisor)
    self._frame_counter = 0

  async def recv(self):
    skipped_frames = 0
    while True:
      msg = messaging.recv_one_or_none(self._sock)
      if msg is not None:
        self._frame_counter += 1
        if self._frame_divisor > 1 and (self._frame_counter - 1) % self._frame_divisor != 0:
          skipped_frames += 1
          continue
        break
      await asyncio.sleep(0)

    evta = getattr(msg, msg.which())

    packet = av.Packet(evta.header + evta.data)
    packet.time_base = self._time_base
    packet.pts = self._pts

    self.log_debug("track sending frame %s", self._pts)
    elapsed_frames = skipped_frames + 1
    self._pts += self._dt * self._clock_rate * elapsed_frames

    return packet

  def codec_preference(self) -> str | None:
    return "H264"
