# Params Naming Update - Apply Manually to stereod.py

## Location: Line 691-739 in stereod.py (_check_calibration_divergence method)

### Find and Replace

**OLD (Line 693)**:
```python
self.params.put("StereoDivergencePct", f"{divergence_pct:.1f}")
```

**NEW**:
```python
self.params.put("StereodCalibDivergencePct", f"{divergence_pct:.1f}")
```

---

**OLD (Line 733)**:
```python
self.params.put("StereoDivergenceStatus", status)
```

**NEW**:
```python
self.params.put("StereodCalibStatus", status)
```

---

**OLD (Line 734)**:
```python
self.params.put("StereoFactoryBaseline", f"{factory_baseline_m*1000:.2f}")
```

**NEW**:
```python
self.params.put("StereodFactoryBaseline", f"{factory_baseline_m*1000:.2f}")
```

---

**OLD (Line 735)**:
```python
self.params.put("StereoRuntimeBaseline", f"{effective_baseline_m*1000:.2f}")
```

**NEW**:
```python
self.params.put("StereodRuntimeBaseline", f"{effective_baseline_m*1000:.2f}")
```

---

**OLD (Line 736)**:
```python
self.params.put("StereoCalibrationSource", self.calibration_source)
```

**NEW**:
```python
self.params.put("StereodCalibSource", self.calibration_source)
```

---

## Summary of Changes

All params now use `Stereod` prefix for clarity:
- ✅ `StereodCalibDivergencePct` (was StereoDivergencePct)
- ✅ `StereodCalibStatus` (was StereoDivergenceStatus)
- ✅ `StereodFactoryBaseline` (was StereoFactoryBaseline)
- ✅ `StereodRuntimeBaseline` (was StereoRuntimeBaseline)
- ✅ `StereodCalibSource` (was StereoCalibrationSource)

This avoids conflicts with future `leftd` and `rightd` daemons!
