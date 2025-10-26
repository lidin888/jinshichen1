#!/usr/bin/env python3
"""
RK3588 Camera Daemon - Dual OX03C10 CSI Camera Implementation
Optimized for RK3588 hardware with dual MIPI CSI cameras
"""

import os
import threading
import time
from collections import namedtuple

from msgq.visionipc import VisionIpcServer, VisionStreamType
from cereal import messaging
from common.realtime import Ratekeeper
from selfdrive.camerad.camera import RK3588Camera
from openpilot.system.hardware import HARDWARE

# RK3588 dual OX03C10 camera configuration
CameraType = namedtuple("CameraType", ["msg_name", "stream_type", "device_path", "cam_id"])

STREAM_MAP = {
    "road": VisionStreamType.VISION_STREAM_ROAD,
    "wide_road": VisionStreamType.VISION_STREAM_WIDE_ROAD,
}


def _default_csi_configs() -> list[CameraType]:
    road_device = os.getenv("CSI_LANE01_DEVICE", "/dev/video0")
    wide_device = os.getenv("CSI_LANE23_DEVICE", "/dev/video1")
    return [
        CameraType("roadCameraState", VisionStreamType.VISION_STREAM_ROAD, road_device, "road_camera"),
        CameraType("wideRoadCameraState", VisionStreamType.VISION_STREAM_WIDE_ROAD, wide_device, "wide_camera"),
    ]


def load_camera_configs() -> list[CameraType]:
    configs: list[CameraType] = []
    for cam in HARDWARE.get_camera_configs():
        stream_name = cam.get("stream", "road").lower()
        if stream_name not in STREAM_MAP:
            continue
        stream = STREAM_MAP[stream_name]
        configs.append(CameraType(
            msg_name=cam.get("msg", "roadCameraState"),
            stream_type=stream,
            device_path=cam.get("device", "/dev/video0"),
            cam_id=cam.get("id", "road_camera"),
        ))

    if not configs:
        configs = _default_csi_configs()
    elif len(configs) == 1:
        # Ensure we have both cameras by filling in the missing role with defaults
        defaults = _default_csi_configs()
        existing_streams = {c.stream_type for c in configs}
        for default in defaults:
            if default.stream_type not in existing_streams:
                configs.append(default)

    return configs


RK3588_CAMERAS = load_camera_configs()

class RK3588Camerad:
    """
    RK3588 Camera Daemon - manages dual OX03C10 CSI cameras
    Integrates with openpilot vision pipeline via VisionIPC
    """

    def __init__(self):
        print("🚀 RK3588 Camera Daemon - Dual OX03C10 CSI Implementation")
        print("📋 Hardware: RK3588 SoC with dual MIPI CSI cameras")
        print("🎥 Sensors: 2x OX03C10 (1928x1208 @ 20fps)")

        # Initialize messaging and vision IPC
        self.pm = messaging.PubMaster([c.msg_name for c in RK3588_CAMERAS])
        self.vipc_server = VisionIpcServer("camerad")

        # Initialize cameras
        self.cameras = []
        self._init_cameras()

        if not self.cameras:
            raise RuntimeError("❌ No RK3588 cameras could be initialized!")

        self.vipc_server.start_listener()
        print(f"✅ RK3588 Camera Daemon ready with {len(self.cameras)} cameras")

    def _init_cameras(self):
        """Initialize RK3588 CSI cameras"""
        for config in RK3588_CAMERAS:
            try:
                print(f"🔧 Initializing {config.msg_name} at {config.device_path}")

                # Check if device exists
                if not os.path.exists(config.device_path):
                    print(f"⚠️ Device {config.device_path} not found, skipping {config.cam_id}")
                    continue

                # Create RK3588-specific camera instance
                camera = RK3588Camera(
                    cam_type_state=config.msg_name,
                    stream_type=config.stream_type,
                    device_path=config.device_path,
                    cam_id=config.cam_id
                )

                # Create VisionIPC buffers for this camera
                buffer_count = 20  # Sufficient for 20fps with some headroom
                self.vipc_server.create_buffers(
                    config.stream_type,
                    buffer_count,
                    camera.W,
                    camera.H
                )

                self.cameras.append(camera)
                print(f"✅ {config.msg_name}: VisionIPC buffers created ({camera.W}x{camera.H})")

            except Exception as e:
                print(f"❌ Failed to initialize {config.msg_name}: {e}")
                print(f"   Device: {config.device_path}")
                print(f"   This camera will be skipped")
                continue

    def _send_frame(self, nv12_data: bytes, frame_id: int, msg_name: str, stream_type: VisionStreamType):
        """Send frame via VisionIPC and publish camera state message"""
        # Calculate timestamps
        timestamp_ns = int(time.time() * 1e9)

        # Send frame data via VisionIPC
        try:
            self.vipc_server.send(stream_type, nv12_data, frame_id, timestamp_ns, timestamp_ns)
        except Exception as e:
            print(f"❌ VisionIPC send error for {msg_name}: {e}")
            return

        # Publish camera state message
        try:
            dat = messaging.new_message(msg_name, valid=True)
            msg = {
                "frameId": frame_id,
                "timestampSof": timestamp_ns,
                "timestampEof": timestamp_ns,
                "transform": [1.0, 0.0, 0.0,    # Identity transform matrix
                             0.0, 1.0, 0.0,    # (will be calibrated later)
                             0.0, 0.0, 1.0]
            }
            setattr(dat, msg_name, msg)
            self.pm.send(msg_name, dat)
        except Exception as e:
            print(f"❌ Messaging error for {msg_name}: {e}")

    def camera_runner(self, camera: RK3588Camera):
        """Thread function for individual camera capture"""
        camera_config = None
        for config in RK3588_CAMERAS:
            if config.cam_id == camera.cam_id:
                camera_config = config
                break

        if not camera_config:
            print(f"❌ {camera.cam_id}: Configuration not found")
            return

        print(f"🎬 Starting capture thread for {camera.cam_id}")

        # Rate keeper for frame timing
        rk = Ratekeeper(camera.sensor_specs['fps'], None)

        frame_count = 0
        error_count = 0
        max_consecutive_errors = 50

        try:
            for nv12_data in camera.read_frames():
                try:
                    # Send frame through openpilot pipeline
                    self._send_frame(
                        nv12_data,
                        camera.cur_frame_id,
                        camera_config.msg_name,
                        camera_config.stream_type
                    )

                    camera.cur_frame_id += 1
                    frame_count += 1
                    error_count = 0  # Reset error count on success

                    # Maintain target framerate
                    rk.keep_time()

                    # Status update every 5 seconds (100 frames at 20fps)
                    if frame_count % 100 == 0:
                        print(f"📊 {camera.cam_id}: {frame_count} frames processed")

                except Exception as e:
                    error_count += 1
                    print(f"❌ {camera.cam_id} frame processing error: {e}")

                    if error_count > max_consecutive_errors:
                        print(f"❌ {camera.cam_id}: Too many consecutive errors, stopping")
                        break

        except Exception as e:
            print(f"❌ {camera.cam_id} capture thread error: {e}")
        finally:
            print(f"🔚 {camera.cam_id} capture thread stopped (processed {frame_count} frames)")

    def run(self):
        """Main execution loop - starts camera threads and monitors"""
        print("🎬 Starting RK3588 camera capture threads")

        # Start camera threads
        threads = []
        for camera in self.cameras:
            thread = threading.Thread(
                target=self.camera_runner,
                args=(camera,),
                daemon=True,
                name=f"cam_{camera.cam_id}"
            )
            thread.start()
            threads.append(thread)
            print(f"✅ Started capture thread for {camera.cam_id}")

        if not threads:
            print("❌ No camera threads started - exiting")
            return 1

        try:
            print("🔄 RK3588 Camera Daemon running...")
            print("   Press Ctrl+C to stop")

            # Monitor threads and keep main thread alive
            while True:
                time.sleep(5)  # Check every 5 seconds

                # Check if any threads died
                alive_threads = [t for t in threads if t.is_alive()]
                if len(alive_threads) != len(threads):
                    dead_cameras = len(threads) - len(alive_threads)
                    print(f"⚠️ {dead_cameras} camera thread(s) died")

                    # If all threads died, exit
                    if not alive_threads:
                        print("❌ All camera threads died - exiting")
                        break

        except KeyboardInterrupt:
            print("🛑 RK3588 Camera Daemon interrupted by user")
        except Exception as e:
            print(f"❌ RK3588 Camera Daemon error: {e}")
        finally:
            print("🔚 RK3588 Camera Daemon shutting down...")

            # Cleanup - join threads with timeout
            for thread in threads:
                thread.join(timeout=2.0)
                if thread.is_alive():
                    print(f"⚠️ Thread {thread.name} did not shut down gracefully")

            print("✅ RK3588 Camera Daemon stopped")
            return 0

def main():
    """Main entry point"""
    try:
        # Check if running on RK3588
        try:
            with open('/proc/device-tree/compatible', 'r') as f:
                if 'rk3588' not in f.read():
                    print("⚠️ Warning: Not running on RK3588 hardware")
                    print("   This daemon is optimized for RK3588 CSI cameras")
        except:
            print("⚠️ Could not verify RK3588 hardware")

        # Create and run camera daemon
        daemon = RK3588Camerad()
        return daemon.run()

    except Exception as e:
        print(f"❌ RK3588 Camera Daemon startup failed: {e}")
        return 1

if __name__ == "__main__":
    exit(main())
