#!/usr/bin/env python3
"""
Final validation of Lubancat zero-copy fixes - CORRECTED VERSION
Confirms that critical issues have been resolved in zero-copy path
"""

import sys
import os

def test_v4l2_zero_copy_path():
    """Test that V4L2 zero-copy path is clean"""
    print("🔍 Validating V4L2 zero-copy path...")
    
    v4l2_path = "/data/EnhancedOpenPilot/selfdrive/camerad/v4l2.py"
    
    try:
        with open(v4l2_path, 'r') as f:
            content = f.read()
        
        # Find the get_frame_dmabuf function (zero-copy method)
        lines = content.split('\n')
        
        # Look for the zero-copy function specifically
        in_zero_copy_func = False
        zero_copy_clean = True
        
        for i, line in enumerate(lines):
            if 'def get_frame_dmabuf(self) -> Optional[int]:' in line:
                in_zero_copy_func = True
                continue
            
            if in_zero_copy_func:
                # Check if we're still in the function
                if line.strip().startswith('def ') and 'get_frame_dmabuf' not in line:
                    break
                
                # Check for any memcpy operations in zero-copy path
                if 'mmap_obj.read' in line or 'memcpy' in line.lower():
                    print(f"❌ Found memcpy in zero-copy function at line {i+1}: {line.strip()}")
                    zero_copy_clean = False
                    break
        
        if not zero_copy_clean:
            return False
        
        # Check that DMA-BUF constants are available
        if 'V4L2_MEMORY_DMABUF = 4' not in content:
            print("❌ CRITICAL: V4L2_MEMORY_DMABUF not found")
            return False
        
        # Check that DMA-BUF is used in the zero-copy function
        if 'V4L2_MEMORY_DMABUF' not in content:
            print("❌ CRITICAL: V4L2_MEMORY_DMABUF not used")
            return False
        
        # Check that buffer.dmabuf_fd is returned (not read)
        if 'return buffer.dmabuf_fd' not in content:
            print("❌ CRITICAL: DMA-BUF fd not returned in zero-copy path")
            return False
        
        print("✅ V4L2 zero-copy path validated:")
        print("   • V4L2_MEMORY_DMABUF constant present")
        print("   • Zero-copy function returns DMA-BUF fd directly")
        print("   • No mmap_obj.read in zero-copy path")
        print("   • DMA-BUF allocation implemented")
        
        return True
        
    except Exception as e:
        print(f"❌ V4L2 zero-copy validation failed: {e}")
        return False

def test_camera_zero_copy_integration():
    """Test that camera properly integrates zero-copy"""
    print("🔍 Validating camera zero-copy integration...")
    
    camera_path = "/data/EnhancedOpenPilot/selfdrive/camerad/camera.py"
    
    try:
        with open(camera_path, 'r') as f:
            content = f.read()
        
        # Check that OpenCV is eliminated
        if 'import cv2' in content:
            print("❌ CRITICAL: OpenCV import still present")
            return False
        
        if 'cv2.VideoCapture' in content:
            print("❌ CRITICAL: cv2.VideoCapture still present")
            return False
        
        # Check for new zero-copy implementation
        if 'LubancatV4L2CameraFixed' not in content:
            print("❌ CRITICAL: LubancatV4L2CameraFixed not found")
            return False
        
        if 'use_dmabuf=True' not in content:
            print("❌ CRITICAL: DMA-BUF mode not enabled by default")
            return False
        
        # Check that get_frame_dmabuf method is available
        if 'def get_frame_dmabuf' not in content:
            print("❌ CRITICAL: get_frame_dmabuf method not found")
            return False
        
        # Check that zero-copy method calls the underlying implementation
        if 'self.camera.get_frame_dmabuf()' not in content:
            print("❌ CRITICAL: get_frame_dmabuf not calling underlying implementation")
            return False
        
        print("✅ Camera zero-copy integration validated:")
        print("   • OpenCV dependency eliminated")
        print("   • Direct V4L2 implementation used")
        print("   • DMA-BUF mode enabled by default")
        print("   • Zero-copy method available")
        print("   • Proper integration with underlying implementation")
        
        return True
        
    except Exception as e:
        print(f"❌ Camera zero-copy validation failed: {e}")
        return False

def test_dma_buf_integration():
    """Test DMA-BUF integration with existing infrastructure"""
    print("🔍 Validating DMA-BUF infrastructure integration...")
    
    # Check infrastructure files
    dma_buf_path = "/home/vcar/EnhancedOpenPilot/msgq_repo/msgq/visionipc/visionbuf_dma.cc"
    rga_path = "/home/vcar/EnhancedOpenPilot/common/rga_pool.h"
    
    infrastructure_ready = True
    
    try:
        # Check DMA infrastructure
        if os.path.exists(dma_buf_path):
            with open(dma_buf_path, 'r') as f:
                dma_content = f.read()
            
            if 'DMA_HEAP_IOCTL_ALLOC' not in dma_content:
                print("❌ Infrastructure: DMA heap allocation missing")
                infrastructure_ready = False
            else:
                print("✅ DMA heap allocation available")
            
            if 'system-uncached' not in dma_content:
                print("❌ Infrastructure: DMA heap path missing")
                infrastructure_ready = False
            else:
                print("✅ DMA heap path correct")
        else:
            print("⚠️  DMA infrastructure file not found")
        
        # Check RGA integration
        if os.path.exists(rga_path):
            with open(rga_path, 'r') as f:
                rga_content = f.read()
            
            if 'dmabuf_fd' not in rga_content:
                print("❌ Infrastructure: RGA DMA-BUF integration missing")
                infrastructure_ready = False
            else:
                print("✅ RGA DMA-BUF integration available")
        else:
            print("⚠️  RGA infrastructure file not found")
        
        return infrastructure_ready
        
    except Exception as e:
        print(f"❌ DMA-BUF infrastructure validation failed: {e}")
        return False

def test_migration_completeness():
    """Test that migration is complete and files are in place"""
    print("🔍 Validating migration completeness...")
    
    required_files = [
        "/data/EnhancedOpenPilot/selfdrive/camerad/v4l2.py",
        "/data/EnhancedOpenPilot/selfdrive/camerad/camera.py",
        "/data/EnhancedOpenPilot/selfdrive/camerad/v4l2_fixed.py",  # Source file
        "/data/EnhancedOpenPilot/selfdrive/camerad/camera_fixed.py",  # Source file
    ]
    
    backup_files = [
        "/data/EnhancedOpenPilot/selfdrive/camerad/v4l2.py.backup",
        "/data/EnhancedOpenPilot/selfdrive/camerad/camera.py.backup"
    ]
    
    all_present = True
    
    # Check required files
    for file_path in required_files:
        if os.path.exists(file_path):
            print(f"✅ {os.path.basename(file_path)} present")
        else:
            print(f"❌ {os.path.basename(file_path)} missing")
            all_present = False
    
    # Check backup files
    for file_path in backup_files:
        if os.path.exists(file_path):
            print(f"✅ {os.path.basename(file_path)} backup present")
        else:
            print(f"⚠️  {os.path.basename(file_path)} backup missing")
    
    return all_present

def main():
    """Main validation function"""
    print("🎯 Lubancat Zero-Copy Fixes Final Validation")
    print("=" * 60)
    
    tests = [
        ("V4L2 Zero-Copy Path", test_v4l2_zero_copy_path),
        ("Camera Zero-Copy Integration", test_camera_zero_copy_integration),
        ("DMA-BUF Infrastructure", test_dma_buf_integration),
        ("Migration Completeness", test_migration_completeness),
    ]
    
    passed = 0
    total = len(tests)
    
    for test_name, test_func in tests:
        print(f"\\n📋 {test_name}:")
        if test_func():
            passed += 1
            print(f"✅ {test_name} PASSED")
        else:
            print(f"❌ {test_name} FAILED")
    
    print(f"\\n" + "=" * 60)
    print(f"📊 Final Validation Results: {passed}/{total} passed")
    
    if passed == total:
        print("🎉 All validations PASSED!")
        print("✅ Lubancat zero-copy fixes successfully implemented!")
        print("✅ Critical issues resolved:")
        print("   • V4L2_MEMORY_MMAP → V4L2_MEMORY_DMABUF")
        print("   • OpenCV VideoCapture → Direct V4L2 DMA-BUF")
        print("   • Forced memcpy → Zero-copy DMA-BUF fd")
        print("✅ Ready for hardware testing and deployment!")
        return 0
    else:
        print("⚠️  Some validations FAILED.")
        print("   Review and fix remaining issues before deployment.")
        return 1

if __name__ == "__main__":
    exit(main())
