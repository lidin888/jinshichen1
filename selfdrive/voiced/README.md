# voiced

Voice interaction process that consumes audio from `webcamd`, detects the wake phrase “HELLO PILOT”, and forwards captured clips to the transcription backend.

Pipeline overview:
- Subscribe to `voiceAudioChunk` (16 kHz PCM) and run WebRTC VAD to segment speech (`pipeline.py`).
- Spot the wake phrase by transcribing short probe segments; when detected, arm an 8 s listening window.
- Batch the post-wake audio and send it through the `SenseVoiceTranscriber` wrapper, which shells out to the LubanCat SenseVoice RKNN demo (configurable via `SENSEVOICE_ROOT`, `SENSEVOICE_MODEL`, `SENSEVOICE_TOKENS`).
- Publish results on the `voiceCommand` service (logged for replay) and surface overlay state to the UI via Params (`VoiceOverlayActive`, `VoiceOverlayText`).
- Future-ready for swapping in other transcribers or wake-word engines without touching `webcamd`.

Environment variables:
- `SENSEVOICE_ROOT`, `SENSEVOICE_MODEL`, `SENSEVOICE_TOKENS`: override default install paths.
- `SENSEVOICE_LANGUAGE` (default `auto`), `SENSEVOICE_USE_ITN` (`0`/`1`), `SENSEVOICE_TIMEOUT` (seconds).

Planned enhancements:
- Replace wake-word via transcription with a lightweight detector (openwakeword/Mycroft Precise).
- Feed recognized commands into LLMD or controls logic for lane-change/turn intents.
- Mirror overlay/audio feedback with dedicated UI elements and chimes.
