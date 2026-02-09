# Model Inventory - EnhancedOpenPilot

**See full documentation**: `/home/vcar/EnhancedOpenPilot/docs/NPU_AND_MODELS.md`

---

## Quick Status

**Total**: 18.45 / 24.0 TOPS (77% util)
- RK3588: 5.65 / 6.0 TOPS (94% util) ⚠️ Tight
- AX650N: 12.8 / 18.0 TOPS (71% util) ✅ Good

**Models**: 6 / 13 ready (46%)
**MVP Deployable**: YES (basic perception + blind spot)

---

## RK3588 Models (6.0 TOPS)

| Model | File | Size | TOPS | Status |
|-------|------|------|------|--------|
| Vision Encoder | `driving_vision.rknn` | 36 MB | 1.4 | ✅ Have |
| Policy Network | `driving_policy.rknn` | 8.2 MB | 0.9 | ✅ Have |
| Driver Monitor | `headpose_ultra_light.rknn` | 1.3 KB | 0.15 | ✅ Have |
| YOLOPv2 (stereod) | `YOLOPv2.rknn` | - | 1.2 | ⚠️ **Need** |
| CREStereo (stereod) | `crestereo.rknn` | - | 1.2 | ⚠️ Need |
| FastFlowNet (stereod) | `fastflownet.rknn` | - | 0.8 | ⚠️ Need |

---

## AX650N Models (18.0 TOPS)

### Front Camera (3.8 TOPS)
| Model | File | Size | TOPS | Status |
|-------|------|------|------|--------|
| YOLOE-S (hazardd) | `yoloe_s_ax650n.axmodel` | ~8 MB | 2.5 | ⚠️ **Need** |
| YOLOv11s (gridd) | `yolov11s_ax650n.axmodel` | 9.8 MB | 0.8 | ✅ Have |
| PP-LiteSeg (groundd) | `pp_liteseg_ax650n.axmodel` | 8.0 MB | 0.5 | ✅ Have |

### Left + Right Cameras (4.5 TOPS each)
| Model | File | TOPS | Status |
|-------|------|------|--------|
| YOLOPv2 | `yolopv2_ax650n.axmodel` | 1.2 | ⚠️ **Need** |
| Unidepth | `unidepth_ax650n.axmodel` | 2.5 | ⚠️ **Need** |
| OpticalFlow | `opticalflow_ax650n.axmodel` | 0.8 | ⚠️ Need |

---

## Critical Blockers

1. **YOLOE-S**: Need HuggingFace download
2. **YOLOPv2**: TorchScript export issue (3 models blocked!)
3. **Unidepth**: Need download

**Fallback**: Use YOLOv11m + PP-LiteSeg instead of YOLOPv2 (costs 0.2 TOPS more)

---

## Obsolete (Can Delete)

```bash
rm ZiaPratama_Yolov8_Pothole.axmodel  # 3.2 MB - YOLOE-S replaces
rm tiny_yolov4_license_plate_ax650n.axmodel  # 5.8 MB - YOLOE-S replaces
rm yoloe_l_ax650n.axmodel  # 46 MB - Too big
```

Saves 55 MB storage
