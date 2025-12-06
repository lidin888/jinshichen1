#!/usr/bin/env python3
from typing import Optional


class Service:
  def __init__(self, should_log: bool, frequency: float, decimation: Optional[int] = None):
    self.should_log = should_log
    self.frequency = frequency
    self.decimation = decimation


_services: dict[str, tuple] = {
  # service: (should_log, frequency, qlog decimation (optional))
  # note: the "EncodeIdx" packets will still be in the log
  "gyroscope": (True, 104., 104),
  "gyroscope2": (True, 100., 100),
  "accelerometer": (True, 104., 104),
  "accelerometer2": (True, 100., 100),
  "magnetometer": (True, 25.),
  "lightSensor": (True, 100., 100),
  "temperatureSensor": (True, 2., 200),
  "temperatureSensor2": (True, 2., 200),
  "gpsNMEA": (True, 9.),
  "deviceState": (True, 2., 1),
  "touch": (True, 20., 1),
  "can": (True, 100., 2053),  # decimation gives ~3 msgs in a full segment
  "controlsState": (True, 100., 10),
  "selfdriveState": (True, 100., 10),
  "peripheralState": (True, 2., 1),
  "radarState": (True, 20., 5),
  "roadEncodeIdx": (False, 20., 1),
  "liveTracks": (True, 20.),
  "stereoObjects": (True, 20.),
  "stereoGround": (True, 15.),
  "leftObjects": (True, 20.),
  "rightObjects": (True, 20.),
  "trackedObjects": (True, 20., 5),
  "enhancedTrajectory": (True, 20., 5),
  "predictedObjects": (True, 20., 5),
  "groundObjects": (True, 20.),
  "sendcan": (True, 100., 139),
  "logMessage": (True, 0.),
  "errorLogMessage": (True, 0., 1),
  "liveCalibration": (True, 4., 4),
  "liveTorqueParameters": (True, 4., 1),
  "liveDelay": (True, 4., 1),
  "androidLog": (True, 0.),
  "carState": (True, 100., 10),
  "carControl": (True, 100., 10),
  "carOutput": (True, 100., 10),
  "longitudinalPlan": (True, 20., 10),
  "driverAssistance": (True, 20., 20),
  "procLog": (True, 0.5, 15),
  "gpsLocationExternal": (True, 10., 10),
  "gpsLocation": (True, 1., 1),
  "ubloxGnss": (True, 10.),
  "qcomGnss": (True, 2.),
  "gnssMeasurements": (True, 10., 10),
  "clocks": (True, 0.1, 1),
  "ubloxRaw": (True, 20.),
  "livePose": (True, 20., 4),
  "liveParameters": (True, 20., 5),
  "cameraOdometry": (True, 20., 10),
  "thumbnail": (True, 1 / 60., 1),
  "onroadEvents": (True, 1., 1),
  "carParams": (True, 0.02, 1),
  "roadCameraState": (True, 20., 20),
  "wideRoadEncodeIdx": (False, 20., 1),
  "wideRoadCameraState": (True, 20., 20),
  "driverCameraState": (True, 20., 20),
  "driverStateV2": (True, 20., 20),
  "driverEncodeIdx": (False, 20., 1),
  "leftCameraState": (True, 20., 20),
  "rightCameraState": (True, 20., 20),
  "drivingModelData": (True, 20., 10),
  "modelV2": (True, 20.),
  "managerState": (True, 2., 1),
  "uploaderState": (True, 0., 1),
  "voiceAudioChunk": (True, 50.),
  "voiceCommand": (True, 5.),
  "navInstruction": (True, 1., 10),
  "navRoute": (True, 0.),
  "navThumbnail": (True, 0.),
  "soundPressure": (True, 10., 10),
  "microphoneData": (True, 10.),
  "rawAudioData": (False, 20.),
  "navigationData": (True, 1.),  # Navigation control data for pathd.py
  "occupancyGrid": (True, 20.),
  "qRoadEncodeIdx": (False, 20.),
  "uiEncodeIdx": (False, 20.),
  "loopdState": (False, 1., 1),
  "recordersHealth": (False, 1., 1),

  # debug
  "uiDebug": (True, 0., 1),
  "eopPlateOverlay": (False, 20.),
  "eopPlateDebug": (False, 2.),
  "remoteDriveStick": (True, 0.),
  "alertDebug": (True, 20., 5),
  "roadEncodeData": (False, 20.),
  "recordingRoadPackets": (False, 20.),
  "recordingWidePackets": (False, 20.),
  "recordingUiPackets": (False, 20.),
  "wideRoadEncodeData": (False, 20.),
  "driverEncodeData": (False, 20.),
  "qRoadEncodeData": (False, 20.),
  "uiEncodeData": (False, 20.),
  "stereoLeftCameraEncodeData": (False, 20.),
  "stereoRightCameraEncodeData": (False, 20.),
  "leftCameraEncodeData": (False, 20.),
  "rightCameraEncodeData": (False, 20.),
  "stereoLeftCameraEncodeIdx": (False, 20., 1),
  "stereoRightCameraEncodeIdx": (False, 20., 1),
  "leftCameraEncodeIdx": (False, 20., 1),
  "rightCameraEncodeIdx": (False, 20., 1),
  "stereoDepthMapEncodeData": (False, 20.),
  "stereoDepthMapEncodeIdx": (False, 20., 1),
  "livestreamWideRoadEncodeIdx": (False, 20.),
  "livestreamRoadEncodeIdx": (False, 20.),
  "livestreamDriverEncodeIdx": (False, 20.),
  "livestreamStereoLeftEncodeIdx": (False, 20.),
  "livestreamStereoRightEncodeIdx": (False, 20.),
  "livestreamRearLeftEncodeIdx": (False, 20.),
  "livestreamRearRightEncodeIdx": (False, 20.),
  "livestreamWideRoadEncodeData": (False, 20.),
  "livestreamRoadEncodeData": (False, 20.),
  "livestreamDriverEncodeData": (False, 20.),
  "livestreamStereoLeftEncodeData": (False, 20.),
  "livestreamStereoRightEncodeData": (False, 20.),
  "livestreamRearLeftEncodeData": (False, 20.),
  "livestreamRearRightEncodeData": (False, 20.),
  "customReservedRawData0": (True, 0.),
  "customReservedRawData1": (True, 0.),
  "customReservedRawData2": (True, 0.),
  "eopControlsState": (False, 100., 10),
  "modelExt": (True, 20.),
  "liveMapDataSP": (True, 1.),
}
SERVICE_LIST = {name: Service(*vals) for
                idx, (name, vals) in enumerate(_services.items())}


def build_header():
  h = ""
  h += "/* THIS IS AN AUTOGENERATED FILE, PLEASE EDIT services.py */\n"
  h += "#ifndef __SERVICES_H\n"
  h += "#define __SERVICES_H\n"

  h += "#include <map>\n"
  h += "#include <string>\n"

  h += "struct service { std::string name; bool should_log; int frequency; int decimation; };\n"
  h += "static std::map<std::string, service> services = {\n"
  for k, v in SERVICE_LIST.items():
    should_log = "true" if v.should_log else "false"
    decimation = -1 if v.decimation is None else v.decimation
    h += '  { "%s", {"%s", %s, %d, %d}},\n' % \
         (k, k, should_log, v.frequency, decimation)
  h += "};\n"

  h += "#endif\n"
  return h


if __name__ == "__main__":
  print(build_header())
