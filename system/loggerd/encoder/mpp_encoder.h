#pragma once

#include "common/queue.h"
#include "system/loggerd/encoder/encoder.h"

#include <rockchip/rk_mpi.h>
#include <rockchip/mpp_frame.h>
#include <rockchip/mpp_buffer.h>

#define MPP_BUF_IN_COUNT 7
#define MPP_BUF_OUT_COUNT 6

class MppEncoder : public VideoEncoder {
public:
  MppEncoder(const EncoderInfo &encoder_info, int in_width, int in_height);
  ~MppEncoder();
  int encode_frame(VisionBuf* buf, VisionIpcBufExtra *extra);
  void encoder_open();
  void encoder_close();

private:
  // MPP context
  MppCtx mpp_ctx = nullptr;
  MppApi *mpp_mpi = nullptr;
  MppEncCfg cfg = nullptr;
  MppBufferGroup buf_grp = nullptr;
  MppBuffer pkt_buf = nullptr;
  MppBuffer md_info = nullptr;

  bool is_open = false;
  int segment_num = -1;
  int counter = 0;

  // Frame parameters
  size_t frame_size;
  size_t packet_size;
  size_t mdinfo_size;
  int hor_stride;
  int ver_stride;

  SafeQueue<VisionIpcBufExtra> extras;

  static void dequeue_handler(MppEncoder *e);
  std::thread dequeue_handler_thread;

  VisionBuf buf_out[MPP_BUF_OUT_COUNT];
  SafeQueue<unsigned int> free_buf_in;

  // Helper methods
  int init_mpp_params();
  int setup_mpp_cfg();
  MppBuffer import_vision_buf(VisionBuf *buf);
};
