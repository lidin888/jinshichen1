import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from selfdrive.recording.health import RecorderHeartbeat


def fake_message():
  class StatusList(list):
    def new_message(self):
      status = SimpleNamespace()
      self.append(status)
      return status

  health = SimpleNamespace(timestampMonoMs=0, storageOk=True, statuses=StatusList())
  return SimpleNamespace(recordersHealth=health)


class RecorderHeartbeatTest(unittest.TestCase):

  @patch("selfdrive.recording.health.time.monotonic")
  @patch("selfdrive.recording.health.messaging.new_message")
  @patch("selfdrive.recording.health.messaging.PubMaster")
  @patch("selfdrive.recording.health.Params")
  def test_publish_sets_fields(self, ParamsMock, PubMasterMock, new_message_mock, monotonic_mock):
    monotonic_mock.return_value = 42.0
    new_message_mock.return_value = fake_message()
    PubMasterMock.return_value = MagicMock()
    params_inst = ParamsMock.return_value
    params_inst.checkKey.return_value = True
    params_inst.get_bool.return_value = True

    hb = RecorderHeartbeat("loopd")
    hb.publish(recording=True, packet_lag=0.5, stream="recordingUiPackets", storage_ok=False)

    PubMasterMock.return_value.send.assert_called_once()
    sent_msg = PubMasterMock.return_value.send.call_args[0][1]
    health = sent_msg.recordersHealth
    status = health.statuses[0]
    self.assertEqual(status.name, "loopd")
    self.assertTrue(status.running)
    self.assertTrue(status.recording)
    self.assertEqual(status.stream, "recordingUiPackets")
    self.assertEqual(status.packetLagSec, 0.5)
    self.assertEqual(health.storageOk, False)

  @patch("selfdrive.recording.health.time.monotonic")
  @patch("selfdrive.recording.health.messaging.new_message")
  @patch("selfdrive.recording.health.messaging.PubMaster")
  @patch("selfdrive.recording.health.Params")
  def test_publish_respects_interval(self, ParamsMock, PubMasterMock, new_message_mock, monotonic_mock):
    monotonic_mock.side_effect = [10.0, 10.2, 11.5]
    new_message_mock.side_effect = [fake_message(), fake_message()]
    params_inst = ParamsMock.return_value
    params_inst.checkKey.return_value = False
    PubMasterMock.return_value = MagicMock()

    hb = RecorderHeartbeat("snapd")
    hb.publish(True, 0.0, "recordingRoadPackets")
    hb.publish(True, 0.0, "recordingRoadPackets")  # within interval -> ignored
    hb.publish(True, 0.0, "recordingRoadPackets")

    self.assertEqual(PubMasterMock.return_value.send.call_count, 2)

  @patch("selfdrive.recording.health.time.monotonic")
  @patch("selfdrive.recording.health.messaging.new_message")
  @patch("selfdrive.recording.health.messaging.PubMaster")
  @patch("selfdrive.recording.health.Params")
  def test_storage_ok_falls_back_to_params(self, ParamsMock, PubMasterMock, new_message_mock, monotonic_mock):
    monotonic_mock.return_value = 100.0
    new_message_mock.return_value = fake_message()
    PubMasterMock.return_value = MagicMock()
    params_inst = ParamsMock.return_value
    params_inst.checkKey.return_value = True
    params_inst.get_bool.return_value = False

    hb = RecorderHeartbeat("crashd")
    hb.publish(recording=False, packet_lag=1.0, stream="recordingUiPackets")

    sent_msg = PubMasterMock.return_value.send.call_args[0][1]
    self.assertFalse(sent_msg.recordersHealth.storageOk)


if __name__ == "__main__":
  unittest.main()
