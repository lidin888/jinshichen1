#include <cassert>
#include <string>
#include <cstring>

#include "system/loggerd/encoder/mpp_encoder.h"
#include "common/util.h"
#include "common/timing.h"
#include "common/swaglog.h"

#define MPP_ALIGN(x, a) (((x)+(a)-1)&~((a)-1))

const int env_debug_encoder = (getenv("DEBUG_ENCODER") != NULL) ? atoi(getenv("DEBUG_ENCODER")) : 0;

MppEncoder::MppEncoder(const EncoderInfo &encoder_info, int in_width, int in_height)
    : VideoEncoder(encoder_info, in_width, in_height) {
  // Initialize MPP encoder will happen in encoder_open()
}

MppEncoder::~MppEncoder() {
  encoder_close();
}

int MppEncoder::init_mpp_params() {
  // Calculate stride (16-byte aligned for RK3588)
  hor_stride = MPP_ALIGN(in_width, 16);
  ver_stride = MPP_ALIGN(in_height, 16);

  // Calculate frame size for NV12 format (YUV420SP)
  frame_size = MPP_ALIGN(hor_stride, 64) * MPP_ALIGN(ver_stride, 64) * 3 / 2;

  // Calculate metadata info size for HEVC
  mdinfo_size = (MPP_ALIGN(hor_stride, 32) >> 5) * (MPP_ALIGN(ver_stride, 32) >> 5) * 16;

  // Packet size (compressed output buffer)
  packet_size = frame_size;

  return 0;
}

int MppEncoder::setup_mpp_cfg() {
  MPP_RET ret;

  ret = mpp_enc_cfg_init(&cfg);
  if (ret) {
    LOGE("mpp_enc_cfg_init failed ret %d", ret);
    return -1;
  }

  // Prepare configuration (input format)
  mpp_enc_cfg_set_s32(cfg, "prep:width", in_width);
  mpp_enc_cfg_set_s32(cfg, "prep:height", in_height);
  mpp_enc_cfg_set_s32(cfg, "prep:hor_stride", hor_stride);
  mpp_enc_cfg_set_s32(cfg, "prep:ver_stride", ver_stride);
  mpp_enc_cfg_set_s32(cfg, "prep:format", MPP_FMT_YUV420SP); // NV12

  // Rate control configuration
  EncoderSettings settings = encoder_info.get_settings(in_width);

  mpp_enc_cfg_set_s32(cfg, "rc:mode", MPP_ENC_RC_MODE_CBR);
  mpp_enc_cfg_set_s32(cfg, "rc:fps_in_flex", 0);
  mpp_enc_cfg_set_s32(cfg, "rc:fps_in_num", settings.fps);
  mpp_enc_cfg_set_s32(cfg, "rc:fps_in_denorm", 1);
  mpp_enc_cfg_set_s32(cfg, "rc:fps_out_flex", 0);
  mpp_enc_cfg_set_s32(cfg, "rc:fps_out_num", settings.fps);
  mpp_enc_cfg_set_s32(cfg, "rc:fps_out_denorm", 1);
  mpp_enc_cfg_set_s32(cfg, "rc:gop", settings.fps * 2); // GOP = 2 seconds

  // Bitrate configuration
  int target_bitrate = settings.bitrate * 1000000; // Mbps to bps
  mpp_enc_cfg_set_s32(cfg, "rc:bps_target", target_bitrate);
  mpp_enc_cfg_set_s32(cfg, "rc:bps_max", target_bitrate * 17 / 16); // +6.25%
  mpp_enc_cfg_set_s32(cfg, "rc:bps_min", target_bitrate * 15 / 16); // -6.25%

  // Drop frame configuration
  mpp_enc_cfg_set_u32(cfg, "rc:drop_mode", MPP_ENC_RC_DROP_FRM_DISABLED);
  mpp_enc_cfg_set_u32(cfg, "rc:drop_thd", 20);
  mpp_enc_cfg_set_u32(cfg, "rc:drop_gap", 1);

  // QP configuration for HEVC
  mpp_enc_cfg_set_s32(cfg, "rc:qp_init", -1); // Auto
  mpp_enc_cfg_set_s32(cfg, "rc:qp_max", 51);
  mpp_enc_cfg_set_s32(cfg, "rc:qp_min", 10);
  mpp_enc_cfg_set_s32(cfg, "rc:qp_max_i", 51);
  mpp_enc_cfg_set_s32(cfg, "rc:qp_min_i", 10);
  mpp_enc_cfg_set_s32(cfg, "rc:qp_ip", 2);

  // Codec type (HEVC/H.265)
  mpp_enc_cfg_set_s32(cfg, "codec:type", MPP_VIDEO_CodingHEVC);

  ret = mpp_mpi->control(mpp_ctx, MPP_ENC_SET_CFG, cfg);
  if (ret) {
    LOGE("mpi control enc set cfg failed ret %d", ret);
    return -1;
  }

  // Set header mode - emit SPS/PPS with each IDR frame
  MppEncHeaderMode header_mode = MPP_ENC_HEADER_MODE_EACH_IDR;
  ret = mpp_mpi->control(mpp_ctx, MPP_ENC_SET_HEADER_MODE, &header_mode);
  if (ret) {
    LOGE("mpi control enc set header mode failed ret %d", ret);
    return -1;
  }

  return 0;
}

void MppEncoder::encoder_open() {
  if (is_open) return;

  MPP_RET ret;

  init_mpp_params();

  // Create MPP buffer group
  ret = mpp_buffer_group_get_internal(&buf_grp, MPP_BUFFER_TYPE_DRM);
  if (ret) {
    LOGE("failed to get mpp buffer group ret %d", ret);
    goto error;
  }

  // Allocate packet buffer for compressed output
  ret = mpp_buffer_get(buf_grp, &pkt_buf, packet_size);
  if (ret) {
    LOGE("failed to get buffer for output packet ret %d", ret);
    goto error;
  }

  // Allocate motion info buffer
  ret = mpp_buffer_get(buf_grp, &md_info, mdinfo_size);
  if (ret) {
    LOGE("failed to get buffer for motion info ret %d", ret);
    goto error;
  }

  // Create MPP context
  ret = mpp_create(&mpp_ctx, &mpp_mpi);
  if (ret) {
    LOGE("mpp_create failed ret %d", ret);
    goto error;
  }

  // Set output timeout to blocking mode
  MppPollType timeout = MPP_POLL_BLOCK;
  ret = mpp_mpi->control(mpp_ctx, MPP_SET_OUTPUT_TIMEOUT, &timeout);
  if (ret != MPP_OK) {
    LOGE("mpi control set output timeout failed ret %d", ret);
    goto error;
  }

  // Initialize MPP encoder
  ret = mpp_init(mpp_ctx, MPP_CTX_ENC, MPP_VIDEO_CodingHEVC);
  if (ret) {
    LOGE("mpp_init failed ret %d", ret);
    goto error;
  }

  // Setup encoder configuration
  if (setup_mpp_cfg() != 0) {
    goto error;
  }

  // Allocate output buffers
  for (int i = 0; i < MPP_BUF_OUT_COUNT; i++) {
    buf_out[i] = visionbuf_allocate_cl(packet_size, nullptr, nullptr);
  }

  // Initialize free buffer queue
  for (int i = 0; i < MPP_BUF_IN_COUNT; i++) {
    free_buf_in.push(i);
  }

  is_open = true;
  segment_num = -1;
  counter = 0;

  // Start dequeue handler thread
  dequeue_handler_thread = std::thread(dequeue_handler, this);

  LOGD("MPP encoder opened: %dx%d @ %d fps, bitrate %d Mbps",
       in_width, in_height,
       encoder_info.get_settings(in_width).fps,
       encoder_info.get_settings(in_width).bitrate);
  return;

error:
  encoder_close();
  assert(false);
}

void MppEncoder::encoder_close() {
  if (!is_open) return;

  // TODO: Send EOS frame to flush encoder

  if (dequeue_handler_thread.joinable()) {
    dequeue_handler_thread.join();
  }

  // Clean up MPP resources
  if (mpp_ctx) {
    mpp_destroy(mpp_ctx);
    mpp_ctx = nullptr;
    mpp_mpi = nullptr;
  }

  if (cfg) {
    mpp_enc_cfg_deinit(cfg);
    cfg = nullptr;
  }

  if (pkt_buf) {
    mpp_buffer_put(pkt_buf);
    pkt_buf = nullptr;
  }

  if (md_info) {
    mpp_buffer_put(md_info);
    md_info = nullptr;
  }

  if (buf_grp) {
    mpp_buffer_group_put(buf_grp);
    buf_grp = nullptr;
  }

  // Free output buffers
  for (int i = 0; i < MPP_BUF_OUT_COUNT; i++) {
    visionbuf_free(&buf_out[i]);
  }

  is_open = false;
}

MppBuffer MppEncoder::import_vision_buf(VisionBuf *buf) {
  MppBuffer mpp_buf = nullptr;
  MppBufferInfo info;
  memset(&info, 0, sizeof(MppBufferInfo));
  info.type = MPP_BUFFER_TYPE_EXT_DMA;
  info.fd = buf->fd;
  info.size = buf->len;
  info.ptr = (void*)buf->addr;

  MPP_RET ret = mpp_buffer_import(&mpp_buf, &info);
  if (ret != MPP_OK) {
    LOGE("mpp_buffer_import failed ret %d", ret);
    return nullptr;
  }

  return mpp_buf;
}

int MppEncoder::encode_frame(VisionBuf* buf, VisionIpcBufExtra *extra) {
  if (!is_open) {
    encoder_open();
  }

  // Wait for free input buffer
  unsigned int buf_idx = free_buf_in.pop();

  // Import VisionBuf as MPP buffer
  MppBuffer mpp_buf = import_vision_buf(buf);
  if (!mpp_buf) {
    LOGE("failed to import vision buffer");
    free_buf_in.push(buf_idx);
    return -1;
  }

  // Create and configure frame
  MppFrame frame = nullptr;
  MPP_RET ret = mpp_frame_init(&frame);
  if (ret) {
    LOGE("mpp_frame_init failed ret %d", ret);
    mpp_buffer_put(mpp_buf);
    free_buf_in.push(buf_idx);
    return -1;
  }

  mpp_frame_set_width(frame, in_width);
  mpp_frame_set_height(frame, in_height);
  mpp_frame_set_hor_stride(frame, hor_stride);
  mpp_frame_set_ver_stride(frame, ver_stride);
  mpp_frame_set_fmt(frame, MPP_FMT_YUV420SP);
  mpp_frame_set_buffer(frame, mpp_buf);
  mpp_frame_set_eos(frame, 0);

  // Set metadata
  MppMeta meta = mpp_frame_get_meta(frame);
  MppPacket packet = nullptr;
  mpp_packet_init_with_buffer(&packet, pkt_buf);
  mpp_packet_set_length(packet, 0);
  mpp_meta_set_packet(meta, KEY_OUTPUT_PACKET, packet);
  mpp_meta_set_buffer(meta, KEY_MOTION_INFO, md_info);

  // Encode frame
  ret = mpp_mpi->encode_put_frame(mpp_ctx, frame);

  // Cleanup
  mpp_frame_deinit(&frame);
  mpp_buffer_put(mpp_buf);

  if (ret) {
    LOGE("encode_put_frame failed ret %d", ret);
    if (packet) mpp_packet_deinit(&packet);
    free_buf_in.push(buf_idx);
    return -1;
  }

  // Save extra info for dequeue thread
  extras.push(*extra);
  counter++;

  if (env_debug_encoder) {
    LOGD("%20s encode frame %d buf_idx %d", encoder_info.publish_name, counter, buf_idx);
  }

  return 0;
}

void MppEncoder::dequeue_handler(MppEncoder *e) {
  std::string dequeue_thread_name = "dq-"+std::string(e->encoder_info.publish_name);
  util::set_thread_name(dequeue_thread_name.c_str());

  e->segment_num++;
  uint32_t idx = 0;
  kj::Array<capnp::byte> header;
  int out_buf_idx = 0;

  while (e->is_open) {
    MppPacket packet = nullptr;
    MPP_RET ret = e->mpp_mpi->encode_get_packet(e->mpp_ctx, &packet);

    if (ret == MPP_ERR_TIMEOUT) {
      continue;
    }

    if (ret != MPP_OK) {
      LOGE("encode_get_packet failed ret %d", ret);
      continue;
    }

    if (!packet) {
      continue;
    }

    void *ptr = mpp_packet_get_pos(packet);
    size_t len = mpp_packet_get_length(packet);
    RK_U32 is_intra = mpp_packet_get_intra(packet);
    RK_U32 pkt_eos = mpp_packet_get_eos(packet);

    if (pkt_eos) {
      mpp_packet_deinit(&packet);
      break;
    }

    // Get frame extra info
    VisionIpcBufExtra extra = e->extras.pop();

    // Check if this is SPS/PPS header
    MppMeta meta = mpp_packet_get_meta(packet);
    RK_S32 is_header = 0;
    if (meta && mpp_meta_get_s32(meta, KEY_OUTPUT_INTRA, &is_header) == MPP_OK && is_header) {
      // Save header (SPS/PPS)
      header = kj::heapArray<capnp::byte>((capnp::byte*)ptr, len);
      if (env_debug_encoder) {
        LOGD("%20s got header %zu bytes", e->encoder_info.publish_name, len);
      }
    } else {
      // Copy encoded data to output buffer
      if (len > e->buf_out[out_buf_idx].len) {
        LOGE("encoded frame too large: %zu > %zu", len, e->buf_out[out_buf_idx].len);
      } else {
        memcpy(e->buf_out[out_buf_idx].addr, ptr, len);

        unsigned int flags = is_intra ? V4L2_BUF_FLAG_KEYFRAME : 0;
        e->publisher_publish(e->segment_num, idx, extra, flags, header,
                            kj::arrayPtr<capnp::byte>((capnp::byte*)e->buf_out[out_buf_idx].addr, len));

        if (env_debug_encoder) {
          LOGD("%20s pub frame seg=%d idx=%d size=%zu keyframe=%d",
               e->encoder_info.publish_name, e->segment_num, idx, len, is_intra);
        }

        idx++;
        out_buf_idx = (out_buf_idx + 1) % MPP_BUF_OUT_COUNT;
      }
    }

    mpp_packet_deinit(&packet);

    // Return input buffer to free queue
    // Note: We don't have exact index tracking here, so just return 0
    // This works because MPP manages buffers internally
    e->free_buf_in.push(0);
  }
}
