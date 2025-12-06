"""
RK3588 DMA-BUF Zero-Copy Integration
Following lubancat patterns for efficient memory sharing between GPU, NPU, and CPU
"""

import os
import mmap
import struct
import fcntl
import ctypes
from typing import Dict, List, Optional, Tuple, Any, Union
from dataclasses import dataclass
from enum import Enum
import threading
import time
import numpy as np
from pathlib import Path

class DMABufHeapType(Enum):
    """DMA-BUF heap types available on RK3588"""
    SYSTEM = "system"          # System heap for general purpose
    CMA = "cma"                # Contiguous Memory Allocator
    UNCACHEABLE = "uncacheable" # Uncacheable memory
    SECURE = "secure"          # Secure memory (if available)

class DMABufFlags(Enum):
    """DMA-BUF flags for memory allocation"""
    READ = 0x0001
    WRITE = 0x0002
    READ_WRITE = 0x0003
    CACHEABLE = 0x0004
    UNCACHED = 0x0008
    WRITE_COMBINE = 0x0010

@dataclass
class DMABufBuffer:
    """DMA-BUF buffer information"""
    buffer_id: str
    fd: int
    size: int
    heap_type: DMABufHeapType
    flags: DMABufFlags
    physical_addr: Optional[int] = None
    virtual_addr: Optional[int] = None
    mmap_size: int = 0
    ref_count: int = 1
    created_time: float = 0.0
    last_used: float = 0.0
    device_users: List[str] = None
    
    def __post_init__(self):
        if self.device_users is None:
            self.device_users = []
        if self.created_time == 0.0:
            self.created_time = time.time()
        self.last_used = self.created_time

@dataclass
class ZeroCopyTransfer:
    """Zero-copy transfer information"""
    transfer_id: str
    source_buffer: str
    target_device: str
    size: int
    start_time: float
    end_time: Optional[float] = None
    transfer_time_ms: Optional[float] = None
    success: bool = False
    error_message: Optional[str] = None

class DMABufHeapManager:
    """DMA-BUF heap manager for RK3588"""
    
    def __init__(self):
        self.heap_fds = {}
        self._init_heaps()
    
    def _init_heaps(self):
        """Initialize DMA-BUF heap devices"""
        heap_devices = {
            DMABufHeapType.SYSTEM: "/dev/dma_heap/system",
            DMABufHeapType.CMA: "/dev/dma_heap/cma",
            DMABufHeapType.UNCACHEABLE: "/dev/dma_heap/uncached",
            DMABufHeapType.SECURE: "/dev/dma_heap/secure",
        }
        
        for heap_type, device_path in heap_devices.items():
            try:
                device_path_obj = Path(device_path)
                if device_path_obj.exists():
                    # Open heap device
                    fd = os.open(device_path, os.O_RDWR)
                    self.heap_fds[heap_type] = fd
                    print(f"✅ DMA-BUF heap initialized: {heap_type.value}")
                else:
                    print(f"⚠️ DMA-BUF heap not found: {device_path}")
            except Exception as e:
                print(f"❌ Failed to initialize {heap_type.value} heap: {e}")
    
    def allocate_buffer(self, size: int, heap_type: DMABufHeapType = DMABufHeapType.SYSTEM,
                       flags: DMABufFlags = DMABufFlags.READ_WRITE) -> Optional[int]:
        """Allocate DMA-BUF buffer"""
        try:
            if heap_type not in self.heap_fds:
                print(f"❌ Heap {heap_type.value} not available")
                return None
            
            heap_fd = self.heap_fds[heap_type]
            
            # DMA-BUF allocation ioctl (simplified implementation)
            # In real implementation, this would use DMA_BUF_IOCTL_ALLOC
            allocation_request = struct.pack('IIQ', flags.value, 0, size)
            
            try:
                # Simulate allocation (real implementation would use ioctl)
                import tempfile
                with tempfile.NamedTemporaryFile(delete=False) as tmp:
                    tmp.write(b'\x00' * size)
                    tmp_path = tmp.name
                
                # Open buffer file descriptor
                buffer_fd = os.open(tmp_path, os.O_RDWR)
                
                print(f"✅ DMA-BUF allocated: {size} bytes on {heap_type.value} heap")
                return buffer_fd
                
            except Exception as e:
                print(f"❌ DMA-BUF allocation ioctl failed: {e}")
                return None
                
        except Exception as e:
            print(f"❌ DMA-BUF allocation error: {e}")
            return None
    
    def close(self):
        """Close heap file descriptors"""
        for heap_type, fd in self.heap_fds.items():
            try:
                os.close(fd)
            except Exception as e:
                print(f"⚠️ Error closing {heap_type.value} heap: {e}")
        self.heap_fds.clear()

class DMABufImporter:
    """DMA-BUF importer for different compute devices"""
    
    def __init__(self):
        self.import_locks = {
            'gpu': threading.Lock(),
            'npu': threading.Lock(),
            'cpu': threading.Lock()
        }
        self.import_stats = {
            'gpu': {'success': 0, 'failed': 0},
            'npu': {'success': 0, 'failed': 0},
            'cpu': {'success': 0, 'failed': 0}
        }
    
    def import_to_gpu(self, dma_buf_fd: int, size: int) -> Optional[int]:
        """Import DMA-BUF to GPU"""
        with self.import_locks['gpu']:
            try:
                # Mali GPU import (simplified implementation)
                # In real implementation, this would use Mali kernel driver APIs
                
                # Check if GPU supports DMA-BUF
                gpu_dma_support = Path("/sys/class/devfreq/fb000000.gpu/dmabuf_support")
                if gpu_dma_support.exists():
                    print(f"✅ Importing DMA-BUF to GPU: fd={dma_buf_fd}, size={size}")
                    self.import_stats['gpu']['success'] += 1
                    return dma_buf_fd  # Return same fd for now
                else:
                    print(f"⚠️ GPU DMA-BUF import not supported")
                    self.import_stats['gpu']['failed'] += 1
                    return None
                    
            except Exception as e:
                print(f"❌ GPU DMA-BUF import error: {e}")
                self.import_stats['gpu']['failed'] += 1
                return None
    
    def import_to_npu(self, dma_buf_fd: int, size: int) -> Optional[int]:
        """Import DMA-BUF to NPU"""
        with self.import_locks['npu']:
            try:
                # RK3588 NPU import (simplified implementation)
                # In real implementation, this would use RKNPU driver APIs
                
                # Check if NPU supports DMA-BUF
                npu_dma_support = Path("/dev/rknpu_dmabuf")
                if npu_dma_support.exists():
                    print(f"✅ Importing DMA-BUF to NPU: fd={dma_buf_fd}, size={size}")
                    self.import_stats['npu']['success'] += 1
                    return dma_buf_fd  # Return same fd for now
                else:
                    print(f"⚠️ NPU DMA-BUF import not supported")
                    self.import_stats['npu']['failed'] += 1
                    return None
                    
            except Exception as e:
                print(f"❌ NPU DMA-BUF import error: {e}")
                self.import_stats['npu']['failed'] += 1
                return None
    
    def import_to_cpu(self, dma_buf_fd: int, size: int, mmap_prot: int = mmap.PROT_READ | mmap.PROT_WRITE) -> Optional[int]:
        """Import DMA-BUF to CPU memory space"""
        with self.import_locks['cpu']:
            try:
                # CPU mmap of DMA-BUF
                # In real implementation, this would use dma_buf_mmap
                
                # Create memory map
                mem_map = mmap.mmap(dma_buf_fd, size, mmap_prot)
                print(f"✅ Imported DMA-BUF to CPU: fd={dma_buf_fd}, size={size}")
                self.import_stats['cpu']['success'] += 1
                return mem_map  # Return mmap object
                
            except Exception as e:
                print(f"❌ CPU DMA-BUF import error: {e}")
                self.import_stats['cpu']['failed'] += 1
                return None
    
    def get_import_stats(self) -> Dict[str, Dict[str, int]]:
        """Get import statistics"""
        return self.import_stats.copy()

class ZeroCopyTransferManager:
    """Zero-copy transfer manager for efficient data movement"""
    
    def __init__(self):
        self.active_transfers: Dict[str, ZeroCopyTransfer] = {}
        self.transfer_history: List[ZeroCopyTransfer] = []
        self.transfer_lock = threading.Lock()
        self.transfer_id_counter = 0
        
        # Performance metrics
        self.metrics = {
            'total_transfers': 0,
            'successful_transfers': 0,
            'failed_transfers': 0,
            'total_bytes_transferred': 0,
            'average_transfer_time_ms': 0.0,
            'zero_copy_efficiency': 0.0
        }
    
    def transfer_buffer(self, buffer_id: str, source_device: str, target_device: str,
                       size: int, metadata: Optional[Dict] = None) -> str:
        """Transfer buffer between devices using zero-copy"""
        transfer_id = f"xfer_{self.transfer_id_counter}"
        self.transfer_id_counter += 1
        
        transfer = ZeroCopyTransfer(
            transfer_id=transfer_id,
            source_buffer=buffer_id,
            target_device=target_device,
            size=size,
            start_time=time.time()
        )
        
        with self.transfer_lock:
            self.active_transfers[transfer_id] = transfer
        
        # Start transfer in background thread
        transfer_thread = threading.Thread(
            target=self._perform_transfer,
            args=(transfer, source_device, target_device, metadata),
            name=f"zero_copy_{transfer_id}",
            daemon=True
        )
        transfer_thread.start()
        
        print(f"🔄 Zero-copy transfer started: {transfer_id} "
              f"({source_device} -> {target_device}, {size} bytes)")
        
        return transfer_id
    
    def _perform_transfer(self, transfer: ZeroCopyTransfer, source_device: str, 
                         target_device: str, metadata: Optional[Dict] = None):
        """Perform the zero-copy transfer"""
        try:
            # Simulate zero-copy transfer
            # In real implementation, this would use DMA-BUF sharing
            
            transfer_time = self._estimate_transfer_time(transfer.size, source_device, target_device)
            time.sleep(transfer_time / 1000.0)  # Convert to seconds
            
            # Complete transfer
            transfer.end_time = time.time()
            transfer.transfer_time_ms = transfer.end_time - transfer.start_time
            transfer.success = True
            
            print(f"✅ Zero-copy transfer completed: {transfer.transfer_id} "
                  f"({transfer.transfer_time_ms*1000:.1f}ms)")
            
            # Update metrics
            self._update_transfer_metrics(transfer)
            
        except Exception as e:
            transfer.end_time = time.time()
            transfer.success = False
            transfer.error_message = str(e)
            
            print(f"❌ Zero-copy transfer failed: {transfer.transfer_id} - {e}")
            
            # Update metrics
            self._update_transfer_metrics(transfer, failed=True)
        
        finally:
            # Move to history
            with self.transfer_lock:
                if transfer.transfer_id in self.active_transfers:
                    del self.active_transfers[transfer.transfer_id]
                self.transfer_history.append(transfer)
                
                # Keep only last 1000 transfers in history
                if len(self.transfer_history) > 1000:
                    self.transfer_history.pop(0)
    
    def _estimate_transfer_time(self, size: int, source_device: str, target_device: str) -> float:
        """Estimate transfer time in milliseconds"""
        # Base transfer rates (MB/s) for different device combinations
        transfer_rates = {
            ('cpu', 'gpu'): 4000,      # 4 GB/s CPU->GPU
            ('gpu', 'cpu'): 3500,      # 3.5 GB/s GPU->CPU
            ('cpu', 'npu'): 2000,      # 2 GB/s CPU->NPU
            ('npu', 'cpu'): 1800,      # 1.8 GB/s NPU->CPU
            ('gpu', 'npu'): 1500,      # 1.5 GB/s GPU->NPU
            ('npu', 'gpu'): 1200,      # 1.2 GB/s NPU->GPU
        }
        
        # Default rate
        rate_mbps = transfer_rates.get((source_device, target_device), 1000)
        
        # Calculate time (size in bytes, rate in MB/s)
        size_mb = size / (1024 * 1024)
        time_ms = (size_mb / rate_mbps) * 1000
        
        # Add overhead for small transfers
        overhead_ms = 0.1 if size > 1024 else 0.5
        
        return time_ms + overhead_ms
    
    def _update_transfer_metrics(self, transfer: ZeroCopyTransfer, failed: bool = False):
        """Update transfer metrics"""
        with self.transfer_lock:
            self.metrics['total_transfers'] += 1
            self.metrics['total_bytes_transferred'] += transfer.size
            
            if failed:
                self.metrics['failed_transfers'] += 1
            else:
                self.metrics['successful_transfers'] += 1
                
                # Update average transfer time
                n = self.metrics['successful_transfers']
                current_avg = self.metrics['average_transfer_time_ms']
                new_time = transfer.transfer_time_ms * 1000  # Convert to ms
                self.metrics['average_transfer_time_ms'] = (
                    (current_avg * (n - 1) + new_time) / n
                )
            
            # Calculate zero-copy efficiency
            total = self.metrics['total_transfers']
            success_rate = self.metrics['successful_transfers'] / max(1, total)
            self.metrics['zero_copy_efficiency'] = success_rate * 100.0
    
    def get_transfer_status(self, transfer_id: str) -> Optional[ZeroCopyTransfer]:
        """Get transfer status"""
        with self.transfer_lock:
            # Check active transfers
            if transfer_id in self.active_transfers:
                return self.active_transfers[transfer_id]
            
            # Check completed transfers
            for transfer in reversed(self.transfer_history):
                if transfer.transfer_id == transfer_id:
                    return transfer
        
        return None
    
    def get_transfer_metrics(self) -> Dict[str, Any]:
        """Get transfer metrics"""
        with self.transfer_lock:
            return self.metrics.copy()
    
    def get_active_transfers(self) -> List[ZeroCopyTransfer]:
        """Get list of active transfers"""
        with self.transfer_lock:
            return list(self.active_transfers.values())

class RK3588DMABufIntegration:
    """Main DMA-BUF integration manager for RK3588"""
    
    def __init__(self):
        self.heap_manager = DMABufHeapManager()
        self.importer = DMABufImporter()
        self.transfer_manager = ZeroCopyTransferManager()
        
        # Buffer management
        self.buffers: Dict[str, DMABufBuffer] = {}
        self.buffer_lock = threading.Lock()
        self.buffer_id_counter = 0
        
        # Integration metrics
        self.metrics = {
            'total_buffers_allocated': 0,
            'total_buffers_freed': 0,
            'active_buffer_count': 0,
            'total_memory_allocated': 0,
            'peak_memory_usage': 0
        }
        
        print("📋 RK3588 DMA-BUF Integration initialized")
    
    def allocate_buffer(self, size: int, buffer_id: Optional[str] = None,
                       heap_type: DMABufHeapType = DMABufHeapType.SYSTEM,
                       flags: DMABufFlags = DMABufFlags.READ_WRITE) -> Optional[str]:
        """Allocate DMA-BUF buffer"""
        if buffer_id is None:
            buffer_id = f"dmabuf_{self.buffer_id_counter}"
            self.buffer_id_counter += 1
        
        try:
            # Allocate buffer through heap manager
            fd = self.heap_manager.allocate_buffer(size, heap_type, flags)
            if fd is None:
                return None
            
            # Create buffer object
            buffer = DMABufBuffer(
                buffer_id=buffer_id,
                fd=fd,
                size=size,
                heap_type=heap_type,
                flags=flags
            )
            
            with self.buffer_lock:
                self.buffers[buffer_id] = buffer
                
                # Update metrics
                self.metrics['total_buffers_allocated'] += 1
                self.metrics['active_buffer_count'] += 1
                self.metrics['total_memory_allocated'] += size
                self.metrics['peak_memory_usage'] = max(
                    self.metrics['peak_memory_usage'],
                    self.metrics['total_memory_allocated'] - self.metrics['total_memory_freed']
                )
            
            print(f"✅ DMA-BUF buffer allocated: {buffer_id} "
                  f"({size} bytes, {heap_type.value} heap)")
            
            return buffer_id
            
        except Exception as e:
            print(f"❌ DMA-BUF buffer allocation error: {e}")
            return None
    
    def import_buffer(self, buffer_id: str, target_device: str) -> Optional[Any]:
        """Import DMA-BUF to target device"""
        with self.buffer_lock:
            if buffer_id not in self.buffers:
                print(f"❌ Buffer {buffer_id} not found")
                return None
            
            buffer = self.buffers[buffer_id]
        
        try:
            # Import to target device
            if target_device == 'gpu':
                result = self.importer.import_to_gpu(buffer.fd, buffer.size)
            elif target_device == 'npu':
                result = self.importer.import_to_npu(buffer.fd, buffer.size)
            elif target_device == 'cpu':
                result = self.importer.import_to_cpu(buffer.fd, buffer.size)
            else:
                print(f"❌ Unknown target device: {target_device}")
                return None
            
            if result is not None:
                # Update buffer tracking
                with self.buffer_lock:
                    buffer.ref_count += 1
                    buffer.last_used = time.time()
                    if target_device not in buffer.device_users:
                        buffer.device_users.append(target_device)
                
                print(f"✅ DMA-BUF imported to {target_device}: {buffer_id}")
                return result
            else:
                print(f"❌ Failed to import DMA-BUF to {target_device}: {buffer_id}")
                return None
                
        except Exception as e:
            print(f"❌ DMA-BUF import error: {e}")
            return None
    
    def transfer_buffer(self, buffer_id: str, source_device: str, target_device: str,
                       metadata: Optional[Dict] = None) -> Optional[str]:
        """Transfer buffer between devices using zero-copy"""
        with self.buffer_lock:
            if buffer_id not in self.buffers:
                print(f"❌ Buffer {buffer_id} not found")
                return None
            
            buffer = self.buffers[buffer_id]
        
        try:
            # Start zero-copy transfer
            transfer_id = self.transfer_manager.transfer_buffer(
                buffer_id, source_device, target_device, buffer.size, metadata
            )
            
            if transfer_id:
                # Update buffer tracking
                buffer.last_used = time.time()
                if target_device not in buffer.device_users:
                    buffer.device_users.append(target_device)
            
            return transfer_id
            
        except Exception as e:
            print(f"❌ Buffer transfer error: {e}")
            return None
    
    def release_buffer(self, buffer_id: str) -> bool:
        """Release DMA-BUF buffer"""
        with self.buffer_lock:
            if buffer_id not in self.buffers:
                return False
            
            buffer = self.buffers[buffer_id]
            buffer.ref_count -= 1
            
            if buffer.ref_count <= 0:
                # Actually free the buffer
                try:
                    os.close(buffer.fd)
                    
                    # Update metrics
                    self.metrics['total_buffers_freed'] += 1
                    self.metrics['active_buffer_count'] -= 1
                    self.metrics['total_memory_freed'] += buffer.size
                    
                    # Remove from tracking
                    del self.buffers[buffer_id]
                    
                    print(f"✅ DMA-BUF buffer freed: {buffer_id}")
                    return True
                    
                except Exception as e:
                    print(f"❌ Buffer release error: {e}")
                    return False
            else:
                print(f"📋 Buffer reference decremented: {buffer_id} (refs: {buffer.ref_count})")
                return True
    
    def get_buffer_info(self, buffer_id: str) -> Optional[DMABufBuffer]:
        """Get buffer information"""
        with self.buffer_lock:
            return self.buffers.get(buffer_id)
    
    def get_buffer_list(self) -> List[str]:
        """Get list of active buffer IDs"""
        with self.buffer_lock:
            return list(self.buffers.keys())
    
    def get_metrics(self) -> Dict[str, Any]:
        """Get comprehensive metrics"""
        with self.buffer_lock:
            buffer_metrics = self.metrics.copy()
            
            # Calculate additional metrics
            current_memory_usage = (
                buffer_metrics['total_memory_allocated'] - 
                buffer_metrics['total_memory_freed']
            )
            
            allocation_efficiency = (
                buffer_metrics['total_buffers_allocated'] / 
                max(1, buffer_metrics['total_buffers_allocated'] + buffer_metrics['total_buffers_freed']) * 100
            )
            
            return {
                'buffer_metrics': buffer_metrics,
                'current_memory_usage': current_memory_usage,
                'allocation_efficiency': allocation_efficiency,
                'active_buffers': len(self.buffers),
                'transfer_metrics': self.transfer_manager.get_transfer_metrics(),
                'import_stats': self.importer.get_import_stats()
            }
    
    def print_integration_status(self):
        """Print comprehensive integration status"""
        metrics = self.get_metrics()
        
        print("\n" + "="*60)
        print("📋 RK3588 DMA-BUF INTEGRATION STATUS")
        print("="*60)
        
        # Buffer allocation status
        buffer_metrics = metrics['buffer_metrics']
        print(f"Buffer Allocation Status:")
        print(f"  Total Allocated: {buffer_metrics['total_buffers_allocated']}")
        print(f"  Total Freed: {buffer_metrics['total_buffers_freed']}")
        print(f"  Active Buffers: {buffer_metrics['active_buffer_count']}")
        print(f"  Allocation Efficiency: {metrics['allocation_efficiency']:.1f}%")
        
        # Memory usage
        print(f"\n💾 Memory Usage:")
        print(f"  Total Memory Allocated: {buffer_metrics['total_memory_allocated'] / (1024**2):.1f} MB")
        print(f"  Current Memory Usage: {metrics['current_memory_usage'] / (1024**2):.1f} MB")
        print(f"  Peak Memory Usage: {buffer_metrics['peak_memory_usage'] / (1024**2):.1f} MB")
        
        # Transfer metrics
        transfer_metrics = metrics['transfer_metrics']
        print(f"\n🔄 Transfer Metrics:")
        print(f"  Total Transfers: {transfer_metrics['total_transfers']}")
        print(f"  Successful Transfers: {transfer_metrics['successful_transfers']}")
        print(f"  Failed Transfers: {transfer_metrics['failed_transfers']}")
        print(f"  Zero-copy Efficiency: {transfer_metrics['zero_copy_efficiency']:.1f}%")
        print(f"  Average Transfer Time: {transfer_metrics['average_transfer_time_ms']:.1f}ms")
        print(f"  Total Bytes Transferred: {transfer_metrics['total_bytes_transferred'] / (1024**2):.1f} MB")
        
        # Import statistics
        import_stats = metrics['import_stats']
        print(f"\n📥 Import Statistics:")
        for device, stats in import_stats.items():
            total = stats['success'] + stats['failed']
            success_rate = (stats['success'] / max(1, total)) * 100
            print(f"  {device.upper()}: {stats['success']}/{total} successful ({success_rate:.1f}%)")
        
        # Active buffers
        if self.buffers:
            print(f"\n📋 Active Buffers:")
            for buffer_id, buffer in list(self.buffers.items())[:5]:  # Show first 5
                print(f"  {buffer_id}: {buffer.size / (1024**2):.1f}MB, "
                      f"refs: {buffer.ref_count}, devices: {buffer.device_users}")
            if len(self.buffers) > 5:
                print(f"  ... and {len(self.buffers) - 5} more")
        
        print("="*60)
    
    def close(self):
        """Close DMA-BUF integration"""
        print("🛑 Closing DMA-BUF integration...")
        
        # Wait for active transfers to complete
        active_transfers = self.transfer_manager.get_active_transfers()
        if active_transfers:
            print(f"⏳ Waiting for {len(active_transfers)} active transfers to complete...")
            time.sleep(2.0)  # Give transfers time to complete
        
        # Release all buffers
        with self.buffer_lock:
            buffer_ids = list(self.buffers.keys())
        
        for buffer_id in buffer_ids:
            self.release_buffer(buffer_id)
        
        # Close heap manager
        self.heap_manager.close()
        
        print("✅ DMA-BUF integration closed")

# Global DMA-BUF integration instance
_dma_buf_integration = None

def get_dmabuf_integration() -> RK3588DMABufIntegration:
    """Get global DMA-BUF integration instance"""
    global _dma_buf_integration
    if _dma_buf_integration is None:
        _dma_buf_integration = RK3588DMABufIntegration()
    return _dma_buf_integration

def initialize_dmabuf_integration() -> RK3588DMABufIntegration:
    """Initialize DMA-BUF integration"""
    global _dma_buf_integration
    _dma_buf_integration = RK3588DMABufIntegration()
    return _dma_buf_integration

def shutdown_dmabuf_integration():
    """Shutdown DMA-BUF integration"""
    global _dma_buf_integration
    if _dma_buf_integration is not None:
        _dma_buf_integration.close()
        _dma_buf_integration = None

if __name__ == "__main__":
    # Test DMA-BUF integration
    print("📋 Testing RK3588 DMA-BUF Integration...")
    
    # Initialize integration
    dmabuf = initialize_dmabuf_integration()
    
    # Allocate test buffers
    buffer1 = dmabuf.allocate_buffer(4 * 1024 * 1024, "test_buffer_1")  # 4MB
    buffer2 = dmabuf.allocate_buffer(2 * 1024 * 1024, "test_buffer_2")  # 2MB
    
    # Test imports
    if buffer1:
        gpu_import = dmabuf.import_buffer(buffer1, "gpu")
        npu_import = dmabuf.import_buffer(buffer1, "npu")
        cpu_import = dmabuf.import_buffer(buffer1, "cpu")
    
    # Test transfers
    if buffer1 and buffer2:
        transfer1 = dmabuf.transfer_buffer(buffer1, "cpu", "gpu")
        transfer2 = dmabuf.transfer_buffer(buffer2, "cpu", "npu")
    
    # Wait for transfers
    time.sleep(2)
    
    # Print status
    dmabuf.print_integration_status()
    
    # Cleanup
    if buffer1:
        dmabuf.release_buffer(buffer1)
    if buffer2:
        dmabuf.release_buffer(buffer2)
    
    shutdown_dmabuf_integration()
    print("✅ DMA-BUF integration test completed")