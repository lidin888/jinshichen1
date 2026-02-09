# RKNN Converter - Quick Start Guide

Get started converting ONNX models to RKNN in 5 minutes!

## For Complete Beginners (Fresh Computer)

```bash
# 1. Clone/copy this toolkit to your computer
cd ~/EnhancedOpenPilot/tools/rknn_converter

# 2. Run setup (installs everything)
bash setup.sh

# 3. Convert your model!
python3 scripts/convert_all.py \
    /path/to/your/model.onnx \
    output.rknn \
    --type vision \
    --dataset dataset/vision_dataset.txt
```

That's it! You now have a `output.rknn` file ready for RK3588.

---

## Already Have RKNN Toolkit Installed?

Just run the conversion:

```bash
python3 scripts/convert_all.py model.onnx output.rknn --type vision
```

---

## Common Use Cases

### Converting OpenPilot Vision Model

```bash
cd ~/EnhancedOpenPilot/tools/rknn_converter

python3 scripts/convert_all.py \
    ~/openpilot/selfdrive/modeld/models/driving_vision.onnx \
    driving_vision.rknn \
    --type vision \
    --dataset dataset/vision_dataset.txt
```

**Expected output:** `driving_vision.rknn` (~36 MB, takes ~10 minutes)

### Converting OpenPilot Policy Model

```bash
python3 scripts/convert_all.py \
    ~/openpilot/selfdrive/modeld/models/driving_policy.onnx \
    driving_policy.rknn \
    --type policy \
    --dataset dataset/policy_dataset.txt
```

**Expected output:** `driving_policy.rknn` (~8 MB, takes ~5 minutes)

### Converting Without Quantization (Faster)

```bash
python3 scripts/convert_all.py model.onnx output.rknn --type vision
# No dataset needed, conversion is faster, but model is larger
```

---

## What Files Do You Need?

### Minimum Required:
- ✓ Your ONNX model file
- ✓ This toolkit

### Optional (for better results):
- Calibration dataset (.npy files)
- Custom dataset.txt file

---

## Troubleshooting

### "pip: command not found"
```bash
sudo apt-get install python3-pip
```

### "RKNN toolkit not installed"
```bash
pip3 install rknn-toolkit2==2.3.2
```

### "Conversion failed"
See [CONVERSION_GUIDE.md](docs/CONVERSION_GUIDE.md) for detailed troubleshooting.

---

## Next Steps

1. ✅ Convert your model (done!)
2. 📄 Read [README.md](README.md) for detailed usage
3. 📚 Check [CONVERSION_GUIDE.md](docs/CONVERSION_GUIDE.md) for how it works
4. 🚀 Deploy to RK3588 hardware

---

**Need Help?**
- Check README.md for full documentation
- See CONVERSION_GUIDE.md for detailed examples
- Review error messages carefully - they usually tell you what's wrong!
