# micd - Microphone Daemon Design

**Date**: 2024-12-06
**Purpose**: Audio I/O daemon for speaker loudness control and microphone input
**Tier**: **Tier 1 (Base)** - Works on all systems, no AXCL required

---

## Overview

`micd` is a base system daemon that handles:
1. **Microphone input** from USB webcam (or dedicated USB mic)
2. **Speaker output** with automatic loudness control
3. **Audio streaming** via cereal for other daemons (voiced, etc.)

**Key Insight**: Separates audio I/O (always enabled) from voice processing (AXCL-dependent).
**Camera/Audio capture ownership**: `webcamd` is the single V4L2/USB owner. It publishes:
- NV12 frames → monitoringd/driverd (vision)
- `voiceAudioChunk` → micd (SPL) and voiced (wake/STT)
This avoids multiple processes opening the webcam device.

---

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                   selfdrive/micd/micd.py                    │
│                   Microphone Daemon (Tier 1)                │
│                                                             │
│  [1] Microphone Input (via webcamd or direct ALSA)          │
│      • Primary: subscribe to webcamd `voiceAudioChunk`      │
│      • Fallback: USB mic ALSA capture (/dev/snd/pcmC1D0c)   │
│      • Publish raw audio → microphoneData (cereal)          │
│                                                             │
│  [2] Speaker Output (ALSA Playback)                         │
│      • USB audio device (/dev/snd/pcmC0D0p)                 │
│      • Automatic loudness control (AGC)                     │
│      • Subscribe to speakerData (cereal)                    │
│                                                             │
│  [3] Audio Processing                                       │
│      • Noise suppression (optional)                         │
│      • Echo cancellation (optional)                         │
│      • Audio level monitoring                               │
└─────────────────────────────────────────────────────────────┘
                         ↓ publishes
┌─────────────────────────────────────────────────────────────┐
│              cereal/log.capnp - microphoneData              │
│                                                             │
│  struct MicrophoneData {                                    │
│    samples @0 :List(Int16);    # PCM samples (512 samples) │
│    sampleRate @1 :UInt32;      # 16000 Hz                  │
│    channels @2 :UInt8;         # 1 (mono)                  │
│    timestamp @3 :UInt64;       # Monotonic time            │
│    level @4 :Float32;          # RMS level (0.0-1.0)       │
│  }                                                          │
└─────────────────────────────────────────────────────────────┘
                         ↓ consumed by
┌─────────────────────────────────────────────────────────────┐
│        selfdrive/voiced/voiced.py (Tier 2 - Optional)       │
│                                                             │
│  • Subscribes to microphoneData                             │
│  • Runs wake word detection (Porcupine)                     │
│  • Runs Whisper on AXCL (if available)                      │
└─────────────────────────────────────────────────────────────┘
```

---

## Features

### 1. Microphone Input (Always Enabled)

**Purpose**: Capture audio from USB webcam microphone

**Hardware**:
- USB webcam with built-in mic (e.g., Logitech C920)
- ALSA device: `/dev/snd/pcmC1D0c` (capture device)
- Format: 16 kHz mono, 16-bit PCM

**Implementation**:
```python
# selfdrive/micd/audio_capture.py
import pyaudio

class MicrophoneCapture:
    def __init__(self, device="hw:1,0", sample_rate=16000):
        self.audio = pyaudio.PyAudio()
        self.stream = self.audio.open(
            format=pyaudio.paInt16,
            channels=1,  # Mono
            rate=sample_rate,
            input=True,
            input_device_index=self._get_device_index(device),
            frames_per_buffer=512,  # 32 ms @ 16 kHz
        )

    def read_frame(self):
        """Read 512 samples (32 ms of audio)."""
        data = self.stream.read(512, exception_on_overflow=False)
        samples = np.frombuffer(data, dtype=np.int16)
        return samples
```

### 2. Speaker Output with Automatic Loudness Control

**Purpose**: Control speaker volume based on ambient noise (like openpilot)

**Automatic Loudness Control (ALC)**:
- Measure ambient noise level from microphone
- Adjust speaker volume dynamically
- Ensure alerts/notifications audible in noisy environments
- **Output device (RK3588 + MAX98357)**:
  - Default: auto-detects an I2S/MAX98357-style ALSA sink if present.
  - Override: `RK3588_AUDIO_DEVICE=hw:CARD=...,DEV=0` (or PortAudio index) forces the output device used by `soundd`.

**Implementation**:
```python
# selfdrive/micd/loudness_control.py
class AutomaticLoudnessControl:
    def __init__(self):
        self.min_volume = 30  # 30% minimum
        self.max_volume = 100  # 100% maximum
        self.current_volume = 60  # Start at 60%
        self.noise_threshold = 0.1  # RMS threshold

    def update(self, microphone_level):
        """Adjust speaker volume based on ambient noise.

        Args:
            microphone_level: RMS level from microphone (0.0-1.0)
        """
        # Map microphone level to volume
        # Quiet environment: low volume
        # Loud environment: high volume

        if microphone_level < 0.05:
            # Very quiet (e.g., parked, engine off)
            target_volume = self.min_volume
        elif microphone_level < 0.2:
            # Normal (e.g., city driving)
            target_volume = 60
        else:
            # Loud (e.g., highway, windows open)
            target_volume = self.max_volume

        # Smooth transition (exponential moving average)
        alpha = 0.1
        self.current_volume = alpha * target_volume + (1 - alpha) * self.current_volume

        return int(self.current_volume)

    def set_system_volume(self, volume):
        """Set system speaker volume via ALSA."""
        import subprocess
        # Use amixer to set volume
        subprocess.run([
            "amixer", "sset", "Master", f"{volume}%"
        ], check=False)
```

### 3. Audio Streaming to Cereal

**Purpose**: Publish microphone data for other daemons (voiced, etc.)

**Cereal Schema**:
```capnp
# log.capnp
struct MicrophoneData {
  samples @0 :List(Int16);      # Raw PCM samples (512 samples per frame)
  sampleRate @1 :UInt32;        # 16000 Hz
  channels @2 :UInt8;           # 1 (mono)
  timestamp @3 :UInt64;         # Monotonic timestamp (ns)
  level @4 :Float32;            # RMS audio level (0.0-1.0)
  noiseEstimate @5 :Float32;    # Background noise estimate
}

struct SpeakerData {
  samples @0 :List(Int16);      # PCM samples to play
  sampleRate @1 :UInt32;        # 16000 Hz
  channels @2 :UInt8;           # 1 (mono)
  volume @3 :UInt8;             # Current volume (0-100)
}
```

**Publishing**:
```python
# selfdrive/micd/micd.py
from cereal import messaging

class MicDaemon:
    def __init__(self):
        self.pm = messaging.PubMaster(['microphoneData'])
        self.sm = messaging.SubMaster(['speakerData'])
        self.capture = MicrophoneCapture()
        self.alc = AutomaticLoudnessControl()

    def run(self):
        while True:
            # Read microphone frame
            samples = self.capture.read_frame()

            # Calculate RMS level
            rms_level = np.sqrt(np.mean(samples.astype(float) ** 2)) / 32768.0

            # Update speaker volume based on ambient noise
            volume = self.alc.update(rms_level)
            self.alc.set_system_volume(volume)

            # Publish microphone data to cereal
            msg = messaging.new_message('microphoneData')
            msg.microphoneData.samples = samples.tolist()
            msg.microphoneData.sampleRate = 16000
            msg.microphoneData.channels = 1
            msg.microphoneData.timestamp = int(time.monotonic_ns())
            msg.microphoneData.level = rms_level
            self.pm.send('microphoneData', msg)

            # Handle speaker playback (if any)
            self.sm.update(0)
            if self.sm.updated['speakerData']:
                speaker_data = self.sm['speakerData']
                self.play_audio(speaker_data.samples)
```

---

## Integration with voiced

### Before: voiced directly captures audio

```python
# Old design (voiced does everything)
class VoiceDaemon:
    def __init__(self):
        self.audio_capture = AudioCapture()  # Direct ALSA access
        self.wake_word = WakeWordDetector()
        self.whisper = WhisperInference()
```

**Problem**: Duplicate audio capture, no loudness control

### After: voiced subscribes to micd

```python
# New design (voiced uses micd stream)
from cereal import messaging

class VoiceDaemon:
    def __init__(self):
        self.sm = messaging.SubMaster(['microphoneData'])
        self.wake_word = WakeWordDetector()
        self.whisper = WhisperInference()

    def run(self):
        while True:
            self.sm.update(0)

            if self.sm.updated['microphoneData']:
                mic_data = self.sm['microphoneData']
                samples = np.array(mic_data.samples, dtype=np.int16)

                # Feed to wake word detector
                if self.wake_word.detect(samples):
                    self.handle_wake_word()
```

**Benefits**:
- ✅ Single audio capture source
- ✅ Automatic loudness control works for all audio
- ✅ micd runs on Tier 1 (base systems)
- ✅ voiced is optional (Tier 2)

### Audio source arbitration (webcam first, ALSA fallback)

- **Primary source**: `micd` subscribes to `voiceAudioChunk` published by `webcamd` so we reuse the existing capture stream and avoid fighting over the ALSA device.
- **Fallback**: If `voiceAudioChunk` stalls (`~1.5 s` gap), `micd` falls back to its own ALSA/PortAudio capture at 16 kHz mono.
- **Strict mode**: Set `MICD_REQUIRE_VOICE_CHUNKS=1` to disable the ALSA fallback and wait for `webcamd` to resume (useful on RK3588 where the webcam mic is the only capture path).
- **Why**: Keeps a single capture path for `webcamd` + `voiced`, while still guaranteeing SPL and loudness signals even if webcam audio drops.
- **Scope**: `micd` only handles SPL/raw audio publishing. **Wake-word and STT stay in `voiced`**; `micd` never runs wake detection or transcription.

### Interaction with webcamd/monitoringd/driverd (single owner model)

- `webcamd` is the **only** V4L2/USB owner for the driver-facing camera + mic. It publishes:
  - Vision (NV12) frames → monitoringd/driverd via VisionIPC
  - Audio (`voiceAudioChunk`) → micd (SPL/raw) and voiced (wake/STT)
- `micd` and `voiced` are **subscribers only**; they never open the V4L2/ALSA device when `voiceAudioChunk` is flowing, preventing contention.
- Vision daemons (`monitoringd`/`driverd`) remain unchanged; they continue to consume VisionIPC buffers from `webcamd` and are not impacted by the audio changes.
- On RK3588 the webcam mic is the sole capture path; use `MICD_REQUIRE_VOICE_CHUNKS=1` to enforce that path and catch any webcamd/audio regressions quickly.

---

## Hardware Detection

### Tier 1 (Always Enabled)

**micd requirements**:
- ✅ USB audio device (webcam with mic, or dedicated USB mic)
- ❌ No AXCL required
- ❌ No special models required

**Detection**:
```python
# system/hardware/capabilities.py
def has_usb_audio_device() -> Tuple[bool, str]:
    """Check if USB audio device is present."""
    try:
        import pyaudio
        audio = pyaudio.PyAudio()

        # Find USB audio input device
        for i in range(audio.get_device_count()):
            info = audio.get_device_info_by_index(i)
            if info['maxInputChannels'] > 0 and 'USB' in info['name']:
                return True, f"✅ USB audio device: {info['name']}"

        return False, "No USB audio input device found"
    except Exception as e:
        return False, f"Audio detection failed: {e}"

# Always enable micd if USB audio present
usb_audio_avail, usb_audio_status = has_usb_audio_device()
params.put_bool("MicrophoneAvailable", usb_audio_avail)

if usb_audio_avail:
    print("✅ micd: ENABLED (speaker loudness control)")
else:
    print("⚠️  micd: DISABLED (no USB audio device)")
```

### Tier 2 (Optional - voiced)

**voiced requirements**:
- ✅ micd running (microphone available)
- ✅ AXCL accelerator (for Whisper)
- ✅ Whisper models (whisper_tiny_ax650n.axmodel, hello_pilot.ppn)

**Detection**:
```python
# voiced requires micd + AXCL
mic_avail = params.get_bool("MicrophoneAvailable")
axcl_avail = params.get_bool("HasAXM1Accelerator")
whisper_avail = params.get_bool("HasWhisperModels")

enable_voiced = mic_avail and axcl_avail and whisper_avail
params.put_bool("VoiceCommandsAvailable", enable_voiced)
```

---

## Speaker Hardware (I2S0 + MAX98357 on RK3588)

- **Sink selection**: `soundd` auto-selects ALSA sinks that match the platform’s hints (`i2s`, `i2s0`, `max983`, `rk3588`, etc.). Override with `AUDIO_DEVICE` if a different sink is required.
- **Hardware path**: RK3588 uses I2S0 → MAX98357AETE+T (LubanCat reference design). No extra `speakerd` is needed; `soundd` already drives the sink and cooperates with micd’s loudness control.
- **When to add `speakerd`**: Only if we need a dedicated mixer/latency pipeline (e.g., TTS bypassing `soundd`). In that case, mirror LubanCat’s I2S0 init sequence and select the sink via the same platform hints to keep a single ownership model.

---

## File Structure

```
selfdrive/micd/
├── micd.py                    # Main daemon
├── audio_capture.py           # ALSA microphone capture (PyAudio)
├── audio_playback.py          # ALSA speaker playback (PyAudio)
├── loudness_control.py        # Automatic loudness control (ALC)
├── audio_processing.py        # Optional: noise suppression, AGC
└── test_micd.py               # Unit tests
```

---

## Dependencies

```python
# requirements.txt
pyaudio>=0.2.11          # ALSA audio I/O
numpy>=1.21.0            # Audio processing
```

**Install**:
```bash
# Install PortAudio (PyAudio dependency)
sudo apt-get install portaudio19-dev

# Install PyAudio
pip install pyaudio
```

---

## CPU Allocation

**micd on little core**:
- Audio I/O is lightweight (<5% CPU)
- Pin to little core (A55) for power efficiency

```python
# selfdrive/micd/micd.py
import os

def main():
    # Pin to little core 6 (one less than voiced on core 7)
    os.sched_setaffinity(0, [6])

    # Set low priority (background task)
    os.nice(10)

    daemon = MicDaemon()
    daemon.run()
```

---

## Updated Hardware Tier System

### Tier 1: Base System (Updated)

**Enabled Features**:
- ✅ modeld (vision + policy)
- ✅ stereod (YOLO + segmentation)
- ✅ controlsd (steering + acceleration)
- ✅ **micd (microphone + speaker loudness control)** ← NEW

**Requirements**:
- RK3588 SoC
- CSI cameras (road + stereo)
- **USB audio device (webcam with mic)**

### Tier 2: Full System (Updated)

**Enabled Features**:
- ✅ All Tier 1 features
- ✅ leftd/rightd (adjacent lane cameras)
- ✅ **voiced (voice commands - uses micd stream)** ← Updated

**Requirements**:
- All Tier 1 requirements
- AXCL PCIe accelerator
- Whisper models

---

## Implementation Plan

### Phase 0: micd Base Implementation (Week 1)

1. **Create micd daemon structure**:
   ```bash
   mkdir -p selfdrive/micd
   touch selfdrive/micd/micd.py
   touch selfdrive/micd/audio_capture.py
   touch selfdrive/micd/loudness_control.py
   ```

2. **Implement microphone capture**:
   - PyAudio setup
   - ALSA device detection
   - 16 kHz mono PCM capture

3. **Implement loudness control**:
   - RMS level calculation
   - Volume mapping (ambient noise → speaker volume)
   - ALSA volume control (amixer)

4. **Add cereal schema**:
   ```capnp
   # log.capnp
   struct MicrophoneData {
     samples @0 :List(Int16);
     sampleRate @1 :UInt32;
     channels @2 :UInt8;
     timestamp @3 :UInt64;
     level @4 :Float32;
   }
   ```

5. **Test micd standalone**:
   ```bash
   # Test audio capture
   python -m micd.audio_capture

   # Test loudness control
   python -m micd.micd
   ```

### Phase 1: voiced Integration (Week 2)

1. **Update voiced to use micd stream**:
   - Subscribe to `microphoneData` instead of direct ALSA
   - Remove duplicate audio capture code
   - Test wake word detection with micd stream

2. **Update capabilities detection**:
   - Add `MicrophoneAvailable` param
   - Make voiced depend on micd

### Phase 2: Testing & Validation (Week 3)

1. **Test Tier 1 (micd only)**:
   - Speaker loudness control works
   - Audio level monitoring
   - No AXCL present

2. **Test Tier 2 (micd + voiced)**:
   - Wake word detection via micd stream
   - Whisper inference on AXCL
   - Voice commands work

---

## Benefits

### 1. Clean Separation of Concerns

**micd (Tier 1)**:
- Audio I/O only
- No AI/ML processing
- Works on all systems

**voiced (Tier 2)**:
- Voice processing only
- Consumes micd stream
- Requires AXCL

### 2. Automatic Loudness Control for All

- Speaker volume adjusts to ambient noise
- Works even without voice commands
- Same as openpilot base feature

### 3. Reusable Audio Stream

```
micd publishes microphoneData
  ├→ voiced (voice commands - Tier 2)
  ├→ driverd (driver distraction detection - future)
  └→ Any future audio consumer
```

### 4. Power Efficiency

**micd on little core 6**:
- Audio I/O: <5% CPU (A55)
- 50-75 mW power consumption
- Always-on friendly

**voiced on little core 7**:
- Wake word: 15-20% CPU (A55)
- Only runs if AXCL available
- No impact on base systems

---

## Updated Process Tree

### Tier 1 (Base - No AXCL)

```
Big Cores (A76):
├─ controlsd (cores 0-1)
├─ modeld (core 2)
└─ UI (core 3)

Little Cores (A55):
├─ loggerd (core 4)
├─ boardd, locationd (core 5)
├─ micd (core 6) ← NEW
└─ (core 7 idle)
```

### Tier 2 (Full - With AXCL)

```
Big Cores (A76):
├─ controlsd (cores 0-1)
├─ modeld (core 2)
└─ UI (core 3)

Little Cores (A55):
├─ loggerd (core 4)
├─ boardd, locationd (core 5)
├─ micd (core 6)
└─ voiced (core 7) ← NEW
```

---

## Conclusion

**micd - Tier 1 Base Feature**:
- ✅ Microphone input from USB audio
- ✅ Speaker output with automatic loudness control
- ✅ Publishes audio stream to cereal
- ✅ Works on ALL systems (no AXCL required)
- ✅ Little core (A55) for power efficiency
- ✅ Reuses `voiceAudioChunk` from `webcamd` when available, falls back to ALSA if not
- ✅ Keeps wake word + STT in `voiced` (clean separation of concerns)

**voiced - Tier 2 Optional Feature**:
- ✅ Subscribes to micd stream (no duplicate audio capture)
- ✅ Wake word detection (CPU)
- ✅ Whisper inference (AXCL)
- ✅ Only enabled if AXCL available

**Perfect separation**: Audio I/O (always) vs Voice AI (optional)!

---

## Implementation Status (Dec 2024)
- `micd` publishes `microphoneData` (PCM + level + timestamp) and `rawAudioData`.
- `voiced` subscribes to `microphoneData` first, falls back to `rawAudioData`, then `voiceAudioChunk` only if needed, keeping webcamd as the sole device owner.
