#!/usr/bin/env python3
"""External buzzer controller shim.

This module is intentionally lightweight.  It exposes a simple interface that
`soundd` (or any other publisher) can call whenever a new audible alert is
raised.  The implementation can be extended later to pack actual CAN messages
for the vehicle-specific buzzer.
"""
from __future__ import annotations

from typing import Optional

from cereal import car, messaging
from openpilot.common.swaglog import cloudlog

AudibleAlert = car.CarControl.HUDControl.AudibleAlert


class EopBuzzerController:
  def __init__(self, enabled: bool = False) -> None:
    self.enabled = enabled
    self._pm: Optional[messaging.PubMaster] = messaging.PubMaster(['sendcan']) if enabled else None
    self._last_alert: int = AudibleAlert.none

  def set_enabled(self, enabled: bool) -> None:
    if self.enabled == enabled:
      return
    self.enabled = enabled
    if enabled:
      if self._pm is None:
        self._pm = messaging.PubMaster(['sendcan'])
    else:
      self._pm = None
      self._last_alert = AudibleAlert.none

  def handle_alert(self, alert: int) -> None:
    if not self.enabled or self._pm is None:
      return
    if alert == self._last_alert:
      return
    self._last_alert = alert

    payload = self._build_messages(alert)
    if payload:
      msg = messaging.new_message('sendcan', len(payload))
      for i, frame in enumerate(payload):
        msg.sendcan[i].address = frame['address']
        msg.sendcan[i].dat = frame['dat']
        msg.sendcan[i].busTime = frame.get('busTime', 0)
        msg.sendcan[i].src = frame.get('src', 0)
      self._pm.send('sendcan', msg)

  def _build_messages(self, alert: int) -> list[dict[str, object]]:
    """Translate the alert into CAN frames.

    NOTE: Vehicle-specific buzzer commands have not been defined yet.  This
    function currently logs the event so integration work can hook up real CAN
    payloads in the future.
    """
    cloudlog.debug(f"EopBuzzerController received alert {alert}; CAN output not implemented")
    return []
