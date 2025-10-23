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
  VISION_STREAM_ROAD,          // 0x03C10 CSI0: Road camera
  VISION_STREAM_WIDE_ROAD,     // 0x03C10 CSI0: Wide camera
  VISION_STREAM_STEREO_LEFT,   // IMX415 DPHY 1: Stereo left (2.8mm lens, 80mm baseline)
  VISION_STREAM_STEREO_RIGHT,  // IMX415 DPHY 0: Stereo right (2.8mm lens, 80mm baseline)
  VISION_STREAM_LEFT,          // CVBS/AHD Lane 0-1: Surround left (USB converted)
  VISION_STREAM_RIGHT,         // CVBS/AHD Lane 2-3: Surround right (USB converted)
  VISION_STREAM_STEREO_DEPTH,  // Computed depth map from stereo pair

  VISION_STREAM_MAP,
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
