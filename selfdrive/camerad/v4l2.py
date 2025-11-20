#!/usr/bin/env python3
"""
V4L2 Camera Direct Access - FIXED for Lubancat Zero-Copy Compliance
Based on lubancat v4l2cam.cpp proven patterns for RK3588
Now with DMA-BUF support for true zero-copy operation
"""

import os
import fcntl
import mmap
import ctypes
import numpy as np
from typing import Optional, List, Union
from dataclasses import dataclass

# V4L2 constants from linux/videodev2.h
VIDIOC_QUERYCAP = 0x80685600
VIDIOC_ENUM_FMT = 0xc0405602
VIDIOC_S_FMT = 0xc0d05605
VIDIOC_G_FMT = 0xc0d05604
VIDIOC_S_PARM = 0xc0d05616
VIDIOC_REQBUFS = 0xc0145608
VIDIOC_QUERYBUF = 0xc0445609
VIDIOC_QBUF = 0xc044560f
VIDIOC_DQBUF = 0xc0445611
VIDIOC_STREAMON = 0x40045612
VIDIOC_STREAMOFF = 0x40045613

V4L2_BUF_TYPE_VIDEO_CAPTURE = 1
V4L2_MEMORY_MMAP = 1
V4L2_MEMORY_DMABUF = 4  # ✅ ADDED: DMA-BUF memory type for zero-copy
V4L2_FIELD_INTERLACED = 4

# Format codes
V4L2_PIX_FMT_YUYV = 0x56595559  # 'YUYV'
V4L2_PIX_FMT_MJPEG = 0x47504A4D  # 'MJPG'
V4L2_PIX_FMT_NV12 = 0x3231564E   # 'NV12' - ADDED for hardware processing

# DMA heap constants for zero-copy allocation
DMA_HEAP_UNCACHE_PATH = "/dev/dma_heap/system-uncached"
DMA_HEAP_PATH = "/dev/dma_heap/system"
DMA_HEAP_IOCTL_ALLOC = 0xC0104800  # _IOWR('H', 0, struct dma_heap_allocation_data)


class v4l2_capability(ctypes.Structure):
    """V4L2 capability structure"""
    _fields_ = [
        ("driver", ctypes.c_char * 16),
        ("card", ctypes.c_char * 32),
        ("bus_info", ctypes.c_char * 32),
        ("version", ctypes.c_uint32),
        ("capabilities", ctypes.c_uint32),
        ("device_caps", ctypes.c_uint32),
        ("reserved", ctypes.c_uint32 * 3),
    ]


class v4l2_pix_format(ctypes.Structure):
    """V4L2 pixel format structure"""
    _fields_ = [
        ("width", ctypes.c_uint32),
        ("height", ctypes.c_uint32),
        ("pixelformat", ctypes.c_uint32),
        ("field", ctypes.c_uint32),
        ("bytesperline", ctypes.c_uint32),
        ("sizeimage", ctypes.c_uint32),
        ("colorspace", ctypes.c_uint32),
        ("priv", ctypes.c_uint32),
        ("flags", ctypes.c_uint32),
        ("ycbcr_enc", ctypes.c_uint32),
        ("quantization", ctypes.c_uint32),
        ("xfer_func", ctypes.c_uint32),
    ]


class v4l2_buffer(ctypes.Structure):
    """V4L2 buffer structure with DMA-BUF support"""
    _fields_ = [
        ("index", ctypes.c_uint32),
        ("type", ctypes.c_uint32),
        ("bytesused", ctypes.c_uint32),
        ("flags", ctypes.c_uint32),
        ("field", ctypes.c_uint32),
        ("timestamp", ctypes.c_uint64),
        ("timecode", ctypes.c_uint32 * 2),
        ("sequence", ctypes.c_uint32),
        ("memory", ctypes.c_uint32),
        ("m", ctypes.c_uint32 * 4),  # Union for MMAP/DMA-BUF
        ("length", ctypes.c_uint32),
        ("reserved2", ctypes.c_uint32),
        ("reserved", ctypes.c_uint32 * 4),
    ]


class v4l2_requestbuffers(ctypes.Structure):
    """V4L2 request buffers structure"""
    _fields_ = [
        ("count", ctypes.c_uint32),
        ("type", ctypes.c_uint32),
        ("memory", ctypes.c_uint32),
        ("reserved", ctypes.c_uint32 * 2),
    ]


class v4l2_plane(ctypes.Structure):
    """V4L2 plane structure for DMA-BUF"""
    _fields_ = [
        ("bytesused", ctypes.c_uint32),
        ("length", ctypes.c_uint32),
        ("m", ctypes.c_uint32 * 3),  # Union for memory type
        ("data_offset", ctypes.c_uint32),
        ("reserved", ctypes.c_uint32 * 11),
    ]


@dataclass
class V4L2Buffer:
    """Enhanced V4L2 buffer with DMA-BUF support"""
    index: int
    mmap_obj: Optional[mmap.mmap] = None
    dmabuf_fd: int = -1  # ✅ ADDED: DMA-BUF file descriptor
    length: int = 0
    bytesused: int = 0


class LubancatV4L2CameraFixed:
    """
    Fixed V4L2 camera implementation with DMA-BUF zero-copy support
    Maintains backward compatibility while enabling true zero-copy operation
    """
    
    def __init__(self, device_path: str, width: int = 1280, height: int = 720, fps: int = 20, use_dmabuf: bool = True):
        self.device_path = device_path
        self.width = width
        self.height = height
        self.fps = fps
        self.use_dmabuf = use_dmabuf  # ✅ ADDED: Enable DMA-BUF mode
        self.fd = -1
        self.buffers = []
        self.current_buffer = 0
        self.frame_count = 0
        
        # DMA heap for zero-copy allocation
        self.dma_heap_fd = -1
        
    def open(self) -> bool:
        """Open camera with DMA-BUF zero-copy support"""
        try:
            print(f"🎬 Opening V4L2 camera: {self.device_path}")
            print(f"   Resolution: {self.width}x{self.height}@{self.fps}fps")
            print(f"   Zero-copy mode: {'DMA-BUF' if self.use_dmabuf else 'MMAP (legacy)'}")
            
            self.fd = os.open(self.device_path, os.O_RDWR | os.O_NONBLOCK)
            
            # Query capabilities
            self._query_capabilities()
            
            # Set format
            self._set_format()
            
            # Initialize buffers based on mode
            if self.use_dmabuf:
                self._init_dmabuf_buffers()
            else:
                self._init_mmap_buffers()  # Legacy fallback
            
            # Start streaming
            self._start_streaming()
            
            print(f"✅ V4L2 camera opened successfully")
            return True
            
        except Exception as e:
            print(f"❌ Failed to open camera {self.device_path}: {e}")
            self.close()
            return False
    
    def close(self):
        """Close camera and cleanup resources"""
        if self.fd >= 0:
            self._stop_streaming()
            os.close(self.fd)
            self.fd = -1
        
        # Cleanup DMA-BUF file descriptors
        for buffer in self.buffers:
            if buffer.dmabuf_fd >= 0:
                os.close(buffer.dmabuf_fd)
        
        # Cleanup DMA heap
        if self.dma_heap_fd >= 0:
            os.close(self.dma_heap_fd)
            self.dma_heap_fd = -1
        
        self.buffers.clear()
        print(f"🛑 Camera closed. Frames captured: {self.frame_count}")
    
    def _query_capabilities(self):
        """Query V4L2 capabilities"""
        cap = v4l2_capability()
        fcntl.ioctl(self.fd, VIDIOC_QUERYCAP, cap)
        
        driver = cap.driver.decode('utf-8').strip('\x00')
        card = cap.card.decode('utf-8').strip('\x00')
        
        print(f"   Driver: {driver}")
        print(f"   Card: {card}")
        print(f"   Capabilities: 0x{cap.capabilities:08x}")
    
    def _set_format(self):
        """Set V4L2 format with NV12 for hardware processing"""
        fmt = v4l2_pix_format()
        fmt.width = self.width
        fmt.height = self.height
        fmt.pixelformat = V4L2_PIX_FMT_NV12  # Use NV12 for hardware
        fmt.field = V4L2_FIELD_INTERLACED
        
        fcntl.ioctl(self.fd, VIDIOC_S_FMT, fmt)
        
        # Update with actual values
        self.width = fmt.width
        self.height = fmt.height
        
        if fmt.pixelformat != V4L2_PIX_FMT_NV12:
            print(f"⚠️  Driver adjusted format to: 0x{fmt.pixelformat:08x}")
    
    def _allocate_dmabuf(self, size: int) -> int:
        """Allocate DMA-BUF from DMA heap"""
        if self.dma_heap_fd < 0:
            try:
                self.dma_heap_fd = os.open(DMA_HEAP_UNCACHE_PATH, os.O_RDWR | os.O_CLOEXEC)
            except OSError:
                self.dma_heap_fd = os.open(DMA_HEAP_PATH, os.O_RDWR | os.O_CLOEXEC)
        
        # DMA heap allocation structure
        heap_alloc = ctypes.c_uint64 * 4  # len, fd, fd_flags, heap_flags
        alloc_data = heap_alloc(size + 4096, 0, os.O_RDWR | os.O_CLOEXEC, 0)
        
        try:
            result = fcntl.ioctl(self.dma_heap_fd, DMA_HEAP_IOCTL_ALLOC, alloc_data)
            dmabuf_fd = alloc_data[1]  # fd field
            
            if dmabuf_fd < 0:
                raise OSError("DMA-BUF allocation failed")
                
            return dmabuf_fd
            
        except OSError as e:
            raise OSError(f"DMA heap allocation failed: {e}")
    
    def _init_dmabuf_buffers(self, count: int = 4):
        """Initialize DMA-BUF buffers for zero-copy"""
        print(f"   Initializing {count} DMA-BUF buffers...")
        
        req = v4l2_requestbuffers()
        req.count = count
        req.type = V4L2_BUF_TYPE_VIDEO_CAPTURE
        req.memory = V4L2_MEMORY_DMABUF  # ✅ KEY: Use DMA-BUF memory
        
        fcntl.ioctl(self.fd, VIDIOC_REQBUFS, req)
        
        actual_count = req.count
        print(f"   Allocated {actual_count} DMA-BUF buffers")
        
        # Create buffer objects
        self.buffers = []
        buffer_size = self.width * self.height * 3 // 2  # NV12 format
        
        for i in range(actual_count):
            dmabuf_fd = self._allocate_dmabuf(buffer_size)
            
            buffer = V4L2Buffer(
                index=i,
                dmabuf_fd=dmabuf_fd,
                length=buffer_size
            )
            
            self.buffers.append(buffer)
            print(f"   DMA buffer {i}: fd={dmabuf_fd}, size={buffer_size}")
    
    def _init_mmap_buffers(self, count: int = 4):
        """Initialize MMAP buffers for backward compatibility"""
        print(f"   Initializing {count} MMAP buffers (legacy mode)...")
        
        req = v4l2_requestbuffers()
        req.count = count
        req.type = V4L2_BUF_TYPE_VIDEO_CAPTURE
        req.memory = V4L2_MEMORY_MMAP  # Legacy MMAP mode
        
        fcntl.ioctl(self.fd, VIDIOC_REQBUFS, req)
        
        actual_count = req.count
        print(f"   Allocated {actual_count} MMAP buffers")
        
        # Create MMAP buffers (legacy)
        self.buffers = []
        
        for i in range(actual_count):
            buf = v4l2_buffer()
            buf.type = V4L2_BUF_TYPE_VIDEO_CAPTURE
            buf.memory = V4L2_MEMORY_MMAP
            buf.index = i
            
            fcntl.ioctl(self.fd, VIDIOC_QUERYBUF, buf)
            
            # MMAP the buffer
            mm = mmap.mmap(
                self.fd,
                buf.length,
                mmap.MAP_SHARED | mmap.PROT_READ,
                offset=buf.m[0]  # mmap offset
            )
            
            buffer = V4L2Buffer(
                index=i,
                mmap_obj=mm,
                length=buf.length
            )
            
            self.buffers.append(buffer)
    
    def _start_streaming(self):
        """Start V4L2 streaming"""
        buf_type = ctypes.c_uint32(V4L2_BUF_TYPE_VIDEO_CAPTURE)
        fcntl.ioctl(self.fd, VIDIOC_STREAMON, buf_type)
        print("   Streaming started")
    
    def _stop_streaming(self):
        """Stop V4L2 streaming"""
        if self.fd >= 0:
            try:
                buf_type = ctypes.c_uint32(V4L2_BUF_TYPE_VIDEO_CAPTURE)
                fcntl.ioctl(self.fd, VIDIOC_STREAMOFF, buf_type)
                print("   Streaming stopped")
            except:
                pass
    
    def queue_buffer(self, buffer: V4L2Buffer) -> bool:
        """Queue buffer for capture"""
        try:
            buf = v4l2_buffer()
            buf.type = V4L2_BUF_TYPE_VIDEO_CAPTURE
            buf.index = buffer.index
            
            if self.use_dmabuf:
                buf.memory = V4L2_MEMORY_DMABUF
                buf.m[0] = buffer.dmabuf_fd  # Pass DMA-BUF fd
            else:
                buf.memory = V4L2_MEMORY_MMAP
            
            fcntl.ioctl(self.fd, VIDIOC_QBUF, buf)
            return True
            
        except OSError as e:
            print(f"❌ Failed to queue buffer: {e}")
            return False
    
    def dequeue_buffer(self, timeout: float = 1.0) -> Optional[V4L2Buffer]:
        """Dequeue completed buffer"""
        try:
            # Use select for timeout support
            import select
            ready, _, _ = select.select([self.fd], [], [], timeout)
            
            if not ready:
                return None
            
            buf = v4l2_buffer()
            buf.type = V4L2_BUF_TYPE_VIDEO_CAPTURE
            buf.memory = V4L2_MEMORY_DMABUF if self.use_dmabuf else V4L2_MEMORY_MMAP
            
            fcntl.ioctl(self.fd, VIDIOC_DQBUF, buf)
            
            # Update buffer info
            buffer = self.buffers[buf.index]
            buffer.bytesused = buf.bytesused
            
            return buffer
            
        except OSError as e:
            if e.errno != 11:  # EAGAIN
                print(f"❌ Failed to dequeue buffer: {e}")
            return None
    
    def capture_frame(self) -> Optional[np.ndarray]:
        """
        Capture frame - maintains backward compatibility
        In DMA-BUF mode: returns None (use get_frame_dmabuf() instead)
        In MMAP mode: returns numpy array (legacy behavior)
        """
        buffer = self.dequeue_buffer()
        if buffer is None:
            return None
        
        if self.use_dmabuf:
            # Zero-copy mode - don't read data, just return None
            # User should call get_frame_dmabuf() to get DMA-BUF fd
            self.frame_count += 1
            return None
        else:
            # Legacy MMAP mode - read data for backward compatibility
            if buffer.mmap_obj:
                buffer.mmap_obj.seek(0)
                frame_data = buffer.mmap_obj.read(buffer.bytesused)
                
                # Convert to numpy array (NV12 format)
                frame = np.frombuffer(frame_data, dtype=np.uint8)
                
                # Reshape for NV12 (Y plane + UV plane)
                y_size = self.width * self.height
                if len(frame) >= y_size * 3 // 2:
                    frame = frame.reshape((self.height * 3 // 2, self.width))
                
                self.frame_count += 1
                return frame
            else:
                return None
    
    def get_frame_dmabuf(self) -> Optional[int]:
        """
        Get frame as DMA-BUF file descriptor (zero-copy)
        Returns DMA-BUF fd directly without any memory copying
        """
        if not self.use_dmabuf:
            print("❌ DMA-BUF mode not enabled")
            return None
        
        buffer = self.dequeue_buffer()
        if buffer is None:
            return None
        
        if buffer.dmabuf_fd < 0:
            print("❌ Invalid DMA-BUF file descriptor")
            return None
        
        self.frame_count += 1
        
        # Return DMA-BUF fd directly - this is the key zero-copy operation!
        # No memory copying, no buffer reading - just pass the fd
        return buffer.dmabuf_fd
    
    def queue_dmabuf_for_reuse(self, dmabuf_fd: int) -> bool:
        """Queue DMA-BUF buffer for reuse"""
        if not self.use_dmabuf:
            return False
        
        # Find buffer with matching DMA-BUF fd
        for buffer in self.buffers:
            if buffer.dmabuf_fd == dmabuf_fd:
                return self.queue_buffer(buffer)
        
        return False
    
    @property
    def resolution(self) -> tuple:
        """Get current resolution"""
        return (self.width, self.height)
    
    @property
    def frame_rate(self) -> int:
        """Get frame rate"""
        return self.fps
    
    @property
    def is_zero_copy(self) -> bool:
        """Check if zero-copy mode is enabled"""
        return self.use_dmabuf


class V4L2CameraLegacy:
    """
    Legacy wrapper for backward compatibility
    Maintains same API as original but uses fixed implementation internally
    """
    
    def __init__(self, device_path: str, width: int = 1280, height: int = 720, fps: int = 20, enable_zero_copy: bool = True):
        self.camera = LubancatV4L2CameraFixed(device_path, width, height, fps, use_dmabuf=enable_zero_copy)
        self.device_path = device_path
        self._width = width
        self._height = height
        self._fps = fps
        
    def open(self) -> bool:
        """Open camera"""
        return self.camera.open()
    
    def close(self):
        """Close camera"""
        self.camera.close()
    
    def capture_frame(self) -> Optional[np.ndarray]:
        """Capture frame (maintains legacy API)"""
        return self.camera.capture_frame()
    
    def get_frame_dmabuf(self) -> Optional[int]:
        """Get frame as DMA-BUF fd (new zero-copy method)"""
        return self.camera.get_frame_dmabuf()
    
    def is_zero_copy_enabled(self) -> bool:
        """Check if zero-copy is enabled"""
        return self.camera.is_zero_copy
    
    @property
    def frame_width(self) -> int:
        return self.camera.width
    
    @property
    def frame_height(self) -> int:
        return self.camera.height
    
    @property
    def fps(self) -> int:
        return self.camera.frame_rate


# ✅ FIXED: Backward compatibility wrapper
class V4L2Camera:
    """
    Fixed V4L2 camera with lubancat zero-copy compliance
    Drop-in replacement for original implementation
    """
    
    def __init__(self, device_path: str, width: int = 1280, height: int = 720, fps: int = 20):
        # Use new fixed implementation with zero-copy enabled by default
        self._impl = V4L2CameraLegacy(device_path, width, height, fps, enable_zero_copy=True)
        
        # Legacy attributes for compatibility
        self.device_path = device_path
        self.width = width
        self.height = height
        self.fps = fps
        
    def open(self) -> bool:
        """Open camera"""
        return self._impl.open()
    
    def close(self):
        """Close camera"""
        self._impl.close()
    
    def capture_frame(self) -> Optional[np.ndarray]:
        """
        Capture frame - maintains API compatibility
        Note: In zero-copy mode, this returns None. Use get_frame_dmabuf() for zero-copy operation.
        """
        return self._impl.capture_frame()
    
    def get_frame_dmabuf(self) -> Optional[int]:
        """
        Get frame as DMA-BUF file descriptor (zero-copy)
        This is the new zero-copy method that returns DMA-BUF fd directly
        """
        return self._impl.get_frame_dmabuf()
    
    @property
    def resolution(self) -> tuple:
        """Get camera resolution"""
        return (self._impl.frame_width, self._impl.frame_height)
    
    @property
    def frame_rate(self) -> int:
        """Get frame rate"""
        return self._impl.fps
    
    @property
    def is_zero_copy(self) -> bool:
        """Check if zero-copy mode is available"""
        return self._impl.is_zero_copy_enabled()


if __name__ == "__main__":
    # Test the fixed implementation
    import sys
    
    if len(sys.argv) > 1:
        device_path = sys.argv[1]
    else:
        device_path = "/dev/video0"
    
    print(f"Testing FIXED Lubancat V4L2 camera on {device_path}")
    
    # Test with zero-copy enabled (default)
    camera = V4L2Camera(device_path, 1280, 720, 20)
    
    if camera.open():
        print("✅ Fixed V4L2 camera opened successfully!")
        print(f"   Zero-copy available: {camera.is_zero_copy}")
        print(f"   Resolution: {camera.resolution}")
        print(f"   Frame rate: {camera.frame_rate}")
        
        # Test zero-copy method
        dmabuf_fd = camera.get_frame_dmabuf()
        if dmabuf_fd is not None:
            print(f"✅ Got frame as DMA-BUF fd: {dmabuf_fd}")
            print("   Ready for zero-copy integration with VisionIPC!")
        else:
            print("⚠️  No frame available (camera might not be streaming)")
        
        camera.close()
    else:
        print("❌ Failed to open camera")
        sys.exit(1)
