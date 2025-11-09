#pragma once

#include "msgq/visionipc/visionipc.h"

#define CL_USE_DEPRECATED_OPENCL_1_2_APIS
#ifdef __APPLE__
#include <OpenCL/cl.h>
#else
#include <CL/cl.h>
#endif

#define VISIONBUF_SYNC_FROM_DEVICE 0
#define VISIONBUF_SYNC_TO_DEVICE 1

enum VisionStreamType {
  VISION_STREAM_ROAD = 0,          // Forward road camera
  VISION_STREAM_DRIVER = 1,        // Driver-facing camera
  VISION_STREAM_WIDE_ROAD = 2,     // Wide-angle forward camera
  VISION_STREAM_STEREO_LEFT = 3,   // Stereo left (80 mm baseline)
  VISION_STREAM_STEREO_RIGHT = 4,  // Stereo right
  VISION_STREAM_REAR_LEFT = 5,     // Rear-left blindspot camera
  VISION_STREAM_REAR_RIGHT = 6,    // Rear-right blindspot camera
  VISION_STREAM_STEREO_DEPTH = 7,  // Stereo depth map
  VISION_STREAM_STEREO_XYZ = 8,    // Stereo XYZ point cloud (float32, 3 channels)

  VISION_STREAM_MAP = 9,
  VISION_STREAM_MAX,
};

class VisionBuf {
 public:
  size_t len = 0;
  size_t mmap_len = 0;
  void * addr = nullptr;
  uint64_t *frame_id;
  int fd = 0;

  size_t width = 0;
  size_t height = 0;
  size_t stride = 0;
  size_t uv_offset = 0;

  // YUV
  uint8_t * y = nullptr;
  uint8_t * uv = nullptr;

  // Visionipc
  uint64_t server_id = 0;
  size_t idx = 0;
  VisionStreamType type;

  // OpenCL
  cl_mem buf_cl = nullptr;
  cl_command_queue copy_q = nullptr;

  // ion
  int handle = 0;

  void allocate(size_t len);
  void import();
  void init_cl(cl_device_id device_id, cl_context ctx);
  void init_yuv(size_t width, size_t height, size_t stride, size_t uv_offset);
  int sync(int dir);
  int free();

  void set_frame_id(uint64_t id);
  uint64_t get_frame_id();
};
