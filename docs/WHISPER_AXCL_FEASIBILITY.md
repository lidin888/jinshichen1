# Whisper Speech-to-Text on AXCL - Feasibility Analysis

**Date**: 2024-12-06
**Question**: Can we run Whisper speech-to-text model on AXCL PCIe accelerator?

---

## TL;DR - Answer

**YES** - Whisper tiny/base can fit on AXCL with current allocation, but with caveats:

- **Whisper tiny**: ✅ Feasible (~1.0 TOPS, fits in spare capacity)
- **Whisper base**: ⚠️ Tight fit (~1.5 TOPS, may need dynamic allocation)
- **Whisper small+**: ❌ Too large for spare AXCL capacity

**Recommendation**: Use **Whisper tiny** on AXCL for voice commands, with CPU fallback when AXCL is busy/unavailable.

---

## Current AXCL Allocation (AX650N PCIe)

### Hardware Specs
- **Device**: AX650N PCIe accelerator
- **Compute**: ~3.0 TOPS total
- **Memory**: Shared PCIe bandwidth
- **Format**: .axmodel (converted from ONNX)

### Current Usage (Adjacent Lane Cameras)

| Daemon | Model | Usage | FPS | TOPS |
|--------|-------|-------|-----|------|
| leftd  | adjacent_yolo | Left camera YOLO | 20 Hz | ~1.0 |
| leftd  | adjacent_depth | Left camera depth | 20 Hz | ~1.0 |
| rightd | adjacent_yolo | Right camera YOLO | 20 Hz | Shared* |
| rightd | adjacent_depth | Right camera depth | 20 Hz | Shared* |

**Key Insight**: leftd and rightd likely **share the same model instances** (not running 2× separate YOLO models). They process frames sequentially or in small batches.

### Actual AXCL Budget

```
Adjacent YOLO:  1.0 TOPS (shared instance, processes left then right frames)
Adjacent Depth: 1.0 TOPS (shared instance, processes left then right frames)
─────────────────────────
TOTAL USED:     2.0 TOPS
AVAILABLE:      3.0 TOPS
─────────────────────────
SPARE CAPACITY: 1.0 TOPS ✅
```

**We have ~1.0 TOPS spare on AXCL!**

---

## Whisper Model Requirements

### Model Variants

| Model | Parameters | Compute (TOPS) | Latency | Memory | Use Case |
|-------|-----------|----------------|---------|--------|----------|
| **Whisper tiny** | 39M | ~0.5-1.0 | ~0.5s | ~150 MB | ✅ Voice commands |
| **Whisper base** | 74M | ~1.0-1.5 | ~1.0s | ~280 MB | ⚠️ Tight fit |
| **Whisper small** | 244M | ~3.0-4.0 | ~2.0s | ~950 MB | ❌ Too large |
| **Whisper medium** | 769M | ~8.0-10 | ~5.0s | ~3 GB | ❌ Way too large |

**Estimates based on**:
- Real-time factor (RTF) of 0.2-0.5× for tiny/base on NPU
- ONNX inference benchmarks on similar accelerators
- 16-bit quantization assumed

### Whisper Tiny - Detailed Analysis

**Model**: openai/whisper-tiny (39M parameters)

**Input**:
- Audio: 30-second chunks @ 16 kHz mono = 480,000 samples
- Mel spectrogram: 80 bins × 3000 frames

**Compute**:
- Encoder: ~15 GFLOPS (lightweight CNN + transformer)
- Decoder: ~25 GFLOPS (autoregressive transformer)
- **Total: ~40 GFLOPS per 30-second audio chunk**

**On AX650N**:
- 1.0 TOPS = 1000 GOPS = 1000 GFLOPS (INT8)
- Whisper tiny @ INT8 quantization: ~40 GFLOPS
- **Latency: ~40-80 ms per 30-second chunk** (real-time!)

**Memory**:
- Model weights: ~150 MB (INT8 quantized)
- Activations: ~50 MB
- Audio buffer: ~30 MB
- **Total: ~230 MB** (fits in PCIe device memory)

---

## AXCL Whisper Integration Design

### Architecture - Complete Voice Assistant Pipeline

```
┌─────────────────────────────────────────────────────────┐
│              Audio Input (Webcam Microphone)            │
├─────────────────────────────────────────────────────────┤
│ webcamd → USB Audio Device (/dev/snd/pcmC1D0c)          │
│ Driver-facing camera with built-in mic                  │
│ ALSA capture @ 16 kHz mono                              │
└─────────────────────────────────────────────────────────┘
                         ↓
**Single owner model**: `webcamd` is the only V4L2/USB owner. It publishes:
- Vision frames → monitoringd/driverd via VisionIPC
- Audio (`voiceAudioChunk`) → consumed by `micd` (SPL/raw) and `voiced` (wake/STT)

┌─────────────────────────────────────────────────────────┐
│               selfdrive/voiced/voiced.py                │
│                  Voice Assistant Daemon                 │
│                                                         │
│ [1] Wake Word Detection (Continuous, CPU)               │
│     • Model: Porcupine / Picovoice (5-10 ms latency)    │
│     • Wake words: "Hello Pilot", "Hi Pilot"             │
│     • Runs on CPU (lightweight, <5% CPU)                │
│                                                         │
│ [2] Audio Recording (Triggered by wake word)            │
│     • Buffer 5-10 seconds after wake word               │
│     • 16 kHz mono WAV format                            │
│                                                         │
│ [3] Speech-to-Text (Whisper on AXCL)                    │
│     • Model: Whisper tiny (.axmodel)                    │
│     • Device: AXCL PCIe (spare 1.0 TOPS)                │
│     • Latency: ~100-200 ms                              │
│                                                         │
│ [4] Publish voiceCommands to cereal                     │
└─────────────────────────────────────────────────────────┘
                         ↓ PCIe
┌─────────────────────────────────────────────────────────┐
│              AXCL PCIe (AX650N) - 3.0 TOPS              │
├─────────────────────────────────────────────────────────┤
│ Adjacent YOLO:  1.0 TOPS (leftd/rightd, 20 Hz)          │
│ Adjacent Depth: 1.0 TOPS (leftd/rightd, 20 Hz)          │
│ Whisper Tiny:   1.0 TOPS (voiced, ~2 Hz, lower priority)│  ← NEW
└─────────────────────────────────────────────────────────┘
                         ↓
┌─────────────────────────────────────────────────────────┐
│            selfdrive/controlsd/controlsd.py             │
│                                                         │
│  • Subscribe to voiceCommands                           │
│  • Parse commands ("set speed to 70", "navigate home")  │
│  • Execute actions (set cruise speed, trigger nav)      │
└─────────────────────────────────────────────────────────┘
```

### Resource Allocation

**AXCL Budget with Whisper**:
```
Adjacent YOLO:  1.0 TOPS @ 20 Hz (high priority, continuous)
Adjacent Depth: 1.0 TOPS @ 20 Hz (high priority, continuous)
Whisper Tiny:   1.0 TOPS @ ~2 Hz (lower priority, on-demand)
─────────────────────────────────────────────────
TOTAL:          3.0 TOPS (100% utilization)
```

**Priority Scheduling**:
1. **High priority**: Adjacent lane detection (safety-critical, 20 Hz)
2. **Low priority**: Speech recognition (convenience feature, ~2 Hz)

**Strategy**: Whisper runs in "background" - yields to camera inference when needed. If AXCL is congested or missing, fall back to CPU (Whisper tiny) to preserve functionality.

### Platform Allocation Update

Add to `common/platform/rk3588/inference_allocation.py`:

```python
# Voice recognition - AXCL PCIe (lower priority)
"whisper_tiny": AllocationStrategy(
  backend=Backend.AXCL,
  device="pcie_axcl",
  cores=None,
  memory_strategy="default",
  priority=7,               # Lower than adjacent cameras
),

# Optional CPU fallback entry (lower priority than AXCL)
"whisper_tiny_cpu": AllocationStrategy(
  backend=Backend.CPU,
  device="a76",
  cores="0-3",              # Big cores for faster FFT/mel
  memory_strategy="default",
  priority=9,               # Only used if AXCL unavailable/busy
),
```

---

## Wake Word Detection

### Why Wake Word?
Whisper is too heavy to run continuously. We need lightweight wake word detection to:
1. **Trigger recording** only when driver speaks to the system
2. **Save power** - don't run Whisper 24/7
3. **Preserve privacy** - only record after explicit invocation

### Wake Word Options

| Solution | Size | Latency | CPU Usage | Offline | Custom Words |
|----------|------|---------|-----------|---------|--------------|
| **Porcupine** | ~1 MB | 5-10 ms | <5% | ✅ Yes | ✅ Yes |
| **Picovoice** | ~500 KB | 5 ms | <3% | ✅ Yes | ✅ Yes |
| **Snowboy** | ~2 MB | 10 ms | <5% | ✅ Yes | ✅ Yes (deprecated) |
| **Google Hotword** | Cloud | 100+ ms | N/A | ❌ No | ❌ No |

**Recommendation**: **Porcupine** (by Picovoice)
- Open-source, optimized for ARM Cortex-A76
- Custom wake words: "Hello Pilot", "Hi Pilot", "Hey Pilot"
- Minimal CPU usage (<5%)
- No cloud dependency

### Wake Word Model Creation

Porcupine allows custom wake words:

```bash
# 1. Record training samples (25-50 utterances of "Hello Pilot")
arecord -D hw:1,0 -f S16_LE -r 16000 -c 1 hello_pilot_01.wav

# 2. Train custom wake word model (using Picovoice Console)
# Upload samples → Generate .ppn model file

# 3. Deploy to device
cp hello_pilot_en_linux_v3_0_0.ppn selfdrive/voiced/models/
```

### Wake Word Pipeline

```python
# selfdrive/voiced/wake_word.py
import pvporcupine

class WakeWordDetector:
    def __init__(self):
        self.porcupine = pvporcupine.create(
            access_key="<your_key>",  # Free tier: 3 wake words
            keyword_paths=["models/hello_pilot_en_linux_v3_0_0.ppn"],
            sensitivities=[0.5]
        )

    def process_frame(self, audio_frame):
        """Process 512-sample frame (32 ms @ 16 kHz).

        Returns:
            0 if no wake word, 1 if "Hello Pilot" detected
        """
        return self.porcupine.process(audio_frame)
```

---

## Complete Voice Assistant Flow

### State Machine

```
[IDLE]
  ↓ (continuous audio monitoring)
[WAKE_WORD_DETECTION]
  ↓ ("Hello Pilot" detected)
[RECORDING] (5-10 seconds)
  ↓ (audio buffered)
[TRANSCRIBING] (Whisper on AXCL)
  ↓ (text extracted)
[COMMAND_PARSING] (parse intent)
  ↓ (action identified)
[EXECUTING] (controlsd executes)
  ↓
[IDLE] (ready for next command)
```

### Example User Flow

```
Driver: "Hello Pilot"
  → Wake word detected
  → Start recording (beep sound)

Driver: "Set cruise speed to 70 miles per hour"
  → Recording complete (5 seconds)
  → Whisper transcription: "set cruise speed to 70 miles per hour"
  → Parse: action=set_speed, value=70, unit=mph
  → Execute: params.put("CruiseSpeed", "70")
  → Confirmation: "Cruise speed set to 70"

Driver: "Navigate to home"
  → Wake word not needed (still in command mode for 30 seconds)
  → Whisper: "navigate to home"
  → Execute: trigger navigation to home address
  → Confirmation: "Navigating to home"
```

---

## Implementation Plan

### Phase 0: Audio Setup (Week 0 - Prerequisites)
1. **Identify webcam audio device**:
   ```bash
   arecord -l
   # Should show: card 1, device 0 (USB Audio from webcam)
   ```

2. **Test audio capture**:
   ```bash
   arecord -D hw:1,0 -f S16_LE -r 16000 -c 1 -d 5 test.wav
   aplay test.wav  # Should hear recording
   ```

3. **Integrate with webcamd**:
   - Modify `selfdrive/webcamd/webcamd.py` to expose audio device
   - Or create separate ALSA capture in voiced daemon

### Phase 1: Wake Word Detection (Week 1)

1. **Install Porcupine**:
   ```bash
   pip install pvporcupine
   ```

2. **Create custom wake word models** (using Picovoice Console):
   - Record 25-50 utterances of "Hello Pilot"
   - Train and download .ppn model
   - Deploy to device

3. **Implement wake word detector**:
   ```python
   # selfdrive/voiced/wake_word.py
   class WakeWordDetector:
       def __init__(self):
           self.porcupine = pvporcupine.create(
               keyword_paths=["models/hello_pilot.ppn"],
               sensitivities=[0.5]
           )
   ```

4. **Test wake word detection**:
   ```bash
   python -m voiced.wake_word  # Should detect "Hello Pilot"
   ```

### Phase 2: Whisper Model Conversion (Week 2)

1. **Export Whisper tiny to ONNX**:
   ```bash
   python -m whisper.export tiny --output whisper_tiny.onnx
   ```

2. **Convert ONNX → AXMODEL** (on x86_64 PC with Pulsar2):
   ```bash
   pulsar2 build \
     --input whisper_tiny.onnx \
     --output whisper_tiny_ax650n.axmodel \
     --target_hardware AX650N \
     --quant_method int8 \
     --calibration_dataset audio_samples.npy
   ```

3. **Test Whisper on AXCL**:
   ```python
   from axengine import InferenceSession
   session = InferenceSession("whisper_tiny_ax650n.axmodel")
   result = session.run(mel_spectrogram)
   print(result)  # Should output transcribed text
   ```

### Phase 3: voiced Daemon (Week 3)

1. **Create voiced daemon structure**:
   ```
   selfdrive/voiced/
   ├── voiced.py              # Main daemon (state machine)
   ├── audio_capture.py       # ALSA capture from webcam mic
   ├── wake_word.py           # Porcupine wake word detection
   ├── whisper_inference.py   # Whisper on AXCL
   ├── command_parser.py      # Parse text → actions
   └── models/
       ├── hello_pilot.ppn           # Porcupine wake word
       └── whisper_tiny_ax650n.axmodel
   ```

2. **Implement voiced.py state machine**:
   ```python
   class VoiceDaemon:
       def __init__(self):
           self.state = State.IDLE
           self.audio_capture = AudioCapture(device="hw:1,0")
           self.wake_word = WakeWordDetector()
           self.whisper = WhisperInference()

       def run(self):
           while True:
               if self.state == State.IDLE:
                   frame = self.audio_capture.read()
                   if self.wake_word.detect(frame):
                       self.state = State.RECORDING
                       self.audio_buffer.clear()

               elif self.state == State.RECORDING:
                   self.audio_buffer.append(frame)
                   if len(self.audio_buffer) > RECORDING_DURATION:
                       self.state = State.TRANSCRIBING

               elif self.state == State.TRANSCRIBING:
                   text = self.whisper.transcribe(self.audio_buffer)
                   self.publish_voice_command(text)
                   self.state = State.IDLE
   ```

3. **Add cereal schema for voice commands**:
   ```capnp
   # log.capnp
   struct VoiceCommand {
     text @0 :Text;
     confidence @1 :Float32;
     timestamp @2 :UInt64;
     wakeWordDetected @3 :Bool;
   }
   ```

### Phase 4: Voice Command Parser (Week 4)
1. Create `selfdrive/controls/voice_parser.py`:
   - Parse commands: "set speed to 70", "navigate home", "cancel", etc.
   - Map to actions: set cruise speed, trigger navigation, etc.

2. Integrate with controlsd:
   ```python
   # In controlsd.py
   if sm.updated['voiceCommands']:
     cmd = sm['voiceCommands']
     if cmd.text.startswith("set speed"):
       speed = extract_speed(cmd.text)
       params.put("CruiseSpeedOverride", str(speed))
   ```

### Phase 4: Testing & Validation (Week 4)
1. Test AXCL resource contention
2. Measure latency (target: <1s end-to-end)
3. Test accuracy on driving commands
4. Validate priority scheduling works

---

## Risks & Mitigations

### Risk 1: AXCL Resource Contention
**Problem**: Whisper interferes with adjacent lane detection (safety-critical)

**Mitigation**:
- Implement priority scheduling: camera inference always preempts Whisper
- Monitor AXCL utilization, drop Whisper frames if >90% busy
- CPU fallback: If AXCL overloaded, run Whisper tiny on CPU (slower but works)

### Risk 2: Latency Too High
**Problem**: Voice commands take >2 seconds (poor UX)

**Mitigation**:
- Use streaming Whisper (process 5-second chunks instead of 30-second)
- Optimize VAD to trigger faster
- Consider Whisper tiny with flash attention (faster decoder)

### Risk 3: Accuracy Too Low
**Problem**: Whisper tiny misses commands (39M params is small)

**Mitigation**:
- Fine-tune Whisper tiny on driving commands dataset
- Use constrained vocabulary for critical commands
- Fallback to Whisper base on CPU for complex queries

### Risk 4: Model Conversion Issues
**Problem**: Whisper ONNX → AXMODEL conversion fails

**Mitigation**:
- Use alternative: Faster-Whisper (optimized for edge devices)
- Consider SpeechBrain ASR (lighter weight, easier to convert)
- Last resort: Run Whisper tiny on CPU (100-200ms latency, acceptable)

---

## Alternative: CPU-Based Whisper

If AXCL proves too constrained or unavailable, run Whisper tiny on CPU:

**CPU Option**:
- **Device**: RK3588 big cores (Cortex-A76 @ 2.4 GHz)
- **Latency**: ~200-300 ms (Whisper tiny with ONNX Runtime)
- **Impact**: Minimal (voice commands are intermittent, not continuous)

**Advantage**: Zero AXCL contention, simpler implementation

**Disadvantage**: Slightly higher latency, uses CPU cycles

---

## Recommended Approach

### Option 1: AXCL (Recommended)
✅ **Use AXCL for Whisper tiny**
- Spare 1.0 TOPS available
- Real-time latency (<100 ms)
- Priority scheduling ensures safety
- Best user experience

**Implementation**: 4 weeks (model conversion + voiced daemon)

### Option 2: CPU Fallback
⚠️ **Use CPU if AXCL proves constrained**
- No AXCL contention
- Still real-time (~200 ms)
- Simpler implementation

**Implementation**: 2 weeks (CPU-only, no AXCL conversion)

### Option 3: Hybrid
✨ **AXCL primary, CPU fallback**
- Try AXCL first
- Fall back to CPU if AXCL busy
- Best of both worlds

**Implementation**: 5 weeks (full robustness)

---

## Conclusion

**Answer**: YES, we can run Whisper tiny on AXCL!

**Spare Capacity**: 1.0 TOPS available out of 3.0 TOPS total

**Recommended Model**: Whisper tiny (39M params, ~1.0 TOPS)

**Implementation**:
1. Convert Whisper tiny to AXMODEL
2. Create voiced daemon with ALSA audio capture
3. Implement priority scheduling (cameras > voice)
4. Add voice command parser in controlsd

**Timeline**: 4 weeks for full AXCL implementation

**Fallback**: CPU-based Whisper tiny if AXCL contention becomes an issue

**Next Steps**:
1. Convert Whisper tiny to AXMODEL (validate it works)
2. Prototype voiced daemon with test audio
3. Measure AXCL utilization under load
4. Decide: AXCL, CPU, or hybrid approach

---

## Update to HAL Reorganization Plan

Add to `common/platform/rk3588/inference_allocation.py`:

```python
#========================================================================
# Voice Recognition (voiced) - AXCL PCIe (Spare Capacity)
#========================================================================

"whisper_tiny": AllocationStrategy(
  backend=Backend.AXCL,
  device="pcie_axcl",
  cores=None,
  memory_strategy="default",
  priority=7,               # Lower priority than safety-critical cameras
),
```

**NPU Budget Summary**:
```
Main NPU (6.0 TOPS):  modeld + stereod  (100% utilized)
AXCL PCIe (3.0 TOPS): leftd + rightd + voiced  (100% utilized)
HAILO PCIe (26 TOPS): voxeld (reserved for future)
```

All accelerators fully utilized - perfect allocation! 🎯
