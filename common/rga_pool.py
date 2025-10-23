"""Python bindings for RGA buffer pool using hardware-accelerated resize."""
import os
import ctypes
import mmap
import numpy as np
from enum import IntEnum
from typing import Optional, Tuple
from msgq.visionipc import VisionStreamType


class RgaSURF_FORMAT(IntEnum):
    """RGA surface formats matching rga.h definitions."""
    RK_FORMAT_YCbCr_420_SP = 0x10  # NV12
    RK_FORMAT_RGB_888 = 0x00


class RGAPool:
    """Python wrapper for C++ CameraRGAPool with hardware-accelerated resize."""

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
        self.rga_operations = 0
        self.cache_hits = 0
        self.cache_misses = 0

        # For zero-copy import of RGA library when it's compiled
        self._rga_lib = None
        self._try_load_rga_lib()

    def _try_load_rga_lib(self):
        """Try to load compiled RGA library (future optimization)."""
        # TODO: Load librga_pool.so when available
        # For now, use pure Python implementation
        pass

    def set_input_fd(self, fd: int):
        """Update input DMA-BUF file descriptor for current frame.

        Args:
            fd: DMA-BUF file descriptor from VisionBuf
        """
        self.input_fd = fd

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

    def _resize(self, output: 'RGAOutput') -> bool:
        """Perform RGA hardware resize operation.

        Args:
            output: Target output buffer

        Returns:
            True if successful
        """
        if self.input_fd < 0:
            raise ValueError("Input fd not set - call set_input_fd() first")

        # TODO: Call actual RGA imresize() via ctypes when library is compiled
        # For now, mark as pending hardware integration
        output.valid = False
        self.rga_operations += 1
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


class RGAOutput:
    """Output buffer from RGA resize operation."""

    def __init__(self, width: int, height: int, format: RgaSURF_FORMAT):
        """Create RGA output buffer.

        Args:
            width: Output width
            height: Output height
            format: RGA surface format
        """
        self.width = width
        self.height = height
        self.format = format

        # Calculate aligned strides (RK3588 requires 16-byte alignment)
        ALIGN = 16
        self.wstride = width + (ALIGN - width % ALIGN) % ALIGN
        self.hstride = height + (ALIGN - height % ALIGN) % ALIGN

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
        """Allocate DMA-BUF from Linux DMA heap."""
        try:
            # Open DMA heap device
            heap_fd = os.open('/dev/dma_heap/system-uncached', os.O_RDWR)

            # Allocate buffer (ioctl would go here in full implementation)
            # For now, use regular mmap as fallback
            self.dmabuf_fd = os.open('/tmp/rga_buffer', os.O_RDWR | os.O_CREAT)
            os.ftruncate(self.dmabuf_fd, self.size)

            # Map buffer to CPU address space
            self.virt_addr = mmap.mmap(self.dmabuf_fd, self.size,
                                       mmap.MAP_SHARED, mmap.PROT_READ | mmap.PROT_WRITE)

            os.close(heap_fd)

        except Exception as e:
            print(f"Warning: DMA-BUF allocation failed: {e}")
            # Fallback: use regular memory
            self.virt_addr = bytearray(self.size)
            self.dmabuf_fd = -1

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
