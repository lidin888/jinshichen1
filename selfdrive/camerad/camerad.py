#!/usr/bin/env python3
"""
RK3588 Camera Daemon - Dual OX03C10 CSI Camera Implementation
Optimized for RK3588 hardware with dual MIPI CSI cameras
"""

import os
import threading
import time
from collections import namedtuple
from dataclasses import dataclass
from typing import Generator, Optional

from msgq.visionipc import VisionIpcServer, VisionStreamType
from cereal import messaging
from common.realtime import Ratekeeper
from selfdrive.camerad.camera import RK3588Camera
from openpilot.system.hardware import HARDWARE
from openpilot.common.params import Params

# RK3588 dual OX03C10 camera configuration
CameraType = namedtuple("CameraType", ["msg_name", "stream_type", "device_path", "cam_id"])

STREAM_MAP = {
    "road": VisionStreamType.VISION_STREAM_ROAD,
    "wide_road": VisionStreamType.VISION_STREAM_WIDE_ROAD,
}

CAMERA_RESTART_COOLDOWN_SEC = float(os.getenv("CSI_RESTART_COOLDOWN_SEC", "1.0"))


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


@dataclass
class CameraState:
    config: CameraType
    health_param: str
    camera: Optional[RK3588Camera] = None
    generator: Optional[Generator[bytes, None, None]] = None
    frame_id: int = 0
    buffers_created: bool = False
    restart_time: float = 0.0
    healthy: bool = False


class RK3588Camerad:
    """
    RK3588 Camera Daemon - manages dual OX03C10 CSI cameras
    Integrates with openpilot vision pipeline via VisionIPC
    """

    def __init__(self):
        print("🚀 RK3588 Camera Daemon - Dual OX03C10 CSI Implementation")
        print("📋 Hardware: RK3588 SoC with dual MIPI CSI cameras")
        print("🎥 Sensors: 2x OX03C10 (1928x1208 @ 20fps)")

        self.params = Params()
        self.pm = messaging.PubMaster([c.msg_name for c in RK3588_CAMERAS])
        self.vipc_server = VisionIpcServer("camerad")
        self._stop_event = threading.Event()

        self.camera_states: list[CameraState] = []
        for config in RK3588_CAMERAS:
            health_param = self._health_param_name(config.cam_id)
            state = CameraState(config=config, health_param=health_param)
            self.camera_states.append(state)
            self._ensure_camera(state, initial=True)

        if not any(state.camera for state in self.camera_states):
            raise RuntimeError("❌ No RK3588 cameras could be initialized!")

        self.vipc_server.start_listener()
        ready_cams = sum(1 for state in self.camera_states if state.camera is not None)
        print(f"✅ RK3588 Camera Daemon ready with {ready_cams} camera(s)")

    @staticmethod
    def _health_param_name(cam_id: str) -> str:
        parts = cam_id.replace('-', '_').split('_')
        return ''.join(p.capitalize() for p in parts if p) + "Ready"

    def _set_health(self, state: CameraState, healthy: bool) -> None:
        if state.healthy == healthy:
            return
        state.healthy = healthy
        try:
            self.params.put_bool(state.health_param, healthy)
        except Exception:
            pass

    def _release_camera(self, state: CameraState) -> None:
        if state.camera is not None and hasattr(state.camera, "cap"):
            try:
                if state.camera.cap is not None and state.camera.cap.isOpened():
                    state.camera.cap.release()
            except Exception:
                pass
        state.camera = None
        state.generator = None

    def _ensure_camera(self, state: CameraState, initial: bool = False) -> bool:
        if state.camera is not None and state.generator is not None:
            return True

        now = time.time()
        if not initial and now < state.restart_time:
            return False

        if not os.path.exists(state.config.device_path):
            if initial or state.healthy:
                print(f"⚠️ Device {state.config.device_path} not found for {state.config.cam_id}")
            self._set_health(state, False)
            state.restart_time = now + CAMERA_RESTART_COOLDOWN_SEC
            return False

        try:
            camera = RK3588Camera(
                cam_type_state=state.config.msg_name,
                stream_type=state.config.stream_type,
                device_path=state.config.device_path,
                cam_id=state.config.cam_id
            )

            if not state.buffers_created:
                buffer_count = 20
                self.vipc_server.create_buffers(
                    state.config.stream_type,
                    buffer_count,
                    camera.W,
                    camera.H
                )
                state.buffers_created = True

            state.camera = camera
            state.generator = camera.read_frames()
            state.restart_time = now
            self._set_health(state, True)
            return True
        except Exception as e:
            print(f"❌ Failed to initialize {state.config.msg_name}: {e}")
            self._set_health(state, False)
            state.restart_time = now + CAMERA_RESTART_COOLDOWN_SEC
            self._release_camera(state)
            return False

    def _get_frame(self, state: CameraState) -> Optional[bytes]:
        if state.camera is None or state.generator is None:
            return None
        try:
            frame = next(state.generator)
            self._set_health(state, True)
            return frame
        except StopIteration:
            print(f"⚠️ {state.config.cam_id}: capture generator exhausted")
        except Exception as e:
            print(f"⚠️ {state.config.cam_id}: capture error {e}")
        self._set_health(state, False)
        self._release_camera(state)
        state.restart_time = time.time() + CAMERA_RESTART_COOLDOWN_SEC
        return None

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

    def camera_runner(self, state: CameraState):
        """Thread function for individual camera capture with automatic restart."""
        print(f"🎬 Starting capture thread for {state.config.cam_id}")

        rk: Optional[Ratekeeper] = None
        try:
            while not self._stop_event.is_set():
                if not self._ensure_camera(state):
                    time.sleep(0.1)
                    continue

                if rk is None and state.camera is not None:
                    fps = state.camera.sensor_specs.get('fps', 20)
                    rk = Ratekeeper(fps, None)

                frame = self._get_frame(state)
                if frame is None:
                    rk = None
                    time.sleep(0.05)
                    continue

                try:
                    self._send_frame(
                        frame,
                        state.frame_id,
                        state.config.msg_name,
                        state.config.stream_type
                    )
                    state.frame_id += 1
                    if rk is not None:
                        rk.keep_time()

                    if state.frame_id % 100 == 0:
                        print(f"📊 {state.config.cam_id}: {state.frame_id} frames processed")
                except Exception as e:
                    print(f"❌ {state.config.cam_id} frame processing error: {e}")
                    rk = None
                    self._set_health(state, False)
                    self._release_camera(state)
                    state.restart_time = time.time() + CAMERA_RESTART_COOLDOWN_SEC
                    time.sleep(0.05)

        finally:
            print(f"🔚 {state.config.cam_id} capture thread stopped (processed {state.frame_id} frames)")
            self._release_camera(state)
            self._set_health(state, False)

    def run(self):
        """Main execution loop - starts camera threads and monitors"""
        print("🎬 Starting RK3588 camera capture threads")

        threads: list[tuple[CameraState, threading.Thread]] = []
        for state in self.camera_states:
            thread = threading.Thread(
                target=self.camera_runner,
                args=(state,),
                daemon=True,
                name=f"cam_{state.config.cam_id}"
            )
            thread.start()
            threads.append((state, thread))
            print(f"✅ Started capture thread for {state.config.cam_id}")

        if not threads:
            print("❌ No camera threads started - exiting")
            return 1

        try:
            print("🔄 RK3588 Camera Daemon running...")
            print("   Press Ctrl+C to stop")

            while not self._stop_event.is_set():
                time.sleep(5)
                for idx, (state, thread) in enumerate(list(threads)):
                    if not thread.is_alive():
                        print(f"⚠️ Capture thread for {state.config.cam_id} stopped; restarting")
                        new_thread = threading.Thread(
                            target=self.camera_runner,
                            args=(state,),
                            daemon=True,
                            name=f"cam_{state.config.cam_id}"
                        )
                        new_thread.start()
                        threads[idx] = (state, new_thread)

        except KeyboardInterrupt:
            print("🛑 RK3588 Camera Daemon interrupted by user")
        except Exception as e:
            print(f"❌ RK3588 Camera Daemon error: {e}")
        finally:
            print("🔚 RK3588 Camera Daemon shutting down...")
            self._stop_event.set()
            for state, thread in threads:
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
