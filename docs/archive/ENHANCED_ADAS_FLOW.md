# EnhancedOpenPilot ADAS Flow Architecture

**Date:** 2025-11-05  
**Purpose:** Define proper ADAS flow integrating multi-camera pipeline with learned policy AI

## **Core Principle**

**Main Pipeline** = Policy AI (learned trajectory generation)  
**Enhanced Pipeline** = Helper features (parallel, modifies main trajectory)  
**Control Layer** = Direct emergency control + strategic coordination

---

## **Data Flow Hierarchy**

### **1. Main Pipeline (Policy AI)**
```
camerad → modeld → controlsd
```
- **Primary trajectory generation** using learned policy
- **Standard openpilot compatibility** - works without enhancements
- **Modeld** generates trajectories using vision + basic object detection

### **2. Enhanced Pipeline (Helper Features - Parallel)**
```
stereod/leftd/rightd → gridd → trackd → predictd
                ↓        ↓        ↓
        [Spatial Map] [Tracking] [Prediction]
```
- **Runs parallel** to main pipeline
- **Correct flow**: Spatial mapping → Object tracking → Trajectory prediction
- **Provides enhanced context** for better AI decisions

### **3. Control Layer (Direct Intervention)**
```
[Emergency] ← trackd TTC → controlsd (immediate braking)
[Speed Control] ← trackd threats → longitudinal_planner (proactive speed limiting)
[Enhancement] ← predictd → modeld (trajectory hints)
[Strategic] ← gridd+navd → desire_helper (lane changes)
[Offset] ← trackd → eop_soc_controller (smart offset)
```

---

## **Corrected Component Flow**

### **Perception → Spatial Mapping**
```
stereod/leftd/rightd → gridd
```
- **stereod**: Creates spatial occupancy from stereo depth
- **leftd/rightd**: Add side camera spatial data
- **gridd**: Fuses into unified occupancy grid / cost map

### **Spatial Mapping → Object Tracking**
```
gridd → trackd
```
- **gridd**: Provides spatial context for tracking
- **trackd**: Tracks objects within mapped space
- **Consistent IDs**: Objects tracked across spatial map

### **Object Tracking → Trajectory Prediction**
```
trackd → predictd
```
- **trackd**: Current object states and velocities
- **predictd**: Future trajectory predictions (2-10s horizon)
- **Enhanced prediction**: Uses spatial context from gridd

---

## **Component Responsibilities**

### **Perception Layer**
- **stereod**: Stereo depth + forward spatial mapping
- **leftd**: Left blind spot + left spatial data  
- **rightd**: Right blind spot + right spatial data
- **camerad**: Main forward camera (primary vision)
- **gridd**: Unified occupancy grid / cost map creation
- **trackd**: Object tracking within spatial map
- **predictd**: Future trajectory prediction

### **Planning Layer**
- **modeld**: Policy AI trajectory generation (main)
- **pathd**: Advanced desire helper (navd integration)
- **desire_helper**: Basic lane change state machine

### **Control Layer**
- **controlsd**: Emergency braking (trackd TTC direct)
- **longitudinal_planner**: Object-based speed limiting (trackd collision threats)
- **eop_soc_controller**: Smart lateral offset (trackd direct)
- **eop_lca_controller**: Lane change coordination (UI/status)

---

## **Object-Based Speed Control Flow (Proactive 1-6s)**

```
trackd → longitudinal_planner → controlsd (SPEED LIMITING)
```

**Process:**
1. **trackd** calculates TTC and collision threat levels for tracked objects
2. **longitudinal_planner** applies object-based speed adjustment using `_apply_object_based_speed_adjustment()`
3. **Speed reduction**: Gradual speed limiting based on threat level and TTC
4. **Integration**: Works alongside VTSC/MTSC, applies most restrictive limit

**Data Flow:**
```
[Object Tracking] → [Threat Assessment] → [Speed Calculation] → [Speed Limiting]
trackd → longitudinal_planner → min(vtsc, mtsc, object) → controlsd
```

**Threat Levels:**
- **Warning (level 1)**: 10-30% speed reduction based on TTC (1-6s)
- **Critical (level 2)**: 30-80% speed reduction based on TTC (1-4s)
- **Integration**: Works with existing VTSC/MTSC controllers

---

## **Emergency Control Flow (Critical < 2s)**

```
trackd → controlsd (IMMEDIATE)
```

**Process:**
1. **trackd** calculates TTC for each tracked object
2. **controlsd** monitors `timeToCollision` and `collisionThreatLevel` fields
3. **Emergency trigger**: TTC < 2.0s AND threat level = 2 (critical)
4. **Immediate action**: Hard braking (-4.0 m/s²) override

**Data Flow:**
```
[Object Detection] → [TTC Calculation] → [Emergency Decision] → [Brake Override]
stereod/leftd/rightd → gridd → trackd → controlsd → actuators
```

---

## **AI Enhancement Flow (Strategic 2-10s)**

```
predictd → modeld (TRAJECTORY HINTS)
```

**Process:**
1. **predictd** generates future object trajectories
2. **Enhanced input** provided to modeld policy network
3. **Policy AI** incorporates predictions into trajectory generation
4. **Better decisions** through future context awareness

**Data Flow:**
```
[Current Tracking] → [Future Prediction] → [AI Enhancement] → [Trajectory Update]
trackd → predictd → modeld → controlsd
```

---

## **Strategic Planning Flow (Navigational 10+s)**

```
navd → pathd → desire_helper → modeld (LANE CHANGE REQUESTS)
```

**Process:**
1. **pathd** analyzes navd for upcoming maneuvers
2. **pathd** evaluates gridd spatial map for feasibility
3. **pathd** requests lane changes via desire_helper
4. **desire_helper** coordinates timing and safety
5. **modeld** executes lane change trajectory

**Data Flow:**
```
[Navigation Data] → [Spatial Analysis] → [Change Request] → [Execution]
navd + gridd → pathd → desire_helper → modeld
```

---

## **Smart Offset Flow (Lateral Adjustment)**

```
trackd → eop_soc_controller → controlsd (LATERAL OFFSET)
```

**Process:**
1. **trackd** identifies adjacent vehicles from side cameras
2. **eop_soc_controller** calculates smart offset based on vehicle size/position
3. **Direct offset** applied to lateral control
4. **No planning layers** - direct object-to-control path

**Data Flow:**
```
[Side Camera Detection] → [Smart Offset Calculation] → [Lateral Adjustment]
leftd/rightd → trackd → eop_soc_controller → controlsd
```

---

## **Key Architectural Principles**

### **1. Correct Data Flow**
- **Spatial First**: Map space → Track objects → Predict motion
- **Parallel Enhancement**: Enhanced pipeline enhances main pipeline
- **Direct Emergency**: Emergency control bypasses all planning

### **2. Policy AI First**
- **Modeld** uses learned policy, not traditional planning
- **Enhanced data** feeds AI for better decisions
- **Spatial context** improves AI performance

### **3. Modular Design**
- Each component has clear responsibility
- Graceful degradation when hardware unavailable
- No circular dependencies

---

## **CPU Workload Considerations**

### **Keep All Components Because:**
1. **gridd**: Essential spatial mapping foundation
2. **trackd**: Rich object tracking with multi-camera fusion  
3. **predictd**: Future context for AI enhancement
4. **Complete ADAS flow**: Follows industry standards

### **Optimize By:**
1. **Dynamic resolution**: Reduce grid resolution when sparse
2. **Selective processing**: Skip frames when no threats detected
3. **Confidence filtering**: Only process high-confidence detections
4. **Highway mode**: Simplified processing for open road

---

## **Implementation Status**

### **✅ Completed**
- trackd TTC monitoring for emergency braking
- Multi-camera object detection pipeline
- Emergency collision detection in controlsd
- Object-based speed control integration (VTSC/MTSC style)

### **🔄 In Progress**  
- predictd future trajectory enhancement for modeld
- gridd spatial context for policy AI
- Direct controlsd integration

### **📋 Pending**
- pathd redesign as advanced desire helper
- eop_soc_controller smart offset integration
- Complete architecture validation

---

## **Summary**

**Correct ADAS Flow:**
```
Camera → Spatial Mapping → Object Tracking → Trajectory Prediction → Policy AI
   ↓         ↓              ↓                ↓                ↓
stereod/  → gridd →    trackd →      predictd →      modeld
leftd/                                        ↓
rightd                                    controlsd
```

**Key Insight:**
Spatial mapping comes first, then tracking within that space, then prediction of motion. This follows proper ADAS engineering principles while adapting for learned policy AI approach.

**Final Architecture:**
- **Main**: Policy AI trajectory generation
- **Enhanced**: Complete ADAS flow for AI context  
- **Control**: Direct emergency + proactive speed control + strategic coordination
- **Principle**: Industry-standard flow adapted for AI with sunnypilot-style control integration