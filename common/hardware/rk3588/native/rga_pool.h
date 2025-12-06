#pragma once

#include <map>
#include <memory>
#include <string>
#include <mutex>

#include "im2d.h"
#include "drmrga.h"
#include "msgq/visionipc/visionipc.h"

// RGA buffer pool for efficient camera preprocessing
// Based on Rockchip lubancat official examples
// Caches resized outputs to avoid redundant RGA operations

#define RGA_ALIGN(x, a) (((x)+(a)-1)&~((a)-1))

namespace rga {

struct RGAOutput {
  int width;
  int height;
  int wstride;  // Width stride (aligned)
  int hstride;  // Height stride (aligned)
  RgaSURF_FORMAT format;
  int dmabuf_fd;
  void* virt_addr;
  size_t size;
  bool valid;

  RGAOutput() : width(0), height(0), wstride(0), hstride(0),
                format(RK_FORMAT_UNKNOWN), dmabuf_fd(-1),
                virt_addr(nullptr), size(0), valid(false) {}
};

class CameraRGAPool {
public:
  // Initialize pool with camera's native resolution
  CameraRGAPool(int camera_width, int camera_height, VisionStreamType stream_type);
  ~CameraRGAPool();

  // Set input DMA-BUF fd (called each frame)
  void set_input_fd(int fd);

  // Get or create resized output
  // Returns cached buffer if size/format match, otherwise creates new
  RGAOutput* get_output(int target_width, int target_height, RgaSURF_FORMAT format);

  // Get shared YOLO buffer (640x640 RGB) - special case for YOLO models
  RGAOutput* get_yolo_buffer();

  // Clear all cached buffers (e.g., on resolution change)
  void clear_outputs();

  // Get statistics
  int get_cache_hits() const { return cache_hits_; }
  int get_cache_misses() const { return cache_misses_; }

private:
  // Generate cache key for output buffer
  std::string get_cache_key(int width, int height, RgaSURF_FORMAT format);

  // Create new RGA output buffer
  RGAOutput* create_output(int target_width, int target_height, RgaSURF_FORMAT format);

  // Perform RGA resize operation
  bool resize(RGAOutput* output);

  // Camera input
  int camera_width_;
  int camera_height_;
  int camera_wstride_;
  int camera_hstride_;
  int input_fd_;
  VisionStreamType stream_type_;

  // Output buffer cache
  std::map<std::string, std::unique_ptr<RGAOutput>> outputs_;
  std::mutex mutex_;

  // Statistics
  int cache_hits_;
  int cache_misses_;
  int rga_operations_;
};

// Global shared YOLO buffer manager
// All YOLO models (stereod, leftd, rightd) can share same 640x640 RGB buffer
class SharedYOLOBufferManager {
public:
  static SharedYOLOBufferManager& instance();

  // Get shared 640x640 RGB buffer for YOLO models
  // Creates if doesn't exist, returns cached otherwise
  RGAOutput* get_shared_buffer(int input_fd, int input_width, int input_height);

  // Statistics
  int get_total_yolo_operations() const { return total_operations_; }

private:
  SharedYOLOBufferManager() : shared_output_(nullptr), total_operations_(0) {}

  std::unique_ptr<RGAOutput> shared_output_;
  std::mutex mutex_;
  int total_operations_;
};

} // namespace rga
