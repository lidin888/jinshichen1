// RK3588 DMA-BUF backend (replaces Qualcomm ION)
// Based on official Rockchip implementation from lubancat examples
// Provides zero-copy buffer sharing for camera → NPU pipeline

#include <stdlib.h>
#include <stdio.h>
#include <string.h>
#include <assert.h>
#include <errno.h>
#include <sys/mman.h>
#include <sys/ioctl.h>
#include <sys/types.h>
#include <sys/stat.h>
#include <fcntl.h>
#include <unistd.h>

#include "msgq/visionipc/visionbuf.h"

// Keep trying if interrupted by signal
#define HANDLE_EINTR(x)                                       \
  ({                                                          \
    decltype(x) ret;                                          \
    int try_cnt = 0;                                          \
    do {                                                      \
      ret = (x);                                              \
    } while (ret == -1 && errno == EINTR && try_cnt++ < 100); \
    ret;                                                      \
  })

// RK3588 DMA heap paths (from lubancat/Rockchip SDK)
#define DMA_HEAP_UNCACHE_PATH "/dev/dma_heap/system-uncached"
#define DMA_HEAP_PATH "/dev/dma_heap/system"

// Padding for cache line alignment (same as original ION version)
#define DEVICE_PAGE_SIZE_CL 4096
#define PADDING_CL 0

// DMA-BUF structures (from linux/dma-heap.h and linux/dma-buf.h)
typedef unsigned long long __u64;
typedef unsigned int __u32;

struct dma_heap_allocation_data {
  __u64 len;
  __u32 fd;
  __u32 fd_flags;
  __u64 heap_flags;
};

#define DMA_HEAP_IOC_MAGIC 'H'
#define DMA_HEAP_IOCTL_ALLOC _IOWR(DMA_HEAP_IOC_MAGIC, 0x0, struct dma_heap_allocation_data)

#define DMA_BUF_SYNC_READ (1 << 0)
#define DMA_BUF_SYNC_WRITE (2 << 0)
#define DMA_BUF_SYNC_RW (DMA_BUF_SYNC_READ | DMA_BUF_SYNC_WRITE)
#define DMA_BUF_SYNC_START (0 << 2)
#define DMA_BUF_SYNC_END (1 << 2)

struct dma_buf_sync {
  __u64 flags;
};

#define DMA_BUF_BASE 'b'
#define DMA_BUF_IOCTL_SYNC _IOW(DMA_BUF_BASE, 0, struct dma_buf_sync)

// DMA heap file handle (singleton pattern like original ION implementation)
struct DmaHeapHandle {
  DmaHeapHandle() {
    // Try uncached heap first (better for camera → NPU zero-copy)
    fd = open(DMA_HEAP_UNCACHE_PATH, O_RDWR | O_CLOEXEC);
    if (fd < 0) {
      // Fallback to cacheable heap
      fd = open(DMA_HEAP_PATH, O_RDWR | O_CLOEXEC);
    }
    assert(fd >= 0);
  }
  ~DmaHeapHandle() {
    close(fd);
  }
  int fd = -1;
};

int dma_heap_fd() {
  static DmaHeapHandle fh;
  return fh.fd;
}

void VisionBuf::allocate(size_t length) {
  // Allocate DMA-BUF from RK3588 DMA heap (replaces ION_IOC_ALLOC)
  struct dma_heap_allocation_data heap_alloc = {0};
  heap_alloc.len = length + PADDING_CL + sizeof(uint64_t);
  heap_alloc.fd = 0;
  heap_alloc.fd_flags = O_RDWR | O_CLOEXEC;
  heap_alloc.heap_flags = 0;

  int err = HANDLE_EINTR(ioctl(dma_heap_fd(), DMA_HEAP_IOCTL_ALLOC, &heap_alloc));
  assert(err == 0);

  // The returned fd IS the DMA-BUF (simpler than ION which needs ION_IOC_SHARE)
  int dmabuf_fd = heap_alloc.fd;
  assert(dmabuf_fd >= 0);

  // Map the DMA-BUF to CPU address space
  void *mmap_addr = mmap(NULL, heap_alloc.len,
                         PROT_READ | PROT_WRITE,
                         MAP_SHARED, dmabuf_fd, 0);
  assert(mmap_addr != MAP_FAILED);

  // Zero-initialize the buffer
  memset(mmap_addr, 0, heap_alloc.len);

  this->len = length;
  this->mmap_len = heap_alloc.len;
  this->addr = mmap_addr;
  this->fd = dmabuf_fd;
  this->handle = 0;  // Not used in DMA-BUF (no handle concept)
  this->frame_id = (uint64_t*)((uint8_t*)this->addr + this->len + PADDING_CL);
}

void VisionBuf::import() {
  // Import a DMA-BUF fd received from another process via VisionIPC
  // Simpler than ION - no need for ION_IOC_IMPORT, just mmap the fd
  int err;
  assert(this->fd >= 0);

  this->addr = mmap(NULL, this->mmap_len, PROT_READ | PROT_WRITE, MAP_SHARED, this->fd, 0);
  assert(this->addr != MAP_FAILED);

  this->frame_id = (uint64_t*)((uint8_t*)this->addr + this->len + PADDING_CL);
}

void VisionBuf::init_cl(cl_device_id device_id, cl_context ctx) {
  // OpenCL integration for Mali-G610 GPU (optional for EnhancedOpenpilot)
  // We primarily use RGA + RKNN, but keep OpenCL support for compatibility
  int err;
  assert(((uintptr_t)this->addr % DEVICE_PAGE_SIZE_CL) == 0);

  // Standard clCreateBuffer with host pointer
  this->buf_cl = clCreateBuffer(ctx,
                              CL_MEM_USE_HOST_PTR,
                              this->len, this->addr, &err);

  // If OpenCL buffer creation fails, that's okay - we use RGA/RKNN
  if (err != 0) {
    fprintf(stderr, "Warning: OpenCL buffer creation failed (err=%d), continuing without OpenCL\n", err);
    this->buf_cl = nullptr;
  }
}

int VisionBuf::sync(int dir) {
  // Cache synchronization for DMA-BUF (replaces ION_IOC_CLEAN/INV_CACHES)
  // Based on lubancat dma_sync_device_to_cpu / dma_sync_cpu_to_device
  struct dma_buf_sync sync = {0};

  // Start sync cycle
  if (dir == VISIONBUF_SYNC_FROM_DEVICE) {
    // Hardware wrote, prepare for CPU read
    sync.flags = DMA_BUF_SYNC_START | DMA_BUF_SYNC_RW;
  } else {
    // CPU wrote, prepare for hardware read
    sync.flags = DMA_BUF_SYNC_START | DMA_BUF_SYNC_RW;
  }

  int err = HANDLE_EINTR(ioctl(this->fd, DMA_BUF_IOCTL_SYNC, &sync));

  // End sync cycle
  if (err == 0) {
    sync.flags = DMA_BUF_SYNC_END | DMA_BUF_SYNC_RW;
    HANDLE_EINTR(ioctl(this->fd, DMA_BUF_IOCTL_SYNC, &sync));
  }

  return err;
}

int VisionBuf::free() {
  // Clean up DMA-BUF resources (simpler than ION which needs ION_IOC_FREE)
  int err = 0;

  // Release OpenCL buffer if created
  if (this->buf_cl) {
    err = clReleaseMemObject(this->buf_cl);
    if (err != 0) return err;
  }

  // Unmap the buffer
  err = munmap(this->addr, this->mmap_len);
  if (err != 0) return err;

  // Close the DMA-BUF fd (kernel handles cleanup automatically)
  err = close(this->fd);

  return err;
}
