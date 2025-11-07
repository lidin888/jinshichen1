from __future__ import annotations

import time
from typing import Optional

import cereal.messaging as messaging
from openpilot.common.params import Params


class RecorderHeartbeat:
  """
  Publishes lightweight recorder status on the shared `recordersHealth`
  channel so UI/off-road diagnostics can detect stalled recorders.
  """

  def __init__(self, name: str, publish_interval: float = 1.0) -> None:
    self.name = name
    self.interval = publish_interval
    self.pm = messaging.PubMaster(['recordersHealth'])
    self.params = Params()
    self.last_publish = 0.0

  def publish(self, recording: bool, packet_lag: float, stream: str,
              error: str = "", storage_ok: Optional[bool] = None) -> None:
    now = time.monotonic()
    if now - self.last_publish < self.interval:
      return
    self.last_publish = now

    msg = messaging.new_message('recordersHealth')
    health = msg.recordersHealth
    health.timestampMonoMs = int(now * 1000)
    health.storageOk = storage_ok if storage_ok is not None else self._storage_ok()
    status = health.statuses.new_message()
    status.name = self.name
    status.running = True
    status.recording = recording
    status.packetLagSec = packet_lag
    status.stream = stream
    status.error = error
    health.statuses = [status]
    self.pm.send('recordersHealth', msg)

  def _storage_ok(self) -> bool:
    try:
      if self.params.checkKey("ExternalStoragePresent"):
        return self.params.get_bool("ExternalStoragePresent")
    except Exception:
      pass
    return True
