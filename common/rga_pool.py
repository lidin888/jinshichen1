"""Python bindings for RGA buffer pool using hardware-accelerated resize.

This module provides both DMA-BUF zero-copy and numpy array interfaces
to RK3588 RGA hardware, with output buffer caching and shared YOLO buffers.

Replaces old selfdrive/camerad/rga_resize.py with superior architecture:
- Output buffer caching (avoid reallocation)
- Shared YOLO buffer manager (all 3 YOLO models → 1 buffer)
- Supports both DMA-BUF fd and numpy array inputs
- Hardware acceleration via RGA library
"""
import os
import ctypes
import mmap
import fcntl
import numpy as np
from enum import IntEnum
from typing import Optional, Tuple, Union
from msgq.visionipc import VisionStreamType


class RgaSURF_FORMAT(IntEnum):
    """RGA surface formats matching rga.h definitions."""
    RK_FORMAT_YCbCr_420_SP = 0x10  # NV12
    RK_FORMAT_YCbCr_422_SP = 0x11  # NV16
    RK_FORMAT_RGB_888 = 0x00
    RK_FORMAT_BGR_888 = 0x01


# RGA buffer descriptor (from im2d_type.h)
class rga_buffer_t(ctypes.Structure):
    """RGA buffer descriptor matching librga.so ABI."""
    _fields_ = [
        ("vir_addr", ctypes.c_void_p),  # Virtual address (numpy arrays)
        ("phy_addr", ctypes.c_void_p),  # Physical address (unused)
        ("fd", ctypes.c_int),            # DMA-BUF file descriptor
        ("width", ctypes.c_int),
        ("height", ctypes.c_int),
        ("wstride", ctypes.c_int),       # Width stride (aligned)
        ("hstride", ctypes.c_int),       # Height stride (aligned)
        ("format", ctypes.c_int),
    ]


class RGAPool:
    """Hardware-accelerated resize pool with buffer caching.

    Supports both DMA-BUF (zero-copy) and numpy array (OpenCV) inputs.
    """

    def __init__(self, camera_width: int, camera_height: int, stream_type: VisionStreamType):
        """Initialize RGA pool for a camera stream.

        Args:
            camera_width: Camera native width
            camera_height: Camera native height
            stream_type: Vision stream type for this camera
        """
        self.camera_width = camera_width
        self.camera_height = camera_height
        self.stream_type = stream_type
        self.outputs: dict[str, 'RGAOutput'] = {}  # Cached output buffers
        self.input_fd = -1
        self.input_array: Optional[np.ndarray] = None
        self.input_format: Optional[RgaSURF_FORMAT] = None  # Explicit format or None for auto-detect
        self.rga_operations = 0
        self.cache_hits = 0
        self.cache_misses = 0

        # Load RGA library
        self._rga_lib = None
        self._imresize = None
        self._rga_available = False
        self._try_load_rga_lib()

    def _try_load_rga_lib(self):
        """Load RGA library and setup function signatures."""
        try:
            # Try third_party/rga first, then system library
            rga_paths = [
                'third_party/rga/lib/librga.so',  # Our self-contained version
                '/usr/lib/aarch64-linux-gnu/librga.so',  # System library
            ]

            for path in rga_paths:
                try:
                    self._rga_lib = ctypes.CDLL(path)
                    break
                except OSError:
                    continue

            if self._rga_lib is None:
                print("⚠️ RGA library not found - will use software fallback")
                return

            # Setup imresize function signature
            self._imresize = self._rga_lib.imresize
            self._imresize.argtypes = [rga_buffer_t, rga_buffer_t]
            self._imresize.restype = ctypes.c_int

            self._rga_available = True
            print(f"✅ RGA hardware acceleration available")

        except Exception as e:
            print(f"⚠️ RGA library load failed: {e} - will use software fallback")
            self._rga_available = False

        # Setup imcheck function (validation before resize)
        if self._rga_available:
            try:
                self._imcheck = self._rga_lib.imcheck
                # Note: imcheck takes 4 args: src, dst, src_rect, dst_rect
                # For simple resize, we pass empty rects (0,0,0,0)
                # so we'll skip imcheck for now to keep it simple
                self._imcheck = None  # Disabled for simplicity
            except AttributeError:
                self._imcheck = None

    def set_input_fd(self, fd: int):
        """Update input DMA-BUF file descriptor for current frame.

        Args:
            fd: DMA-BUF file descriptor from VisionBuf
        """
        self.input_fd = fd
        self.input_array = None  # Clear numpy array input

    def set_input_array(self, array: np.ndarray, format: Optional[RgaSURF_FORMAT] = None):
        """Update input from numpy array (for OpenCV compatibility).

        Args:
            array: Numpy array (BGR or RGB format)
            format: Explicit format specification. If None, will auto-detect from shape:
                    - (H, W, 3) → BGR (OpenCV default)
                    - (H, W) → Grayscale (Y8)
        """
        if not isinstance(array, np.ndarray):
            raise TypeError(f"Expected numpy array, got {type(array)}")

        self.input_array = np.ascontiguousarray(array)  # Ensure contiguous memory
        self.input_format = format  # Store explicit format (or None for auto-detect)
        self.input_fd = -1  # Clear fd input

    def get_output(self, target_width: int, target_height: int,
                   format: RgaSURF_FORMAT = RgaSURF_FORMAT.RK_FORMAT_YCbCr_420_SP) -> 'RGAOutput':
        """Get or create output buffer with specified dimensions.

        This method caches buffers to avoid recreating same sizes.

        Args:
            target_width: Target width
            target_height: Target height
            format: RGA surface format

        Returns:
            RGAOutput with resized data
        """
        cache_key = f"{target_width}x{target_height}_{format}"

        if cache_key in self.outputs:
            self.cache_hits += 1
            output = self.outputs[cache_key]
            # Perform RGA resize operation
            self._resize(output)
            return output

        # Cache miss - create new output buffer
        self.cache_misses += 1
        output = RGAOutput(target_width, target_height, format)
        self.outputs[cache_key] = output

        # Perform RGA resize operation
        self._resize(output)
        return output

    def get_yolo_buffer(self) -> 'RGAOutput':
        """Get 640x640 RGB buffer for YOLO models (convenience method).

        Returns:
            RGAOutput with 640x640 RGB data
        """
        return self.get_output(640, 640, RgaSURF_FORMAT.RK_FORMAT_RGB_888)

    def resize_for_yolo(self, input_bgr: np.ndarray) -> np.ndarray:
        """Convenience method: resize BGR image for YOLO inference.

        This is a drop-in replacement for the old RGAResize pattern used in
        leftd.py and rightd.py.

        Args:
            input_bgr: Input BGR image from OpenCV

        Returns:
            640x640 RGB numpy array for YOLO
        """
        import cv2
        self.set_input_array(input_bgr)
        output = self.get_yolo_buffer()
        return output.to_numpy() if output.valid else cv2.resize(input_bgr, (640, 640))

    def _resize(self, output: 'RGAOutput') -> bool:
        """Perform RGA hardware resize operation.

        Args:
            output: Target output buffer

        Returns:
            True if successful

        Raises:
            ValueError: If input is invalid
        """
        # Priority 1: Input validation
        if self.input_fd < 0 and self.input_array is None:
            raise ValueError("No input set - call set_input_fd() or set_input_array() first")

        # Validate numpy array input
        if self.input_array is not None:
            if self.input_array.size == 0:
                raise ValueError("Input array is empty")
            if len(self.input_array.shape) < 2:
                raise ValueError(f"Input array must be 2D or 3D, got shape: {self.input_array.shape}")

            h, w = self.input_array.shape[:2]
            if h <= 0 or w <= 0:
                raise ValueError(f"Invalid input dimensions: {w}x{h}")
            # Reject size mismatch - pool must be created with correct dimensions
            if h != self.camera_height or w != self.camera_width:
                raise ValueError(
                    f"Input size {w}x{h} doesn't match pool size {self.camera_width}x{self.camera_height}. "
                    f"Create a new RGAPool with the correct dimensions."
                )

        # Use software fallback if RGA not available
        if not self._rga_available or self._imresize is None:
            return self._software_resize(output)

        try:
            # Build source RGA buffer descriptor
            src_buf = rga_buffer_t()

            if self.input_fd >= 0:
                # DMA-BUF zero-copy path
                src_buf.fd = self.input_fd
                src_buf.vir_addr = 0
            elif self.input_array is not None:
                # Numpy array path (for OpenCV compatibility)
                src_buf.fd = -1
                src_buf.vir_addr = self.input_array.ctypes.data
            else:
                output.valid = False
                return False

            src_buf.width = self.camera_width
            src_buf.height = self.camera_height

            # Priority 3: Align source buffer strides (RK3588 requirement)
            ALIGN = 16  # RK3588 requires 16-byte alignment
            src_buf.wstride = self.camera_width + (ALIGN - self.camera_width % ALIGN) % ALIGN
            src_buf.hstride = self.camera_height  # Height doesn't require alignment

            # Determine source format from input
            if self.input_array is not None:
                # Use explicit format if provided, otherwise auto-detect from shape
                if self.input_format is not None:
                    src_buf.format = int(self.input_format)
                elif len(self.input_array.shape) == 3 and self.input_array.shape[2] == 3:
                    src_buf.format = int(RgaSURF_FORMAT.RK_FORMAT_BGR_888)  # OpenCV is BGR
                elif len(self.input_array.shape) == 2:
                    src_buf.format = int(RgaSURF_FORMAT.RK_FORMAT_YCbCr_420_SP)  # Grayscale → NV12
                else:
                    raise ValueError(f"Unsupported input array shape: {self.input_array.shape}")
            else:
                # DMA-BUF input - assume NV12 from camera
                src_buf.format = int(RgaSURF_FORMAT.RK_FORMAT_YCbCr_420_SP)

            # Build destination RGA buffer descriptor
            dst_buf = rga_buffer_t()
            if output.dmabuf_fd >= 0:
                dst_buf.fd = output.dmabuf_fd
                dst_buf.vir_addr = 0
            else:
                dst_buf.fd = -1
                dst_buf.vir_addr = output.virt_addr.ctypes.data if isinstance(output.virt_addr, np.ndarray) else (
                    ctypes.cast(output.virt_addr, ctypes.c_void_p).value if isinstance(output.virt_addr, (bytearray, mmap.mmap)) else 0
                )
            dst_buf.width = output.width
            dst_buf.height = output.height
            dst_buf.wstride = output.wstride
            dst_buf.hstride = output.hstride
            dst_buf.format = int(output.format)

            # Call RGA hardware resize
            ret = self._imresize(src_buf, dst_buf)
            self.rga_operations += 1

            if ret != 0:
                print(f"⚠️ RGA resize failed (ret={ret}), falling back to software")
                return self._software_resize(output)

            output.valid = True
            return True

        except Exception as e:
            print(f"⚠️ RGA resize error: {e}, falling back to software")
            return self._software_resize(output)

    def _software_resize(self, output: 'RGAOutput') -> bool:
        """Software fallback using OpenCV.

        Args:
            output: Target output buffer

        Returns:
            True if successful
        """
        try:
            import cv2

            # Get source image
            if self.input_array is not None:
                src = self.input_array
            elif self.input_fd >= 0:
                # Can't read from fd in software fallback
                output.valid = False
                return False
            else:
                output.valid = False
                return False

            # Resize with OpenCV
            resized = cv2.resize(src, (output.width, output.height))

            # Convert format if needed
            if output.format == RgaSURF_FORMAT.RK_FORMAT_YCbCr_420_SP and len(resized.shape) == 3:
                # BGR → NV12 conversion
                yuv = cv2.cvtColor(resized, cv2.COLOR_BGR2YUV_I420)
                height, width = resized.shape[:2]

                # Extract Y, U, V planes from I420
                y_plane = yuv[:height, :]
                u_plane = yuv[height:height + height//4, :width//2]
                v_plane = yuv[height + height//4:height + height//2, :width//2]

                # Reshape and interleave for NV12
                u_reshaped = u_plane.reshape(-1)
                v_reshaped = v_plane.reshape(-1)
                uv_interleaved = np.empty((u_reshaped.size + v_reshaped.size,), dtype=np.uint8)
                uv_interleaved[0::2] = u_reshaped
                uv_interleaved[1::2] = v_reshaped

                # Combine Y + UV
                nv12_data = np.concatenate([y_plane.flatten(), uv_interleaved])

                # Store in output buffer
                if isinstance(output.virt_addr, bytearray):
                    output.virt_addr[:len(nv12_data)] = nv12_data.tobytes()
                elif isinstance(output.virt_addr, mmap.mmap):
                    output.virt_addr.seek(0)
                    output.virt_addr.write(nv12_data.tobytes())

            elif output.format == RgaSURF_FORMAT.RK_FORMAT_RGB_888:
                # BGR → RGB conversion
                rgb = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB) if len(resized.shape) == 3 else resized

                # Store in output buffer
                rgb_bytes = rgb.flatten().tobytes()
                if isinstance(output.virt_addr, bytearray):
                    output.virt_addr[:len(rgb_bytes)] = rgb_bytes
                elif isinstance(output.virt_addr, mmap.mmap):
                    output.virt_addr.seek(0)
                    output.virt_addr.write(rgb_bytes)

            output.valid = True
            return True

        except Exception as e:
            print(f"❌ Software resize failed: {e}")
            output.valid = False
            return False

    def get_stats(self) -> dict:
        """Get performance statistics.

        Returns:
            Dict with cache hits, misses, and RGA operation count
        """
        return {
            'cache_hits': self.cache_hits,
            'cache_misses': self.cache_misses,
            'rga_operations': self.rga_operations,
            'cached_buffers': len(self.outputs)
        }

    def __del__(self):
        """Cleanup all cached buffers to prevent fd leaks."""
        # RGAOutput.__del__() will be called for each cached buffer
        self.outputs.clear()


class RGAOutput:
    """Output buffer from RGA resize operation."""

    def __init__(self, width: int, height: int, format: RgaSURF_FORMAT):
        """Create RGA output buffer.

        Args:
            width: Output width
            height: Output height
            format: RGA surface format

        Raises:
            ValueError: If dimensions are invalid
        """
        # Priority 2: Output dimension validation
        if width <= 0 or height <= 0:
            raise ValueError(f"Invalid output dimensions: {width}x{height}")

        # RGA hardware limits (from RK3588 datasheet)
        MAX_WIDTH = 8192
        MAX_HEIGHT = 8192
        if width > MAX_WIDTH or height > MAX_HEIGHT:
            raise ValueError(f"Output dimensions {width}x{height} exceed RGA limits {MAX_WIDTH}x{MAX_HEIGHT}")

        self.width = width
        self.height = height
        self.format = format

        # Calculate aligned strides (RK3588 requires 16-byte alignment)
        ALIGN = 16
        self.wstride = width + (ALIGN - width % ALIGN) % ALIGN
        self.hstride = height  # Height doesn't require alignment (per lubancat reference)

        # Calculate buffer size based on format
        if format == RgaSURF_FORMAT.RK_FORMAT_YCbCr_420_SP:
            # NV12: Y plane + UV plane (half size)
            self.size = self.wstride * self.hstride * 3 // 2
        elif format == RgaSURF_FORMAT.RK_FORMAT_RGB_888:
            # RGB: 3 bytes per pixel
            self.size = self.wstride * self.hstride * 3
        else:
            raise ValueError(f"Unsupported format: {format}")

        # Allocate DMA-BUF via /dev/dma_heap/system-uncached
        self.dmabuf_fd = -1
        self.virt_addr = None
        self.valid = False

        self._allocate_dmabuf()

    def _allocate_dmabuf(self):
        """Allocate buffer for RGA operations using DMA-heap when available."""

        class dma_heap_allocation_data(ctypes.Structure):
            _fields_ = [
                ("len", ctypes.c_uint64),
                ("fd", ctypes.c_uint32),
                ("fd_flags", ctypes.c_uint32),
                ("heap_flags", ctypes.c_uint64),
            ]

        IOC_NRBITS = 8
        IOC_TYPEBITS = 8
        IOC_SIZEBITS = 14
        IOC_DIRBITS = 2

        IOC_NRSHIFT = 0
        IOC_TYPESHIFT = IOC_NRSHIFT + IOC_NRBITS
        IOC_SIZESHIFT = IOC_TYPESHIFT + IOC_TYPEBITS
        IOC_DIRSHIFT = IOC_SIZESHIFT + IOC_SIZEBITS

        IOC_NONE = 0
        IOC_WRITE = 1
        IOC_READ = 2

        def _IOWR(type_char: str, nr: int, size: int) -> int:
            return ((IOC_READ | IOC_WRITE) << IOC_DIRSHIFT) | (ord(type_char) << IOC_TYPESHIFT) | (nr << IOC_NRSHIFT) | (size << IOC_SIZESHIFT)

        DMA_HEAP_IOCTL_ALLOC = _IOWR('H', 0x0, ctypes.sizeof(dma_heap_allocation_data))

        try:
            heap_fd = os.open('/dev/dma_heap/system-uncached', os.O_RDWR | os.O_CLOEXEC)
        except OSError:
            heap_fd = -1

        if heap_fd >= 0:
            try:
                alloc = dma_heap_allocation_data()
                alloc.len = ctypes.c_uint64(self.size)
                alloc.fd = ctypes.c_uint32(0)
                alloc.fd_flags = ctypes.c_uint32(os.O_RDWR | os.O_CLOEXEC)
                alloc.heap_flags = ctypes.c_uint64(0)

                fcntl.ioctl(heap_fd, DMA_HEAP_IOCTL_ALLOC, alloc)

                self.dmabuf_fd = alloc.fd
                self.virt_addr = mmap.mmap(self.dmabuf_fd, self.size, mmap.MAP_SHARED, mmap.PROT_READ | mmap.PROT_WRITE)
            except OSError as e:
                print(f"⚠️ DMA heap allocation failed, falling back to heap memory: {e}")
                if self.dmabuf_fd >= 0:
                    os.close(self.dmabuf_fd)
                self.dmabuf_fd = -1
                self.virt_addr = bytearray(self.size)
            finally:
                os.close(heap_fd)
        else:
            # Fallback: regular heap buffer
            self.dmabuf_fd = -1
            self.virt_addr = bytearray(self.size)

    def to_numpy(self) -> np.ndarray:
        """Convert RGA output to numpy array.

        Returns:
            Numpy array with shape appropriate for format
        """
        if not self.valid:
            raise ValueError("RGA output not valid - resize operation failed or pending")

        if self.virt_addr is None:
            raise ValueError("Buffer not mapped")

        # Read from mmap buffer
        if isinstance(self.virt_addr, mmap.mmap):
            self.virt_addr.seek(0)
            data = self.virt_addr.read(self.size)
        else:
            data = bytes(self.virt_addr)

        # Convert to numpy
        arr = np.frombuffer(data, dtype=np.uint8)

        if self.format == RgaSURF_FORMAT.RK_FORMAT_YCbCr_420_SP:
            # NV12 format: return as flat buffer (model expects this)
            # Shape: (height * 3/2, width) for NV12
            return arr[:self.width * self.height * 3 // 2].copy()
        elif self.format == RgaSURF_FORMAT.RK_FORMAT_RGB_888:
            # RGB format: reshape to (height, width, 3)
            return arr[:self.width * self.height * 3].reshape(self.height, self.width, 3).copy()
        else:
            return arr

    def __del__(self):
        """Cleanup resources."""
        if isinstance(self.virt_addr, mmap.mmap):
            self.virt_addr.close()
        if self.dmabuf_fd >= 0:
            try:
                os.close(self.dmabuf_fd)
            except:
                pass


class SharedYOLOBufferManager:
    """Singleton manager for shared 640x640 RGB buffer across all YOLO models."""

    _instance: Optional['SharedYOLOBufferManager'] = None
    _shared_pool: Optional[RGAPool] = None

    @classmethod
    def instance(cls) -> 'SharedYOLOBufferManager':
        """Get singleton instance."""
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def get_shared_buffer(self, input_fd: int, input_width: int,
                         input_height: int, stream_type: VisionStreamType) -> RGAOutput:
        """Get shared 640x640 RGB buffer for YOLO models.

        Args:
            input_fd: Input camera DMA-BUF fd
            input_width: Camera native width
            input_height: Camera native height
            stream_type: Vision stream type

        Returns:
            RGAOutput with 640x640 RGB data
        """
        # Create pool for this camera if not exists
        cache_key = f"{input_width}x{input_height}_{stream_type}"
        if self._shared_pool is None or cache_key not in str(self._shared_pool):
            self._shared_pool = RGAPool(input_width, input_height, stream_type)

        self._shared_pool.set_input_fd(input_fd)
        return self._shared_pool.get_yolo_buffer()


# Example usage in modeld
if __name__ == "__main__":
    # Example: Road camera preprocessing for modeld
    road_pool = RGAPool(1928, 1208, VisionStreamType.VISION_STREAM_ROAD)

    # Set input fd from VisionBuf
    # road_pool.set_input_fd(buf.fd)

    # Get 512x256 NV12 buffer for modeld
    model_input = road_pool.get_output(512, 256, RgaSURF_FORMAT.RK_FORMAT_YCbCr_420_SP)

    # Convert to numpy and feed to RKNN
    # if model_input.valid:
    #     input_data = model_input.to_numpy()
    #     # Feed to RKNN...

    # Get stats
    print(f"RGA pool stats: {road_pool.get_stats()}")
