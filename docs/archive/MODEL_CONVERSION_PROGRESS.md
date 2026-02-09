# Model Conversion Progress

**Date**: 2025-11-11
**Goal**: Convert 7 missing models for full system deployment

---

## ✅ Successfully Downloaded

### 1. CREStereo (Stereo Depth)
- **Source**: PINTO model zoo
- **Files**: 318 MB tar.gz with multiple resolutions
- **Downloaded**: `crestereo_init_iter2_480x640.onnx` (24 MB)
- **Status**: ❌ **PERMANENTLY BLOCKED** - fundamental reshape incompatibility
- **Errors tried**:
  - `disable_rules=['replace_inner_dim_shuffle_tp_rs_to_rs_gather']` → Still fails
  - `disable_rules=['swap_transpose_reshape']` → Still fails
  - `disable_rules=['swap_reshape_exsoftmax13']` → Still fails
- **Root cause**: `Can not reshape from [40, 16, 30, 9] to [40, 4, 900, 9]` (16×30 ≠ 4×900)
- **Decision**: Model architecture incompatible with RKNN, abandon CREStereo
- **Alternative**: Try HITNET or MobileStereoNet from ibaiGorordo

---

## ❌ Blocked Downloads

### 2. YOLOE-S (Universal Hazard Detection)
- **Blocker**: Requires HuggingFace authentication
- **Tried**: Direct GitHub, model zoo
- **Status**: User needs to login and download manually
- **Impact**: No universal hazard detection (animals, debris, potholes, plates, signs)

### 3. YOLOPv2 (Multi-task Detection)  
- **Blocker**: TorchScript export has SequenceConstruct op unsupported by RKNN/Pulsar2
- **Tried**: Direct export, ONNX simplification
- **Status**: Need PyTorch checkpoint (not TorchScript .pt)
- **Impact**: Blocking 3 models (RK3588 stereod + AX650N left/right)
- **Fallback**: Use YOLOv11m + PP-LiteSeg (costs 0.2 TOPS more per camera)

### 4. Unidepth (Metric Depth)
- **Status**: Not attempted yet
- **Alternative**: DepthAnything V2 (already have 27 MB AXMODEL)

### 5. RAFT/NeuFlow (Optical Flow)
- **Status**: Not found in PINTO model zoo
- **Tried**: Direct URLs (404)
- **Next**: Try HuggingFace or skip for MVP

### 6. FastFlowNet (Optical Flow)
- **Status**: Not attempted yet
- **Likely**: Need to source from original authors

---

## Recommendation

**Deploy MVP without these models**:
- Use DepthAnything V2 instead of Unidepth ✅
- Use YOLOv11m + PP-LiteSeg instead of YOLOPv2 ✅  
- Skip CREStereo, optical flow for MVP ⏭️
- Skip YOLOE-S for MVP (use specialized models) ⏭️

**MVP works with existing 6 models!**

---

## Files Downloaded

```
/home/vcar/EnhancedOpenPilot/tools/rknn/examples/
├─ crestereo_init_iter2_480x640.onnx (24 MB) ⚠️ Won't convert
├─ crestereo_combined_iter2_480x640.onnx (22 MB)
├─ crestereo_next_iter2_480x640.onnx (16 MB)
└─ crestereo_iter2.tar.gz (318 MB - can delete)
```
