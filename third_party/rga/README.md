# Rockchip RGA Library

**Version**: RK3588
**Source**: Lubancat RKNPU2 SDK
**Original Path**: `/home/vcar/lubancat/lubancat_ai_manual_code/dev_env/rknpu2/3rdparty/rga/RK3588/`

## Contents

- **include/** - RGA header files (17 files)
  - `im2d.h` - Main IM2D API
  - `rga.h` - RGA core definitions
  - `drmrga.h` - DRM integration
  - `im2d_*.h` - IM2D API components
  - etc.

- **lib/** - Pre-compiled shared library
  - `librga.so` (212 KB, aarch64 Linux)

## Purpose

RGA (Raster Graphics Accelerator) provides hardware-accelerated image processing on Rockchip RK3588:
- Resize (100x faster than CPU: 25ms → 0.2ms)
- Format conversion (NV12, RGB, RGBA, etc.)
- Rotation, flip, crop
- Zero-copy DMA-BUF operations

Used by EnhancedOpenpilot for:
- Camera preprocessing (modeld, stereod, leftd/rightd)
- Livestream encoding (variable resolution)
- Efficient multi-camera pipelines

## Build Integration

Conditionally compiled for aarch64 only (see `common/SConscript`):

```python
if arch == "aarch64":
  rga_env = env.Clone()
  rga_env.Append(CPPPATH=['#third_party/rga/include'])
  rga_env.Append(LIBPATH=['#third_party/rga/lib'])
  rga_env.Append(LIBS=['rga', 'drm'])
  _rga_pool = rga_env.SharedLibrary('rga_pool', ['rga_pool.cc'])
```

## License

Rockchip proprietary (included in lubancat SDK for RK3588 development)

## References

- [Rockchip RGA Documentation](https://github.com/airockchip/librga)
- [Lubancat RK3588 Manual](https://doc.embedfire.com/linux/rk356x/quick_start/zh/latest/index.html)
- EnhancedOpenpilot Implementation: `docs/RGA_OPTIMIZATION_MINIMAL.md`
