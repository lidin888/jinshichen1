#include "common/rga_pool.h"

#include <fcntl.h>
#include <sys/mman.h>
#include <unistd.h>

#include "common/swaglog.h"
#include "common/timing.h"
#include "msgq/visionipc/visionipc.h"

namespace rga {

// DMA-BUF heap paths (RK3588)
#define DMA_HEAP_UNCACHE_PATH "/dev/dma_heap/system-uncached"
#define DMA_HEAP_PATH "/dev/dma_heap/system"

// DMA heap allocation structure
struct dma_heap_allocation_data {
  __u64 len;
  __u32 fd;
  __u32 fd_flags;
  __u64 heap_flags;
};

#define DMA_HEAP_IOCTL_ALLOC _IOWR('H', 0x0, struct dma_heap_allocation_data)

static int get_dma_heap_fd() {
  static int heap_fd = -1;
  if (heap_fd < 0) {
    heap_fd = open(DMA_HEAP_UNCACHE_PATH, O_RDWR);
    if (heap_fd < 0) {
      heap_fd = open(DMA_HEAP_PATH, O_RDWR);
      if (heap_fd < 0) {
        LOGE("Failed to open DMA heap");
      }
    }
  }
  return heap_fd;
}

CameraRGAPool::CameraRGAPool(int camera_width, int camera_height, VisionStreamType stream_type)
    : camera_width_(camera_width), camera_height_(camera_height),
      stream_type_(stream_type), input_fd_(-1),
      cache_hits_(0), cache_misses_(0), rga_operations_(0) {

  // Calculate aligned strides for camera input (RK3588 requires 16-byte alignment)
  // Python equivalent: hardware/rk3588/memory.py - get_aligned_stride()
  camera_wstride_ = RGA_ALIGN(camera_width_, 16);
  camera_hstride_ = RGA_ALIGN(camera_height_, 16);

  LOGD("RGA pool initialized for stream %d: %dx%d (stride: %dx%d)",
       stream_type_, camera_width_, camera_height_, camera_wstride_, camera_hstride_);
}

CameraRGAPool::~CameraRGAPool() {
  clear_outputs();
  LOGD("RGA pool destroyed: %d operations, %d cache hits, %d cache misses",
       rga_operations_, cache_hits_, cache_misses_);
}

void CameraRGAPool::set_input_fd(int fd) {
  input_fd_ = fd;
}

std::string CameraRGAPool::get_cache_key(int width, int height, RgaSURF_FORMAT format) {
  char key[64];
  snprintf(key, sizeof(key), "%dx%d_fmt%d", width, height, format);
  return std::string(key);
}

RGAOutput* CameraRGAPool::get_output(int target_width, int target_height, RgaSURF_FORMAT format) {
  std::lock_guard<std::mutex> lock(mutex_);

  std::string key = get_cache_key(target_width, target_height, format);

  // Check if already cached
  auto it = outputs_.find(key);
  if (it != outputs_.end()) {
    cache_hits_++;
    // Perform RGA resize with current input
    if (resize(it->second.get())) {
      return it->second.get();
    }
    return nullptr;
  }

  // Create new output buffer
  cache_misses_++;
  auto output = create_output(target_width, target_height, format);
  if (!output) {
    return nullptr;
  }

  // Perform initial resize
  if (!resize(output)) {
    return nullptr;
  }

  // Cache and return
  outputs_[key] = std::unique_ptr<RGAOutput>(output);
  return output;
}

RGAOutput* CameraRGAPool::get_yolo_buffer() {
  // Standard YOLO input: 640x640 RGB888
  return get_output(640, 640, RK_FORMAT_RGB_888);
}

RGAOutput* CameraRGAPool::create_output(int target_width, int target_height, RgaSURF_FORMAT format) {
  auto output = new RGAOutput();
  output->width = target_width;
  output->height = target_height;
  // RK3588 alignment requirement (16 bytes)
  // Python equivalent: hardware/rk3588/memory.py - get_aligned_stride()
  output->wstride = RGA_ALIGN(target_width, 16);
  output->hstride = RGA_ALIGN(target_height, 16);
  output->format = format;

  // Calculate buffer size based on format
  switch (format) {
    case RK_FORMAT_YUV420SP:  // NV12
    case RK_FORMAT_YUV420P:
      output->size = output->wstride * output->hstride * 3 / 2;
      break;
    case RK_FORMAT_RGB_888:
    case RK_FORMAT_BGR_888:
      output->size = output->wstride * output->hstride * 3;
      break;
    case RK_FORMAT_RGBA_8888:
    case RK_FORMAT_BGRA_8888:
      output->size = output->wstride * output->hstride * 4;
      break;
    default:
      LOGE("Unsupported RGA format: %d", format);
      delete output;
      return nullptr;
  }

  // Allocate DMA-BUF for output
  int heap_fd = get_dma_heap_fd();
  if (heap_fd < 0) {
    LOGE("DMA heap not available");
    delete output;
    return nullptr;
  }

  struct dma_heap_allocation_data heap_alloc = {0};
  heap_alloc.len = output->size;
  heap_alloc.fd_flags = O_RDWR | O_CLOEXEC;

  int ret = ioctl(heap_fd, DMA_HEAP_IOCTL_ALLOC, &heap_alloc);
  if (ret < 0) {
    LOGE("DMA-BUF allocation failed: %d bytes", output->size);
    delete output;
    return nullptr;
  }

  output->dmabuf_fd = heap_alloc.fd;

  // Map to virtual address
  output->virt_addr = mmap(NULL, output->size, PROT_READ | PROT_WRITE,
                          MAP_SHARED, output->dmabuf_fd, 0);
  if (output->virt_addr == MAP_FAILED) {
    LOGE("mmap failed for DMA-BUF");
    close(output->dmabuf_fd);
    delete output;
    return nullptr;
  }

  output->valid = true;

  LOGD("RGA output created: %dx%d (stride: %dx%d), format: %d, size: %zu bytes, fd: %d",
       output->width, output->height, output->wstride, output->hstride,
       output->format, output->size, output->dmabuf_fd);

  return output;
}

bool CameraRGAPool::resize(RGAOutput* output) {
  if (input_fd_ < 0) {
    LOGE("No input fd set for RGA resize");
    return false;
  }

  if (!output || !output->valid) {
    LOGE("Invalid output buffer");
    return false;
  }

  double start_t = millis_since_boot();

  // Wrap input buffer (camera DMA-BUF)
  rga_buffer_t src = wrapbuffer_fd_t(input_fd_,
                                     camera_width_, camera_height_,
                                     camera_wstride_, camera_hstride_,
                                     RK_FORMAT_YUV420SP);  // Camera always outputs NV12

  // Wrap output buffer
  rga_buffer_t dst = wrapbuffer_fd_t(output->dmabuf_fd,
                                     output->width, output->height,
                                     output->wstride, output->hstride,
                                     output->format);

  // Perform RGA resize operation
  im_rect src_rect = {0, 0, camera_width_, camera_height_};
  im_rect dst_rect = {0, 0, output->width, output->height};

  IM_STATUS status = imcheck(src, dst, src_rect, dst_rect);
  if (status != IM_STATUS_NOERROR) {
    LOGE_100("RGA imcheck failed: %s", imStrError(status));
    return false;
  }

  // Resize with format conversion if needed
  status = imresize(src, dst);
  if (status != IM_STATUS_NOERROR) {
    LOGE_100("RGA imresize failed: %s", imStrError(status));
    return false;
  }

  rga_operations_++;
  double elapsed_ms = millis_since_boot() - start_t;

  if (elapsed_ms > 5.0) {
    LOGW("Slow RGA resize: %.2fms for %dx%d -> %dx%d",
         elapsed_ms, camera_width_, camera_height_, output->width, output->height);
  }

  return true;
}

void CameraRGAPool::clear_outputs() {
  std::lock_guard<std::mutex> lock(mutex_);

  for (auto& pair : outputs_) {
    auto& output = pair.second;
    if (output->virt_addr && output->virt_addr != MAP_FAILED) {
      munmap(output->virt_addr, output->size);
    }
    if (output->dmabuf_fd >= 0) {
      close(output->dmabuf_fd);
    }
  }

  outputs_.clear();
  LOGD("RGA pool cleared");
}

// SharedYOLOBufferManager implementation

SharedYOLOBufferManager& SharedYOLOBufferManager::instance() {
  static SharedYOLOBufferManager instance;
  return instance;
}

RGAOutput* SharedYOLOBufferManager::get_shared_buffer(int input_fd, int input_width, int input_height) {
  std::lock_guard<std::mutex> lock(mutex_);

  // Create shared buffer if doesn't exist
  if (!shared_output_) {
    shared_output_ = std::make_unique<RGAOutput>();
    shared_output_->width = 640;
    shared_output_->height = 640;
    shared_output_->wstride = RGA_ALIGN(640, 16);
    shared_output_->hstride = RGA_ALIGN(640, 16);
    shared_output_->format = RK_FORMAT_RGB_888;
    shared_output_->size = shared_output_->wstride * shared_output_->hstride * 3;

    // Allocate DMA-BUF
    int heap_fd = get_dma_heap_fd();
    if (heap_fd < 0) {
      LOGE("DMA heap not available for shared YOLO buffer");
      return nullptr;
    }

    struct dma_heap_allocation_data heap_alloc = {0};
    heap_alloc.len = shared_output_->size;
    heap_alloc.fd_flags = O_RDWR | O_CLOEXEC;

    int ret = ioctl(heap_fd, DMA_HEAP_IOCTL_ALLOC, &heap_alloc);
    if (ret < 0) {
      LOGE("DMA-BUF allocation failed for shared YOLO buffer");
      return nullptr;
    }

    shared_output_->dmabuf_fd = heap_alloc.fd;
    shared_output_->virt_addr = mmap(NULL, shared_output_->size, PROT_READ | PROT_WRITE,
                                    MAP_SHARED, shared_output_->dmabuf_fd, 0);

    if (shared_output_->virt_addr == MAP_FAILED) {
      LOGE("mmap failed for shared YOLO buffer");
      close(shared_output_->dmabuf_fd);
      return nullptr;
    }

    shared_output_->valid = true;
    LOGI("Shared YOLO buffer created: 640x640 RGB, fd: %d", shared_output_->dmabuf_fd);
  }

  // Perform RGA resize from input to shared buffer
  int wstride = RGA_ALIGN(input_width, 16);
  int hstride = RGA_ALIGN(input_height, 16);

  rga_buffer_t src = wrapbuffer_fd_t(input_fd, input_width, input_height,
                                     wstride, hstride, RK_FORMAT_YUV420SP);

  rga_buffer_t dst = wrapbuffer_fd_t(shared_output_->dmabuf_fd,
                                     640, 640,
                                     shared_output_->wstride, shared_output_->hstride,
                                     RK_FORMAT_RGB_888);

  IM_STATUS status = imresize(src, dst);
  if (status != IM_STATUS_NOERROR) {
    LOGE_100("Shared YOLO buffer resize failed: %s", imStrError(status));
    return nullptr;
  }

  total_operations_++;
  return shared_output_.get();
}

} // namespace rga
