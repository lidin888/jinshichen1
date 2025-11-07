#pragma once

#include <vector>

#include "cereal/messaging/messaging.h"
#include "cereal/services.h"
#include "msgq/visionipc/visionipc_client.h"
#include "system/hardware/hw.h"
#include "common/params.h"
#include "common/swaglog.h"
#include "common/util.h"

#include "system/loggerd/logger.h"

constexpr int MAIN_FPS = 20;
const auto MAIN_ENCODE_TYPE = Hardware::PC() ? cereal::EncodeIndex::Type::BIG_BOX_LOSSLESS : cereal::EncodeIndex::Type::FULL_H_E_V_C;
#define NO_CAMERA_PATIENCE 500  // fall back to time-based rotation if all cameras are dead

#define INIT_ENCODE_FUNCTIONS(encode_type)                                \
  .get_encode_data_func = &cereal::Event::Reader::get##encode_type##Data, \
  .set_encode_idx_func = &cereal::Event::Builder::set##encode_type##Idx,  \
  .init_encode_data_func = &cereal::Event::Builder::init##encode_type##Data

const bool LOGGERD_TEST = getenv("LOGGERD_TEST");
const int SEGMENT_LENGTH = LOGGERD_TEST ? atoi(getenv("LOGGERD_SEGMENT_LENGTH")) : 60;

constexpr char PRESERVE_ATTR_NAME[] = "user.preserve";
constexpr char PRESERVE_ATTR_VALUE = '1';

struct EncoderSettings {
  cereal::EncodeIndex::Type encode_type;
  int bitrate;
  int gop_size;
  int b_frames = 0; // we don't use b frames
  int target_width = -1;   // -1 means use native resolution
  int target_height = -1;  // -1 means use native resolution
  int fps = -1;            // -1 means use default

  static EncoderSettings MainEncoderSettings(int in_width) {
    if (in_width <= 1344) {
      return EncoderSettings{.encode_type = MAIN_ENCODE_TYPE, .bitrate = 5'000'000, .gop_size = 20};
    } else {
      return EncoderSettings{.encode_type = MAIN_ENCODE_TYPE, .bitrate = 10'000'000, .gop_size = 30};
    }
  }

  static EncoderSettings QcamEncoderSettings() {
    return EncoderSettings{.encode_type = cereal::EncodeIndex::Type::QCAMERA_H264, .bitrate = 256'000, .gop_size = 15};
  }

  // Adaptive livestream settings based on bandwidth mode and stream type
  // Mode 0: Conservative (4-6 Mbps 4G LTE)
  // Mode 1: Aggressive (2-4 Mbps poor network)
  // Mode 2: Premium (>10 Mbps 5G/WiFi)
  static EncoderSettings StreamEncoderSettings(VisionStreamType stream_type, int bandwidth_mode = 0) {
    // Get bandwidth mode from environment if not specified
    const char* env_mode = getenv("WEBRTC_BANDWIDTH_MODE");
    if (env_mode && bandwidth_mode == 0) {
      bandwidth_mode = atoi(env_mode);
    }

    switch (stream_type) {
      case VISION_STREAM_ROAD:
        // Primary driving view - always prioritized
        if (bandwidth_mode == 2) {  // Premium
          return EncoderSettings{.encode_type = cereal::EncodeIndex::Type::QCAMERA_H264,
                                .bitrate = 2'500'000, .gop_size = 15,
                                .target_width = 1920, .target_height = 1080, .fps = 30};
        } else if (bandwidth_mode == 1) {  // Aggressive
          return EncoderSettings{.encode_type = cereal::EncodeIndex::Type::QCAMERA_H264,
                                .bitrate = 1'000'000, .gop_size = 15,
                                .target_width = 960, .target_height = 600, .fps = 30};
        } else {  // Conservative (default)
          return EncoderSettings{.encode_type = cereal::EncodeIndex::Type::QCAMERA_H264,
                                .bitrate = 1'500'000, .gop_size = 15,
                                .target_width = 1280, .target_height = 720, .fps = 30};
        }

      case VISION_STREAM_WIDE_ROAD:
        // Wide view for parking/low-speed
        if (bandwidth_mode == 2) {  // Premium
          return EncoderSettings{.encode_type = cereal::EncodeIndex::Type::QCAMERA_H264,
                                .bitrate = 1'500'000, .gop_size = 15,
                                .target_width = 1280, .target_height = 720, .fps = 30};
        } else if (bandwidth_mode == 1) {  // Aggressive
          return EncoderSettings{.encode_type = cereal::EncodeIndex::Type::QCAMERA_H264,
                                .bitrate = 500'000, .gop_size = 15,
                                .target_width = 640, .target_height = 480, .fps = 20};
        } else {  // Conservative
          return EncoderSettings{.encode_type = cereal::EncodeIndex::Type::QCAMERA_H264,
                                .bitrate = 800'000, .gop_size = 15,
                                .target_width = 960, .target_height = 600, .fps = 30};
        }

      case VISION_STREAM_STEREO_LEFT:
      case VISION_STREAM_STEREO_RIGHT:
        // Stereo cameras: Premium mode only, otherwise telemetry only
        if (bandwidth_mode == 2) {  // Premium - stream at half resolution
          return EncoderSettings{.encode_type = cereal::EncodeIndex::Type::QCAMERA_H264,
                                .bitrate = 1'000'000, .gop_size = 15,
                                .target_width = 960, .target_height = 540, .fps = 30};
        } else {  // Disabled for conservative/aggressive modes
          return EncoderSettings{.encode_type = cereal::EncodeIndex::Type::QCAMERA_H264,
                                .bitrate = 0, .gop_size = 15,
                                .target_width = 0, .target_height = 0, .fps = 0};
        }

      case VISION_STREAM_REAR_LEFT:
      case VISION_STREAM_REAR_RIGHT:
        // Surround cameras
        if (bandwidth_mode == 2) {  // Premium
          return EncoderSettings{.encode_type = cereal::EncodeIndex::Type::QCAMERA_H264,
                                .bitrate = 800'000, .gop_size = 15,
                                .target_width = 720, .target_height = 480, .fps = 30};
        } else if (bandwidth_mode == 1) {  // Aggressive - disabled
          return EncoderSettings{.encode_type = cereal::EncodeIndex::Type::QCAMERA_H264,
                                .bitrate = 0, .gop_size = 15,
                                .target_width = 0, .target_height = 0, .fps = 0};
        } else {  // Conservative - reduced resolution
          return EncoderSettings{.encode_type = cereal::EncodeIndex::Type::QCAMERA_H264,
                                .bitrate = 400'000, .gop_size = 15,
                                .target_width = 640, .target_height = 360, .fps = 20};
        }

      default:
        // Fallback for other streams
        return EncoderSettings{.encode_type = cereal::EncodeIndex::Type::QCAMERA_H264,
                              .bitrate = 1'000'000, .gop_size = 15};
    }
  }
};

class EncoderInfo {
public:
  const char *publish_name;
  const char *thumbnail_name = NULL;
  const char *filename = NULL;
  bool record = true;
  bool include_audio = false;
  int frame_width = -1;
  int frame_height = -1;
  int fps = MAIN_FPS;
  std::function<EncoderSettings(int)> get_settings;

  ::cereal::EncodeData::Reader (cereal::Event::Reader::*get_encode_data_func)() const;
  void (cereal::Event::Builder::*set_encode_idx_func)(::cereal::EncodeIndex::Reader);
  cereal::EncodeData::Builder (cereal::Event::Builder::*init_encode_data_func)();
};

class LogCameraInfo {
public:
  const char *thread_name;
  int fps = MAIN_FPS;
  VisionStreamType stream_type;
  std::vector<EncoderInfo> encoder_infos;
};

const EncoderInfo main_road_encoder_info = {
  .publish_name = "roadEncodeData",
  .thumbnail_name = "thumbnail",
  .filename = "fcamera.hevc",
  .get_settings = [](int in_width){return EncoderSettings::MainEncoderSettings(in_width);},
  INIT_ENCODE_FUNCTIONS(RoadEncode),
};

const EncoderInfo main_wide_road_encoder_info = {
  .publish_name = "wideRoadEncodeData",
  .filename = "ecamera.hevc",
  .get_settings = [](int in_width){return EncoderSettings::MainEncoderSettings(in_width);},
  INIT_ENCODE_FUNCTIONS(WideRoadEncode),
};

const EncoderInfo webcam_encoder_info = {
  .publish_name = "webcamEncodeData",
  .filename = "webcam.hevc",
  .get_settings = [](int in_width){return EncoderSettings::MainEncoderSettings(in_width);},
  INIT_ENCODE_FUNCTIONS(WebcamEncode),
};

const EncoderInfo stream_road_encoder_info = {
  .publish_name = "livestreamRoadEncodeData",
  //.thumbnail_name = "thumbnail",
  .record = false,
  .get_settings = [](int){return EncoderSettings::StreamEncoderSettings(VISION_STREAM_ROAD);},
  INIT_ENCODE_FUNCTIONS(LivestreamRoadEncode),
};

const EncoderInfo stream_wide_road_encoder_info = {
  .publish_name = "livestreamWideRoadEncodeData",
  .record = false,
  .get_settings = [](int){return EncoderSettings::StreamEncoderSettings(VISION_STREAM_WIDE_ROAD);},
  INIT_ENCODE_FUNCTIONS(LivestreamWideRoadEncode),
};

const EncoderInfo stream_webcam_encoder_info = {
  .publish_name = "livestreamWebcamEncodeData",
  .record = false,
  .get_settings = [](int){return EncoderSettings::StreamEncoderSettings(VISION_STREAM_DRIVER);},
  INIT_ENCODE_FUNCTIONS(LivestreamWebcamEncode),
};

const EncoderInfo stream_stereo_left_encoder_info = {
  .publish_name = "livestreamStereoLeftEncodeData",
  .record = false,
  .get_settings = [](int){return EncoderSettings::StreamEncoderSettings(VISION_STREAM_STEREO_LEFT);},
  INIT_ENCODE_FUNCTIONS(LivestreamStereoLeftEncode),
};

const EncoderInfo stream_stereo_right_encoder_info = {
  .publish_name = "livestreamStereoRightEncodeData",
  .record = false,
  .get_settings = [](int){return EncoderSettings::StreamEncoderSettings(VISION_STREAM_STEREO_RIGHT);},
  INIT_ENCODE_FUNCTIONS(LivestreamStereoRightEncode),
};

const EncoderInfo stream_rear_left_encoder_info = {
  .publish_name = "livestreamRearLeftEncodeData",
  .record = false,
  .get_settings = [](int){return EncoderSettings::StreamEncoderSettings(VISION_STREAM_REAR_LEFT);},
  INIT_ENCODE_FUNCTIONS(LivestreamRearLeftEncode),
};

const EncoderInfo stream_rear_right_encoder_info = {
  .publish_name = "livestreamRearRightEncodeData",
  .record = false,
  .get_settings = [](int){return EncoderSettings::StreamEncoderSettings(VISION_STREAM_REAR_RIGHT);},
  INIT_ENCODE_FUNCTIONS(LivestreamRearRightEncode),
};

const EncoderInfo ui_encoder_info = {
  .publish_name = "uiEncodeData",
  .record = false,
  .get_settings = [](int){return EncoderSettings::StreamEncoderSettings(VISION_STREAM_MAP);},
  INIT_ENCODE_FUNCTIONS(UiEncode),
};

const EncoderInfo qcam_encoder_info = {
  .publish_name = "qRoadEncodeData",
  .filename = "qcamera.ts",
  .get_settings = [](int){return EncoderSettings::QcamEncoderSettings();},
  .frame_width = 526,
  .frame_height = 330,
  INIT_ENCODE_FUNCTIONS(QRoadEncode),
};

// RK3588 multi-camera encoders
const EncoderInfo stereo_left_encoder_info = {
  .publish_name = "stereoLeftCameraEncodeData",
  .filename = "stereo_left.hevc",
  .get_settings = [](int in_width){return EncoderSettings::MainEncoderSettings(in_width);},
  INIT_ENCODE_FUNCTIONS(StereoLeftCameraEncode),
};

const EncoderInfo stereo_right_encoder_info = {
  .publish_name = "stereoRightCameraEncodeData",
  .filename = "stereo_right.hevc",
  .get_settings = [](int in_width){return EncoderSettings::MainEncoderSettings(in_width);},
  INIT_ENCODE_FUNCTIONS(StereoRightCameraEncode),
};

const EncoderInfo rear_left_camera_encoder_info = {
  .publish_name = "rearLeftCameraEncodeData",
  .filename = "rear_left.hevc",
  .get_settings = [](int in_width){return EncoderSettings::MainEncoderSettings(in_width);},
  INIT_ENCODE_FUNCTIONS(RearLeftCameraEncode),
};

const EncoderInfo rear_right_camera_encoder_info = {
  .publish_name = "rearRightCameraEncodeData",
  .filename = "rear_right.hevc",
  .get_settings = [](int in_width){return EncoderSettings::MainEncoderSettings(in_width);},
  INIT_ENCODE_FUNCTIONS(RearRightCameraEncode),
};

const EncoderInfo stereo_depth_map_encoder_info = {
  .publish_name = "stereoDepthMapEncodeData",
  .filename = "stereo_depth.hevc",
  .get_settings = [](int in_width){return EncoderSettings::MainEncoderSettings(in_width);},
  INIT_ENCODE_FUNCTIONS(StereoDepthMapEncode),
};

const LogCameraInfo road_camera_info{
  .thread_name = "road_cam_encoder",
  .stream_type = VISION_STREAM_ROAD,
  .encoder_infos = {main_road_encoder_info, qcam_encoder_info}
};

const LogCameraInfo wide_road_camera_info{
  .thread_name = "wide_road_cam_encoder",
  .stream_type = VISION_STREAM_WIDE_ROAD,
  .encoder_infos = {main_wide_road_encoder_info}
};

const LogCameraInfo webcam_camera_info{
  .thread_name = "webcam_cam_encoder",
  .stream_type = VISION_STREAM_DRIVER,
  .encoder_infos = {webcam_encoder_info}
};

const LogCameraInfo stream_road_camera_info{
  .thread_name = "road_cam_encoder",
  .stream_type = VISION_STREAM_ROAD,
  .encoder_infos = {stream_road_encoder_info}
};

const LogCameraInfo stream_wide_road_camera_info{
  .thread_name = "wide_road_cam_encoder",
  .stream_type = VISION_STREAM_WIDE_ROAD,
  .encoder_infos = {stream_wide_road_encoder_info}
};

const LogCameraInfo stream_webcam_camera_info{
  .thread_name = "webcam_livestream_encoder",
  .stream_type = VISION_STREAM_DRIVER,
  .encoder_infos = {stream_webcam_encoder_info}
};

const LogCameraInfo stream_stereo_left_camera_info{
  .thread_name = "stereo_left_livestream_encoder",
  .stream_type = VISION_STREAM_STEREO_LEFT,
  .encoder_infos = {stream_stereo_left_encoder_info}
};

const LogCameraInfo stream_stereo_right_camera_info{
  .thread_name = "stereo_right_livestream_encoder",
  .stream_type = VISION_STREAM_STEREO_RIGHT,
  .encoder_infos = {stream_stereo_right_encoder_info}
};

const LogCameraInfo stream_rear_left_camera_info{
  .thread_name = "rear_left_livestream_encoder",
  .stream_type = VISION_STREAM_REAR_LEFT,
  .encoder_infos = {stream_rear_left_encoder_info}
};

const LogCameraInfo stream_rear_right_camera_info{
  .thread_name = "rear_right_livestream_encoder",
  .stream_type = VISION_STREAM_REAR_RIGHT,
  .encoder_infos = {stream_rear_right_encoder_info}
};

const LogCameraInfo annotated_ui_camera_info{
  .thread_name = "ui_overlay_cam_encoder",
  .stream_type = VISION_STREAM_MAP,
  .encoder_infos = {ui_encoder_info}
};

// RK3588 multi-camera configurations
const LogCameraInfo stereo_left_camera_info{
  .thread_name = "stereo_left_cam_encoder",
  .stream_type = VISION_STREAM_STEREO_LEFT,
  .encoder_infos = {stereo_left_encoder_info}
};

const LogCameraInfo stereo_right_camera_info{
  .thread_name = "stereo_right_cam_encoder",
  .stream_type = VISION_STREAM_STEREO_RIGHT,
  .encoder_infos = {stereo_right_encoder_info}
};

const LogCameraInfo rear_left_camera_info{
  .thread_name = "rear_left_cam_encoder",
  .stream_type = VISION_STREAM_REAR_LEFT,
  .encoder_infos = {rear_left_camera_encoder_info}
};

const LogCameraInfo rear_right_camera_info{
  .thread_name = "rear_right_cam_encoder",
  .stream_type = VISION_STREAM_REAR_RIGHT,
  .encoder_infos = {rear_right_camera_encoder_info}
};

const LogCameraInfo stereo_depth_map_info{
  .thread_name = "stereo_depth_encoder",
  .stream_type = VISION_STREAM_STEREO_DEPTH,
  .encoder_infos = {stereo_depth_map_encoder_info}
};

const LogCameraInfo cameras_logged[] = {
  road_camera_info,
  wide_road_camera_info,
  webcam_camera_info,
  stereo_left_camera_info,
  stereo_right_camera_info,
  rear_left_camera_info,
  rear_right_camera_info,
  stereo_depth_map_info
};
const LogCameraInfo stream_cameras_logged[] = {
  stream_road_camera_info,
  stream_wide_road_camera_info,
  stream_webcam_camera_info,
  stream_stereo_left_camera_info,
  stream_stereo_right_camera_info,
  stream_rear_left_camera_info,
  stream_rear_right_camera_info
};
const LogCameraInfo annotated_ui_cameras_logged[] = {
  annotated_ui_camera_info,
};
