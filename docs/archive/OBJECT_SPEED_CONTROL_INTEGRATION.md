# Object-Based Speed Control Integration

This document describes the integration of trackedObjects-based speed control into EnhancedOpenPilot's longitudinal control system, following the established dragonpilot pattern of vision data influencing control parameters.

## Overview

The integration adds object-based speed reduction to the existing VTSC (Vision Turn Speed Controller) and MTSC (Map Turn Speed Controller) systems. It uses collision threat data from trackedObjects to apply proactive speed adjustments before emergency braking is required.

## Architecture

### Data Flow
```
stereod/leftd/rightd → gridd → trackd → longitudinal_planner → speed_limit
                                              ↓
modelV2 → VTSC → speed_limit ───┬──→ min() → v_cruise_adjusted → controlsd
GPS+Map → MTSC → speed_limit ───┘
```

### Integration Pattern
Following dragonpilot's approach:
1. **Optional Control**: Speed adjustments are optional limits, not mandatory commands
2. **Exception Safety**: Never crashes the main control loop on vision data errors
3. **Non-Intrusive**: Works within existing infrastructure without creating parallel control paths
4. **Physics-Based**: Uses proven speed calculation methods similar to VTSC/MTSC

## Implementation

### Core Method: `_apply_object_based_speed_adjustment()`

Located in `selfdrive/controls/lib/longitudinal_planner.py`, this method:

1. **Consumes trackedObjects** from the state manager
2. **Filters for threats** - objects ahead in our lane with collisionThreatLevel ≥ 1
3. **Identifies most critical threat** - lowest timeToCollision (TTC)
4. **Calculates speed reduction** based on threat level and TTC
5. **Returns optional speed limit** - None if no adjustment needed

### Speed Reduction Logic

```python
# Critical threat (level 2)
if ttc < 2.0:    reduced_speed = max(current_speed * 0.3, 2.0)  # Major reduction
elif ttc < 4.0:  reduced_speed = max(current_speed * 0.6, 5.0)  # Moderate reduction
else:            reduced_speed = max(current_speed * 0.8, 8.0)  # Minor reduction

# Warning threat (level 1)  
if ttc < 3.0:    reduced_speed = max(current_speed * 0.7, 6.0)  # Significant reduction
elif ttc < 6.0:  reduced_speed = max(current_speed * 0.85, 8.0) # Moderate reduction
else:            reduced_speed = max(current_speed * 0.9, 10.0) # Minor reduction

# Safety: Only apply if actually slower than current speed
return reduced_speed if reduced_speed < current_speed else None
```

**Key Safety Features:**
- **No speed increase**: Never increases speed above current (handles low-speed edge cases)
- **Minimum speeds**: Ensures safe minimum speeds for each threat level
- **Graceful fallback**: Returns None if no reduction needed

### Integration with Existing Controllers

The object-based speed limit is applied alongside VTSC and MTSC limits:

```python
# In longitudinal_planner.py
v_cruise_adjusted = min(v_cruise_adjusted, vtsc_speed_limit, mtsc_speed_limit, object_speed_limit)
```

This ensures the most restrictive limit is always applied for safety.

## Message Structure

### trackedObjects Schema
```capnp
struct TrackedObject {
  # ... existing fields ...
  
  # Collision monitoring data (added for speed control)
  timeToCollision @20 :Float32 = 999.0;    # seconds, 999 = no threat
  collisionThreatLevel @21 :Int8 = 0;      # 0=none, 1=warning, 2=critical
}
```

### Threat Level Definitions
- **0 (None)**: No collision threat, normal driving
- **1 (Warning)**: Potential conflict, proactive speed reduction
- **2 (Critical)**: Immediate danger, significant speed reduction

## Configuration

### Parameters
- **Minimum Speed**: 2.0 m/s for critical threats, varies by threat level
- **Lookahead Distance**: 100m maximum for object consideration
- **Lane Width**: ±2.5m from center for "in-lane" determination

### Safety Features
- **Exception Handling**: All object tracking errors are caught and logged
- **Graceful Degradation**: Falls back to no speed reduction on errors
- **Speed Limits**: Never reduces below safe minimum speeds
- **Filtering**: Only considers objects ahead and in our lane

## Testing

### Integration Test
Run the integration test to verify message structure and speed calculation logic:
```bash
python test_integration_simple.py
```

### Test Scenarios
1. **No Objects**: No speed reduction applied
2. **Safe Object**: Object ahead but no threat (level 0)
3. **Warning Threat**: Moderate TTC requiring speed reduction
4. **Critical Threat**: Short TTC requiring major speed reduction
5. **Adjacent Lane**: Objects in other lanes ignored
6. **Multiple Objects**: Most critical threat takes precedence

## Benefits

### Compared to Emergency Braking
- **Proactive**: Reduces speed before emergency braking needed
- **Smoother**: Gradual speed reduction vs. harsh braking
- **Comfort**: Better passenger experience
- **Efficiency**: Maintains momentum when possible

### Compared to VTSC/MTSC
- **Object-Specific**: Responds to actual vehicles/obstacles
- **Dynamic**: Adapts to traffic conditions in real-time
- **Complementary**: Works alongside curve speed control
- **360° Awareness**: Uses multi-camera tracking data

## Future Enhancements

### Phase 2: Predictive Integration
- Consume predictedObjects for trajectory-based planning
- Add cut-in detection and response
- Integrate with navigation for intersection awareness

### Phase 3: Advanced Features
- Pedestrian/bicycle awareness for urban scenarios
- Merge zone speed adjustment
- Adaptive following distance based on threat assessment

## Safety Considerations

1. **Driver Override**: All speed reductions can be overridden by driver input
2. **System Limits**: Never exceeds vehicle capability or road conditions
3. **Validation**: Continuous monitoring through process replay testing
4. **Redundancy**: Multiple control systems (VTSC, MTSC, object-based) provide backup

## Monitoring

The system logs all speed adjustments for debugging:
```
cloudlog.warning(f"Object tracking error: {e}")  # System errors
cloudlog.info(f"Object speed limit: {speed_limit} m/s")  # Speed reductions
```

Monitor these logs to verify proper operation and tune parameters as needed.

## Troubleshooting

### Common Issues

#### 1. Speed Not Reducing When Expected
**Symptoms**: Objects detected but no speed reduction applied
**Causes**:
- Object outside lane filtering (|yRel| > 2.5m)
- TTC calculation shows no immediate threat
- Current speed already below minimum threshold
- trackedObjects not being updated

**Debugging**:
```python
# Check object properties
for obj in tracked_objects.objects:
    print(f"dRel: {obj.dRel}, yRel: {obj.yRel}, TTC: {obj.timeToCollision}, Threat: {obj.collisionThreatLevel}")
```

#### 2. Speed Reduction Too Aggressive
**Symptoms**: Vehicle slows down excessively for minor threats
**Causes**:
- Threat level set too high by trackd
- TTC calculation being too conservative
- Minimum speed thresholds too high

**Solution**: Adjust threat level calculation in trackd or modify speed reduction percentages.

#### 3. Low-Speed Edge Cases
**Symptoms**: Vehicle speeds up in parking lots or traffic jams
**Cause**: Original logic could suggest higher speeds than current
**Solution**: ✅ Fixed - Now only applies reduction if calculated speed < current speed

### Performance Monitoring

#### Key Metrics to Track
1. **Reduction frequency**: How often speed limits are applied
2. **Average reduction**: Typical speed reduction percentage
3. **False positive rate**: Speed reductions when no threat exists
4. **Missed threats**: Critical objects not triggering reduction

#### Log Analysis
```bash
# Monitor object tracking errors
grep "Object tracking error" /data/openpilot.log

# Monitor speed limit applications  
grep "Object speed limit" /data/openpilot.log

# Check trackedObjects availability
grep "trackedObjects" /data/openpilot.log | grep -v "Object tracking"
```

### Parameter Tuning

#### Adjustable Parameters
- **Lane width**: ±2.5m (line 282) - adjust for different road types
- **Lookahead distance**: 100.0m (line 281) - adjust for highway vs city
- **Speed reduction factors**: 0.3-0.9 (lines 300-319) - adjust aggressiveness
- **Minimum speeds**: 2.0-10.0 m/s (lines 300-319) - adjust for traffic conditions

#### Tuning Guidelines
- **Conservative**: Increase minimum speeds, reduce speed factors
- **Aggressive**: Decrease minimum speeds, increase speed factors  
- **Highway**: Increase lookahead, adjust lane width
- **City**: Decrease lookahead, focus on closer threats

### Validation Testing

#### Unit Tests
Run the integration test to verify basic functionality:
```bash
python test_integration_simple.py
```

#### Scenario Testing
Test these scenarios in simulation:
1. **Highway traffic**: Multiple vehicles, varying distances
2. **City driving**: Intersections, parked cars, pedestrians
3. **Cut-in scenarios**: Adjacent lane vehicles merging
4. **Low visibility**: Rain, fog, night conditions

#### Performance Validation
- Ensure no impact on main control loop timing
- Verify graceful degradation when trackd unavailable
- Confirm proper fallback to VTSC/MTSC when object tracking fails