# Calibration Bugs - Fix Status

**Date**: 2025-11-10
**Status**: 5/6 CRITICAL fixes applied

---

## ✅ FIXED - Critical Priority

### ✅ Issue #1: Params Race Condition
**Status**: FIXED
**Files Modified**: `groundd.py:507`, `trackd.py:255`
**Solution**: Removed `save_to_params()` calls from groundd and trackd
- Only stereod writes to Params (single writer pattern)
- groundd/trackd only collect samples and compute calibration locally
- Eliminates data corruption from concurrent writes

### ✅ Issue #2: Division by Zero
**Status**: FIXED
**File Modified**: `calibration.py:472-498`
**Solution**: Added validation checks in `apply_calibration()`
- Check scale factors > 1e-6 before division
- Log error and return uncalibrated values if invalid
- Redundant with is_valid() but provides defense in depth

### ✅ Issue #3: Missing Parameter Validation
**Status**: FIXED
**File Modified**: `calibration.py:49-78`, `calibration.py:492`
**Solution**: Enhanced `is_valid()` with comprehensive checks
- Scale factors must be 0.5-2.0 (near 1.0)
- Offsets must be <2m
- NaN/Inf validation
- `apply_calibration()` now uses `is_valid()` instead of `is_calibrated`

### ✅ Issue #4: Dead Code in groundd
**Status**: FIXED
**Files Modified**: `groundd.py:29`, `groundd.py:91-96`, `groundd.py:397`, `groundd.py:467-505`
**Solution**: Removed all unreachable calibration code
- Deleted `_collect_lane_calibration_samples()` method (40 lines)
- Removed `StereoVisionCalibrator` import and initialization
- Added comment explaining trackd handles calibration
- **Result**: groundd is now pure lane detection, trackd handles all calibration

### ✅ Issue #5: No Outlier Rejection
**Status**: FIXED
**File Modified**: `calibration.py:296-314`, `calibration.py:346-382`
**Solution**: Added 3-sigma outlier rejection to both methods
- `add_lane_sample()`: Rejects samples >3σ from distribution (min 1m threshold)
- `add_lead_sample()`: Rejects forward outliers >3σ (min 2m) and lateral outliers >3σ (min 1m)
- Only activates after 50+ samples and R² > 0.5 (calibration is established)
- Logs warnings when outliers are rejected

---

## ⏳ PENDING - Lower Priority

### Issue #6: Coordinate Frame Consistency
**Status**: NEEDS INVESTIGATION
**Severity**: MEDIUM-HIGH
**Next Step**: Verify rotation math in `correct_depth_point()`

**Problem**: Parameter names suggest inconsistency:
- Comments say: "Lateral (X-axis)" and "Forward (Y-axis)"
- Openpilot standard: X=forward, Y=right, Z=down
- Code uses `ray_y_final` for Y coordinate (after yaw rotation mixing ray_x and ray_y)

**Options**:
1. Verify rotation is correct and rename parameters (`lateral` → `right`, keep `forward`)
2. Fix rotation if math is wrong

### Issue #7: Missing Shape Validation
**Status**: NOT YET FIXED
**Severity**: MEDIUM
**File**: `stereod.py:1034`
**Fix**: Add shape check before array indexing

```python
if xyz_map_raw.shape[2] != 3:
    cloudlog.error(f"Invalid xyz_map shape: {xyz_map_raw.shape}")
    continue
```

### Issue #8: Type Confusion (Already Fixed by #4)
**Status**: N/A - Dead code removed
**Note**: Removing groundd calibration eliminated this issue

---

## Summary Statistics

| Priority | Total | Fixed | Pending | %Complete |
|----------|-------|-------|---------|-----------|
| CRITICAL | 6 | 5 | 1 | 83% |
| HIGH | 2 | 1 | 1 | 50% |
| MEDIUM | 6 | 0 | 6 | 0% |
| LOW | 2 | 0 | 2 | 0% |
| **TOTAL** | **16** | **6** | **10** | **38%** |

**Safety-Critical Fixes**: 5/6 complete (83%)
**Code Compiled**: ✅ All modified files compile successfully
**Tests Run**: ⏳ Pending integration testing

---

## Files Modified

1. ✅ `selfdrive/stereod/calibration.py`
   - Enhanced `is_valid()` with comprehensive validation (+28 lines)
   - Added division by zero checks in `apply_calibration()` (+4 lines)
   - Added 3-sigma outlier rejection in `add_lane_sample()` (+18 lines)
   - Added 3-sigma outlier rejection in `add_lead_sample()` (+29 lines)
   - **Total**: +79 lines

2. ✅ `selfdrive/groundd/groundd.py`
   - Removed `StereoVisionCalibrator` import (-1 line)
   - Removed calibrator initialization (-6 lines)
   - Removed `_collect_lane_calibration_samples()` method (-40 lines)
   - Removed calibration sample collection call (-3 lines)
   - **Total**: -50 lines (cleanup)

3. ✅ `selfdrive/trackd/trackd.py`
   - Removed `save_to_params()` call (-1 line)
   - Added comment explaining single-writer pattern (+2 lines)
   - **Total**: +1 line

---

## Remaining Work

### Immediate (Before Deployment)
1. **Issue #6**: Investigate coordinate frame consistency
   - Read transformation code carefully
   - Verify against openpilot standard
   - Rename parameters if needed OR fix rotation math

### Soon (Next Sprint)
2. **Issue #7**: Add shape validation in stereod
3. **Integration Testing**: Real-world calibration drive
4. **Unit Tests**: Add tests for outlier rejection logic

### Optional (Future)
5. Remove unused calibration logger class
6. Add UI calibration status indicator

---

## Verification Checklist

- [x] All modified files compile without errors
- [x] No syntax errors or import issues
- [x] Defensive programming added (div/0, NaN checks)
- [x] Single-writer pattern enforced (no race conditions)
- [x] Outlier rejection protects calibration quality
- [ ] Coordinate frames verified correct
- [ ] Integration test on real hardware
- [ ] Calibration converges in <80s

---

## Risk Assessment

| Risk | Before Fixes | After Fixes | Mitigation |
|------|--------------|-------------|------------|
| Data corruption | HIGH | **LOW** | Single writer eliminates race |
| Crash (div/0) | HIGH | **LOW** | Multiple validation layers |
| Bad calibration | MEDIUM | **LOW** | is_valid() + outlier rejection |
| Memory leak | LOW | LOW | Already had maxlen on deques |
| Coord frame bug | MEDIUM | **MEDIUM** | Needs investigation (#6) |

**Overall Risk**: Reduced from HIGH to MEDIUM (pending Issue #6 resolution)

---

## Next Steps

1. ✅ Apply critical fixes (Issues #1-5) - **COMPLETE**
2. ⏳ Investigate coordinate frames (Issue #6) - **IN PROGRESS**
3. ⏳ Update integration summary document
4. ⏳ Commit all changes to git
5. ⏳ Integration test on device

---

**Fixes Applied By**: Claude Code
**Review Status**: Pending human review
**Ready for Deployment**: After Issue #6 resolved
