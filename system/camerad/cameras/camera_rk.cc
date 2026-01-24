#include "system/camerad/cameras/camera_rk.h"

#include <poll.h>
#include <sys/ioctl.h>

#include <algorithm>
#include <cassert>
#include <cerrno>
#include <cmath>
#include <cstring>
#include <string>
#include <vector>

#include "media/cam_defs.h"
#include "media/cam_isp.h"
#include "media/cam_isp_ife.h"
#include "media/cam_req_mgr.h"
#include "media/cam_sensor_cmn_header.h"
#include "media/cam_sync.h"
#include "common/swaglog.h"

// Special defined
#define V4L2_CID_X3C_SENSOR_TEMPERATURE (V4L2_CID_USER_BASE + 0x100)

extern ExitHandler do_exit;

// Helper function to verify V4L2 device capabilities (from lubancat best practices)
static bool verify_camera_capabilities(int fd, const char* device_name) {
  struct v4l2_capability cap;
  memset(&cap, 0, sizeof(cap));

  if (ioctl(fd, VIDIOC_QUERYCAP, &cap) < 0) {
    LOGE("VIDIOC_QUERYCAP failed for %s: %s", device_name, strerror(errno));
    return false;
  }

  LOG("Camera %s: driver=%s, card=%s, bus=%s, caps=0x%x",
      device_name, cap.driver, cap.card, cap.bus_info, cap.capabilities);

  if (!(cap.capabilities & V4L2_CAP_VIDEO_CAPTURE_MPLANE)) {
    LOGE("%s does not support V4L2_CAP_VIDEO_CAPTURE_MPLANE", device_name);
    return false;
  }

  if (!(cap.capabilities & V4L2_CAP_STREAMING)) {
    LOGE("%s does not support V4L2_CAP_STREAMING", device_name);
    return false;
  }

  return true;
}

void CameraState::camera_map_bufs(MultiCameraState *s) {
  for (int i = 0; i < FRAME_BUF_COUNT; ++i) {
    memset(&v4l_buf, 0, sizeof(v4l_buf));
    v4l_buf.type = V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE;
    v4l_buf.memory = V4L2_MEMORY_MMAP;
    v4l_buf.index = i;
    v4l_buf.length = 1; //FMT_NUM_PLANES
    v4l_buf.m.planes = planes;

    assert(ioctl(video_fd, VIDIOC_QUERYBUF, &v4l_buf) >= 0);

    buf.camera_bufs[i].mmap_len = v4l_buf.m.planes[0].length;
    buf.camera_bufs[i].len = v4l_buf.m.planes[0].length;
    buf.camera_bufs[i].addr = mmap(NULL, v4l_buf.m.planes[0].length,
                                  PROT_READ | PROT_WRITE,
                                  MAP_SHARED,
                                  video_fd, v4l_buf.m.planes[0].m.mem_offset);
    assert(buf.camera_bufs[i].addr != MAP_FAILED);

    // Export DMA-BUF for NPU zero-copy
    struct v4l2_exportbuffer expbuf;
    memset(&expbuf, 0, sizeof(expbuf));
    expbuf.type = V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE;
    expbuf.index = i;
    expbuf.plane = 0;
    expbuf.flags = O_CLOEXEC | O_RDWR;

    if (ioctl(video_fd, VIDIOC_EXPBUF, &expbuf) < 0) {
      LOGE("VIDIOC_EXPBUF failed for camera %d buffer %d: %s", camera_num, i, strerror(errno));
      buf.camera_bufs[i].fd = -1;
    } else {
      buf.camera_bufs[i].fd = expbuf.fd;
      LOGD("Camera %d buffer %d exported as dma_fd %d", camera_num, i, expbuf.fd);
    }
  }
}

void CameraState::camera_init(MultiCameraState *s, VisionIpcServer * v, cl_device_id device_id, cl_context ctx, VisionStreamType yuv_type) {
  if (!enabled) return;

  LOG("camera init %d", camera_num);

  // Set format for MPLANE capture (lubancat pattern)
  memset(&fmt, 0, sizeof(fmt));
  fmt.type = V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE;
  fmt.fmt.pix_mp.width = CAMERA_WIDTH;
  fmt.fmt.pix_mp.height = CAMERA_HEIGHT;
  fmt.fmt.pix_mp.pixelformat = V4L2_PIX_FMT_NV12;
  fmt.fmt.pix_mp.field = V4L2_FIELD_NONE;
  fmt.fmt.pix_mp.num_planes = 1;

  if (ioctl(video_fd, VIDIOC_S_FMT, &fmt) < 0) {
    LOGE("VIDIOC_S_FMT failed for camera %d: %s", camera_num, strerror(errno));
    enabled = false;
    return;
  }

  // Log the actual format set by driver (may differ from requested)
  LOG("Camera %d format: %dx%d, planes=%d, pixfmt=0x%x",
      camera_num, fmt.fmt.pix_mp.width, fmt.fmt.pix_mp.height,
      fmt.fmt.pix_mp.num_planes, fmt.fmt.pix_mp.pixelformat);

  if (fmt.fmt.pix_mp.width != CAMERA_WIDTH || fmt.fmt.pix_mp.height != CAMERA_HEIGHT) {
    LOGW("Camera %d: requested %dx%d but got %dx%d",
         camera_num, CAMERA_WIDTH, CAMERA_HEIGHT,
         fmt.fmt.pix_mp.width, fmt.fmt.pix_mp.height);
  }

  memset(&req, 0, sizeof(req));
  req.count = FRAME_BUF_COUNT;
  req.type = V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE;
  req.memory = V4L2_MEMORY_MMAP;

  if (ioctl(video_fd, VIDIOC_REQBUFS, &req) < 0) {
    LOGE("VIDIOC_REQBUFS failed for camera %d: %s", camera_num, strerror(errno));
    enabled = false;
    return;
  }

  LOG("Camera %d: allocated %d buffers", camera_num, req.count);

  buf.init(device_id, ctx, this, v, FRAME_BUF_COUNT, yuv_type);
  camera_map_bufs(s);
}

void CameraState::camera_open(MultiCameraState *multi_cam_state_, int camera_num_, bool enabled_) {
  multi_cam_state = multi_cam_state_;
  camera_num = camera_num_;
  enabled = enabled_;
  if (!enabled) return;

  LOG("-- Opening camera %d", camera_num);
  char device[32];

  // ctrl is at subdev 2,7,12
  snprintf(device, sizeof(device), "/dev/v4l-subdev%d", camera_num * 5 + 2);
  ctrl_fd = open(device, O_RDWR);
  if (ctrl_fd < 0) {
    LOGE("Failed to open control device %s: %s", device, strerror(errno));
    enabled = false;
    return;
  }
  LOG("Opened control device: %s (fd=%d)", device, (int)ctrl_fd);

  // set hflip = 0, vflip = 1 to all cameras
  ctrl.id = V4L2_CID_HFLIP;
  ctrl.value = 0;
  if (ioctl(ctrl_fd, VIDIOC_S_CTRL, &ctrl) < 0) {
    LOGW("Failed to set HFLIP for camera %d: %s", camera_num, strerror(errno));
  }

  ctrl.id = V4L2_CID_VFLIP;
  ctrl.value = 1;
  if (ioctl(ctrl_fd, VIDIOC_S_CTRL, &ctrl) < 0) {
    LOGW("Failed to set VFLIP for camera %d: %s", camera_num, strerror(errno));
  }

  video_fd = open_v4l_by_name_and_index("rkisp_mainpath", camera_num);
  if (video_fd < 0) {
    LOGE("Failed to open rkisp_mainpath for camera %d", camera_num);
    close(ctrl_fd);
    enabled = false;
    return;
  }

  // Verify camera capabilities (lubancat best practice)
  char video_device[64];
  snprintf(video_device, sizeof(video_device), "rkisp_mainpath[%d]", camera_num);
  if (!verify_camera_capabilities(video_fd, video_device)) {
    LOGE("Camera %d capability verification failed", camera_num);
    close(ctrl_fd);
    close(video_fd);
    enabled = false;
    return;
  }

  LOG("Camera %d opened successfully (ctrl_fd=%d, video_fd=%d)", camera_num, (int)ctrl_fd, (int)video_fd);
}

void CameraState::stream_start() {
  if (!enabled) return;

  LOG("-- Starting stream for camera %d", camera_num);

  // Queue all buffers (lubancat pattern)
  for (int i = 0; i < FRAME_BUF_COUNT; ++i) {
    memset(&v4l_buf, 0, sizeof(v4l_buf));
    v4l_buf.type = V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE;
    v4l_buf.memory = V4L2_MEMORY_MMAP;
    v4l_buf.index = i;
    v4l_buf.m.planes = planes;
    v4l_buf.length = 1;

    if (ioctl(video_fd, VIDIOC_QBUF, &v4l_buf) < 0) {
      LOGE("VIDIOC_QBUF failed for camera %d buffer %d: %s", camera_num, i, strerror(errno));
      return;
    }
  }

  // Start streaming
  int type = V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE;
  if (ioctl(video_fd, VIDIOC_STREAMON, &type) < 0) {
    LOGE("VIDIOC_STREAMON failed for camera %d: %s", camera_num, strerror(errno));
    return;
  }

  LOG("Camera %d streaming started", camera_num);
}

void CameraState::dequeue_buf() {
  if (!enabled) return;

  // Dequeue buffer first (lubancat pattern: dqbuf -> process -> qbuf)
  memset(&v4l_buf, 0, sizeof(v4l_buf));
  v4l_buf.type = V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE;
  v4l_buf.memory = V4L2_MEMORY_MMAP;
  v4l_buf.m.planes = planes;
  v4l_buf.length = 1;

  if (ioctl(video_fd, VIDIOC_DQBUF, &v4l_buf) < 0) {
    if (errno != EAGAIN) {
      LOGE("VIDIOC_DQBUF failed for camera %d: %s", camera_num, strerror(errno));
    }
    return;
  }

  int buf_idx = v4l_buf.index;

  // Get exposure value
  ctrl.id = V4L2_CID_EXPOSURE;
  if (ioctl(ctrl_fd, VIDIOC_G_CTRL, &ctrl) >= 0) {
    buf.camera_bufs_metadata[buf_idx].integ_lines = ctrl.value;
  } else {
    buf.camera_bufs_metadata[buf_idx].integ_lines = 0;
  }

  // Get temperature sensor
  ctrl.id = V4L2_CID_X3C_SENSOR_TEMPERATURE;
  if (ioctl(ctrl_fd, VIDIOC_G_CTRL, &ctrl) >= 0) {
    // temperature is stored as value in centi-degrees (e.g. 3569 = 35.69°C)
    buf.camera_bufs_metadata[buf_idx].sensor_temp_c = ctrl.value / 100.0f;
  } else {
    buf.camera_bufs_metadata[buf_idx].sensor_temp_c = -999.0f;  // mark as invalid
  }

  // Store frame metadata
  buf.camera_bufs_metadata[buf_idx].frame_id = v4l_buf.sequence;
  cap_time = static_cast<uint64_t>(v4l_buf.timestamp.tv_sec * 1000000000ULL + v4l_buf.timestamp.tv_usec * 1000ULL);
  buf.camera_bufs_metadata[buf_idx].timestamp_sof = cap_time;
  buf.camera_bufs_metadata[buf_idx].timestamp_eof = cap_time;

  // Queue the buffer index for processing
  buf.queue(buf_idx);

  // Re-queue the buffer immediately for next capture
  if (ioctl(video_fd, VIDIOC_QBUF, &v4l_buf) < 0) {
    LOGE("VIDIOC_QBUF failed for camera %d: %s", camera_num, strerror(errno));
  }
}

void cameras_init(VisionIpcServer *v, MultiCameraState *s, cl_device_id device_id, cl_context ctx) {

  s->driver_cam.camera_init(s, v, device_id, ctx, VISION_STREAM_DRIVER);
  s->road_cam.camera_init(s, v, device_id, ctx, VISION_STREAM_ROAD);
  s->wide_road_cam.camera_init(s, v, device_id, ctx, VISION_STREAM_WIDE_ROAD);

  s->pm = new PubMaster({"roadCameraState", "driverCameraState", "wideRoadCameraState", "thumbnail"});
}

void cameras_open(MultiCameraState *s) {
  LOG("-- Opening devices");
  s->wide_road_cam.camera_open(s, 0, !env_disable_wide_road);
  LOGD("wide road camera opened");
  s->road_cam.camera_open(s, 1, !env_disable_road);
  LOGD("road camera opened");
  s->driver_cam.camera_open(s, 2, !env_disable_driver);
  LOGD("driver camera opened");
 }

void CameraState::camera_close() {
  if (!enabled) return;

  LOG("-- Closing camera %d", camera_num);

  // Stop streaming first (lubancat best practice)
  int type = V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE;
  if (ioctl(video_fd, VIDIOC_STREAMOFF, &type) < 0) {
    LOGW("VIDIOC_STREAMOFF failed for camera %d: %s", camera_num, strerror(errno));
  }

  // Unmap all buffers and close DMABUFs
  for (int i = 0; i < FRAME_BUF_COUNT; i++) {
    if (buf.camera_bufs[i].addr != nullptr && buf.camera_bufs[i].addr != MAP_FAILED) {
      munmap(buf.camera_bufs[i].addr, buf.camera_bufs[i].mmap_len);
      buf.camera_bufs[i].addr = nullptr;
    }
    if (buf.camera_bufs[i].fd >= 0) {
      close(buf.camera_bufs[i].fd);
      buf.camera_bufs[i].fd = -1;
    }
  }

  if (ctrl_fd >= 0) {
    close(ctrl_fd);
  }
  if (video_fd >= 0) {
    close(video_fd);
  }

  LOG("Camera %d closed", camera_num);
}

void cameras_close(MultiCameraState *s) {
  s->driver_cam.camera_close();
  s->road_cam.camera_close();
  s->wide_road_cam.camera_close();

  delete s->pm;

  // restart rkaiq 3A server
  // restart rkaiq 3A server (KA2 pattern adapted for Lubancat BSP)
  // detailed restart to ensure ISP re-initialization
  system("sudo killall -q rkaiq_3A_server || true");
  usleep(2500000);  // blocks for 2.5 seconds
  system("sudo rkaiq_3A_server &");

}

static void process_driver_camera(MultiCameraState *s, CameraState *c, int cnt) {
  MessageBuilder msg;
  auto framed = msg.initEvent().initDriverCameraState();
  framed.setFrameType(cereal::FrameData::FrameType::FRONT);
  fill_frame_data(framed, c->buf.cur_frame_data, c);

  s->pm->send("driverCameraState", msg);
}


void process_road_camera(MultiCameraState *s, CameraState *c, int cnt) {
  const CameraBuf *b = &c->buf;

  MessageBuilder msg;
  auto framed = c == &s->road_cam ? msg.initEvent().initRoadCameraState() : msg.initEvent().initWideRoadCameraState();
  fill_frame_data(framed, b->cur_frame_data, c);
  if (env_log_raw_frames && c == &s->road_cam && cnt % 100 == 5) {  // no overlap with qlog decimation
    framed.setImage(get_raw_frame_image(b));
  }
  LOGT(c->buf.cur_frame_data.frame_id, "%s: Image set", c == &s->road_cam ? "RoadCamera" : "WideRoadCamera");

  s->pm->send(c == &s->road_cam ? "roadCameraState" : "wideRoadCameraState", msg);
}


#define THRESHOLD 10000000
bool check_timestamp_sync(uint64_t *t1, int len1, uint64_t *t2, int len2) {
    int i = 0, j = 0;

    while (i < len1 && j < len2) {
        uint64_t diff = t1[i] > t2[j] ? t1[i] - t2[j] : t2[j] - t1[i];
        if (diff <= THRESHOLD) {
            return true;
        }

        // Move the pointer with smaller timestamp forward
        if (t1[i] < t2[j]) {
            i++;
        } else {
            j++;
        }
    }

    return false; // No match within threshold
}

#define SYNC_CHECK_LEN 5
#define SYNC_CHECK_COUNT 40
void cameras_run(MultiCameraState *s) {
  LOG("-- Starting threads");
  std::vector<std::thread> threads;
  if (s->driver_cam.enabled) threads.push_back(start_process_thread(s, &s->driver_cam, process_driver_camera));
  if (s->road_cam.enabled) threads.push_back(start_process_thread(s, &s->road_cam, process_road_camera));
  if (s->wide_road_cam.enabled) threads.push_back(start_process_thread(s, &s->wide_road_cam, process_road_camera));

  s->wide_road_cam.stream_start();
  s->road_cam.stream_start();
  s->driver_cam.stream_start();

  uint64_t road_cam_ts[SYNC_CHECK_LEN];
  uint64_t wide_cam_ts[SYNC_CHECK_LEN];
  int count = 0;

  // poll events
  LOG("-- Dequeueing Video events");
  while (!do_exit) {
    struct pollfd fds[3] = {
      { .fd = s->driver_cam.video_fd, .events = POLLPRI | POLLIN },
      { .fd = s->road_cam.video_fd, .events = POLLPRI | POLLIN },
      { .fd = s->wide_road_cam.video_fd, .events = POLLPRI | POLLIN }
    };

    int ret = poll(fds, std::size(fds), 1000);
    if (ret < 0) {
      if (errno == EINTR || errno == EAGAIN) continue;
      LOGE("poll failed (%d - %d)", ret, errno);
      break;
    }

    for (int i = 0; i < 3; i++) {
      if (fds[i].revents & (POLLPRI | POLLIN)) {
        // Dequeue buffers for the corresponding camera if the file descriptor is ready
        switch (i) {
          case 0:
            s->driver_cam.dequeue_buf();
            break;
          case 1:
            s->road_cam.dequeue_buf();
            count++;
            if (count <= (SYNC_CHECK_COUNT + SYNC_CHECK_LEN - 1) && count >= SYNC_CHECK_COUNT) {
              road_cam_ts[count % SYNC_CHECK_COUNT] = s->road_cam.cap_time;
            }
            break;
          case 2:
            s->wide_road_cam.dequeue_buf();
            if (count <= (SYNC_CHECK_COUNT + SYNC_CHECK_LEN - 1) && count >= SYNC_CHECK_COUNT) {
              wide_cam_ts[count % SYNC_CHECK_COUNT] = s->wide_road_cam.cap_time;
            }
            break;
        }
      }
    }
  }

  LOG("************** STOPPING **************");

  for (auto &t : threads) t.join();

  cameras_close(s);
}

