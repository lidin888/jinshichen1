# Factory Calibration Tools

**Offline camera calibration for EnhancedOpenPilot** - Get accurate camera parameters without driving.

---

## 🚀 Quick Start (Easiest Method)

### Option 1: Guided Wizard (Recommended)
```bash
cd tools/factory_calibration
python calibrate.py
```

The wizard guides you through all steps automatically! ✨

**Output location**: `~/.camera_calibration/` (outside project, in your home folder)

---

### Option 2: Manual Step-by-Step

scp wide.json comma@device:/data/calibration/camera_intrinsics_video1.json
scp left.json comma@device:/data/calibration/camera_intrinsics_video2.json
scp right.json comma@device:/data/calibration/camera_intrinsics_video3.json
scp stereo.json comma@device:/data/calibration/stereo_calibration.json
```

---

## 📷 Camera System Layout

**Your 4-camera configuration:**

```
TOP ROW: OX03C10 Cameras (Monocular)
┌──────────┐                    ┌──────────┐
│ video0   │                    │ video1   │
│  "Road"  │  8mm sensor        │  "Wide"  │
│ 1.7mm FL │  1.7mm focal       │ 1.7mm FL │
└──────────┘                    └──────────┘
    │                                │
    └─── Used for modelD (vision) ──┘
         NO stereo depth!

           ↕ 25mm vertical offset

BOTTOM ROW: IMX415 Stereo Pair
┌──────────┐ ◄─── 80mm ────► ┌──────────┐
│ video2   │                  │ video3   │
│  "Left"  │                  │ "Right"  │
│  Stereo  │  2.8mm lens      │  Stereo  │
│ 2.8mm FL │                  │ 2.8mm FL │
└──────────┘                  └──────────┘
    └──── Used for stereod (depth) ────┘
          REQUIRES extrinsic calibration
```

**What needs calibration:**
- ✅ **All 4 cameras**: Intrinsic parameters (K matrix, distortion)
- ✅ **IMX415 pair only**: Extrinsic parameters (R, T, baseline)
- ❌ **OX03C10 pair**: NO extrinsic calibration (they're monocular!)

---

## 📁 Tool Files

| File | Purpose |
|------|---------|
| **`calibrate.py`** | 🧙 Interactive wizard (recommended!) |
| `step1_camera_intrinsics.py` | Calibrate single camera (K, distortion) |
| `step2_stereo_extrinsics.py` | Calibrate stereo pair (R, T, baseline) |
| `generate_pattern.py` | Create checkerboard pattern |
| `README.md` | This file |

---

## 🎯 What Gets Calibrated

### Intrinsic Parameters (per camera)
**File**: `step1_camera_intrinsics.py`
**Output**: JSON with camera matrix and distortion

```json
{
  "camera_matrix": {
    "fx": 843.2,  // Focal length X (pixels)
    "fy": 841.8,  // Focal length Y (pixels)
    "cx": 960.5,  // Principal point X
    "cy": 540.3   // Principal point Y
  },
  "distortion": {
    "k1": -0.123,  // Radial distortion
    "k2": 0.045,
    "p1": -0.001,  // Tangential distortion
    "p2": 0.002,
    "k3": 0.012
  }
}
```

---

### Extrinsic Parameters (stereo pair)
**File**: `step2_stereo_extrinsics.py`
**Output**: JSON with R, T, baseline

```json
{
  "rotation_matrix": [[1.0, 0.0, 0.01], [...], [...]],  // 3×3 rotation
  "translation_vector": [[-0.080], [0.0], [0.0]],       // 3×1 position
  "baseline_m": 0.080,  // Distance between cameras (meters)
  "rotation_angle_deg": 1.2  // Alignment quality
}
```

---

## 💡 Understanding the Workflow

```
┌─────────────────────────────────────────────┐
│  STEP 1: Generate Checkerboard Pattern     │
│  Tool: generate_pattern.py                 │
│  Output: checkerboard.pdf                  │
└───────────────┬─────────────────────────────┘
                │
                ▼
┌─────────────────────────────────────────────┐
│  STEP 2: Camera Intrinsics (×4 cameras)    │
│  Tool: step1_camera_intrinsics.py          │
│  Output: road.json, wide.json,             │
│          left.json, right.json             │
│                                             │
│  Captures: 30 images per camera            │
│  Calibrates: K matrix, distortion          │
│  For: ALL 4 cameras                        │
└───────────────┬─────────────────────────────┘
                │
                ▼
┌─────────────────────────────────────────────┐
│  STEP 3: Stereo Extrinsics                 │
│  Tool: step2_stereo_extrinsics.py          │
│  Input: left.json + right.json             │
│  Output: stereo.json                        │
│                                             │
│  Captures: 30 synchronized stereo pairs    │
│  Calibrates: R, T, baseline                │
│  For: ONLY IMX415 pair (video2+video3)     │
│  Skip: OX03C10 cameras (monocular!)        │
└───────────────┬─────────────────────────────┘
                │
                ▼
┌─────────────────────────────────────────────┐
│  STEP 4: Deploy to Device                  │
│  Copy JSON files to /data/calibration/     │
│  - 4 intrinsic files (all cameras)         │
│  - 1 extrinsic file (IMX415 pair only)     │
└─────────────────────────────────────────────┘
```

---

## ✅ Quality Checks

### Good Calibration
- ✅ Reprojection error < 0.5 pixels (excellent)
- ✅ Stereo baseline ≈ 80mm (±5mm)
- ✅ Rotation angle < 5° (well-aligned)

### Poor Calibration
- ❌ Reprojection error > 1.0 pixels → Recalibrate
- ❌ Baseline off by >10mm → Check camera mounting
- ❌ Rotation angle > 10° → Cameras misaligned

---

## 🔧 Troubleshooting

**Checkerboard not detected?**
- Check lighting (avoid glare/shadows)
- Verify square size (25mm ±0.5mm)
- Ensure pattern is flat and rigid

**High reprojection error?**
- Capture more diverse angles
- Ensure pattern is perfectly flat
- Recalibrate with better quality images

**Wrong baseline?**
- Verify physical camera separation
- Check for measurement errors
- Ensure synchronized capture

---

## 📚 Advanced Options

### Custom Checkerboard
```bash
python generate_pattern.py \
  --output pattern.pdf \
  --width 12 --height 9 \
  --square-mm 20
```

### Fewer Images (faster, less accurate)
```bash
python step1_camera_intrinsics.py \
  --camera /dev/video2 \
  --output calib.json \
  --num-images 15  # Minimum is 15
```

---

## 🎓 Learn More

- **What is intrinsic calibration?** → Camera's internal properties (focal length, distortion)
- **What is extrinsic calibration?** → Relationship between cameras (position, rotation)
- **Why two steps?** → Intrinsics are per-camera, extrinsics are for the stereo pair

**OpenCV References:**
- [Camera Calibration](https://docs.opencv.org/4.x/dc/dbb/tutorial_py_calibration.html)
- [Stereo Calibration](https://docs.opencv.org/4.x/d9/d0c/group__calib3d.html)

---

## 💪 Benefits

| vs Runtime Calibration | vs No Calibration |
|------------------------|-------------------|
| ✅ Immediate accuracy | ✅ 10× better accuracy |
| ✅ Manufacturing QA | ✅ Lens distortion fixed |
| ✅ No driving required | ✅ Precise baseline |
| ✅ Repeatable process | ✅ <0.5px error |

---

**Questions?** See the main EnhancedOpenPilot repository for support.

