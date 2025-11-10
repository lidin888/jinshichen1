# Naming Consistency Fix: occupancyGrid → gridObjects

**Date**: 2025-11-10
**Status**: ✅ COMPLETE
**Priority**: MEDIUM (Consistency & Maintainability)

## Problem

Inconsistent naming pattern across stereod pipeline daemons:

| Daemon | Message Name | Status |
|--------|-------------|--------|
| stereod | stereoObjects | ✅ Consistent |
| leftd | rearLeftObjects | ✅ Consistent |
| rightd | rearRightObjects | ✅ Consistent |
| trackd | trackedObjects | ✅ Consistent |
| predictd | predictedObjects | ✅ Consistent |
| groundd | groundObjects | ✅ Consistent |
| voxeld | voxelObjects | ✅ Consistent |
| lined | lineObjects | ✅ Consistent |
| **gridd** | **occupancyGrid** | ❌ **INCONSISTENT** |

**Expected**: gridObjects
**Actual**: occupancyGrid

## Impact

- **Confusing naming** - breaks pattern
- **Harder maintenance** - special case in code
- **Documentation inconsistency** - pipeline diagrams show mixed naming

## Solution

Rename `occupancyGrid` → `gridObjects` following the established pattern.

### Files to Change

#### 1. Cereal Schema (`cereal/log.capnp`)
```capnp
# BEFORE:
struct OccupancyGrid @0xd4c3b2a1908f7e6d {
  ...
}

# Add Event union entry:
gridObjects @XXX :GridObjects;

# AFTER:
struct GridObjects @0xd4c3b2a1908f7e6d {
  timestamp @0 :UInt64;
  frameId @1 :UInt32;
  grid @2 :OccupancyGrid;  # Nested grid data

  # Or flatten it directly:
  timestamp @0 :UInt64;
  frameId @1 :UInt32;
  resolution @2 :Float32;
  width @3 :UInt16;
  height @4 :UInt16;
  originX @5 :Float32;
  originY @6 :Float32;
  yaw @7 :Float32;
  decayTime @8 :Float32;
  layers @9 :List(OccupancyGridLayer);
  sourceFlags @10 :UInt32;

  struct OccupancyGridLayer {
    ...  # Keep as nested struct
  }
}
```

#### 2. gridd Publisher (`selfdrive/gridd/gridd.py`)
```python
# BEFORE:
self.pm = messaging.PubMaster(["occupancyGrid"])
...
self.pm.send("occupancyGrid", msg)

# AFTER:
self.pm = messaging.PubMaster(["gridObjects"])
...
self.pm.send("gridObjects", msg)
```

#### 3. pathd Subscriber (`selfdrive/pathd/pathd.py`)
```python
# BEFORE:
self.sm = messaging.SubMaster([
    ...
    'occupancyGrid',
])

if self.sm.updated.get('occupancyGrid', False):
    grid_msg = self.sm['occupancyGrid'].occupancyGrid
    ...

# AFTER:
self.sm = messaging.SubMaster([
    ...
    'gridObjects',
])

if self.sm.updated.get('gridObjects', False):
    grid_msg = self.sm['gridObjects']
    self.grid_view = OccupancyGridView.from_message(grid_msg.grid)  # or grid_msg directly
    ...
```

#### 4. OccupancyGridView Helper
```python
# selfdrive/pathd/pathd.py

# Option A: Accept GridObjects message directly
@classmethod
def from_message(cls, grid_objects):
    """Parse GridObjects message"""
    return cls(
        resolution=grid_objects.resolution,
        width=grid_objects.width,
        height=grid_objects.height,
        originX=grid_objects.originX,
        originY=grid_objects.originY,
        ...
    )

# Option B: Keep OccupancyGrid as nested struct
@classmethod
def from_message(cls, occupancy_grid):
    """Parse OccupancyGrid struct (nested in GridObjects)"""
    # Keep current implementation
```

### Migration Strategy

**Option 1: Clean Break (Recommended)**
1. Rename all at once
2. Rebuild cereal
3. Update all subscribers
4. No backward compatibility

**Option 2: Gradual Migration**
1. Add gridObjects alongside occupancyGrid
2. Publish to both for 1-2 releases
3. Update subscribers gradually
4. Deprecate occupancyGrid

**Recommendation**: Option 1 (clean break) - this is internal RK3588 code, no external dependencies.

### Implementation Steps

1. ✅ Document the issue (this file)
2. [ ] Add `struct GridObjects` to cereal/log.capnp
3. [ ] Add `gridObjects @XXX :GridObjects` to Event union
4. [ ] Update gridd to publish gridObjects
5. [ ] Update pathd to subscribe to gridObjects
6. [ ] Rebuild cereal bindings: `scons -u -j4`
7. [ ] Test gridd → pathd communication
8. [ ] Update architecture diagrams
9. [ ] Remove old occupancyGrid references

### Testing Checklist

- [ ] gridd publishes gridObjects successfully
- [ ] pathd receives gridObjects
- [ ] OccupancyGridView.from_message() works
- [ ] Grid-based collision detection still functions
- [ ] Emergency braking with grid obstacles works
- [ ] No crashes or errors

### Architecture After Fix

```
stereod → stereoObjects
leftd → rearLeftObjects
rightd → rearRightObjects
        ↓
trackd → trackedObjects
        ↓
predictd → predictedObjects
groundd → groundObjects
gridd → gridObjects  ✅ CONSISTENT
        ↓
pathd → enhancedTrajectory
```

## References

- Cereal schema: `cereal/log.capnp`
- gridd daemon: `selfdrive/gridd/gridd.py`
- pathd consumer: `selfdrive/pathd/pathd.py`
- Pattern established by: stereoObjects, trackedObjects, predictedObjects, ground Objects

## Status

**Current**: Documented
**Next**: Implement rename in cereal schema
