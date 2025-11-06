# Navigation & Convoy Tracking Log

This log tracks the migration toward the policy-friendly navigation/convoy architecture defined in `docs/design/nav_policy_architecture.md`. It cross-references the current codebase so we can keep the plan, implementation status, and cleanup work in sync.

## System Snapshot (2025-02-XX)

| Area | Current State | Source |
|------|---------------|--------|
| **navd** | Ported from FrogPilot. Publishes `navInstruction`, `navRoute`, `navigationData`. No navmodel. | `selfdrive/navd/navd.py` |
| **map renderer** | Minimal (UI still needs MapLibre assets). | TBD |
| **NOO controller** | Rule-based parser + suppression flag (uses shared maneuver intent helper). | `selfdrive/pathd/noo.py` |
| **Convoy controller** | Lead-follow offset with blind-spot/torque gating. | `selfdrive/pathd/convoy.py` |
| **Path daemon** | Blends model path with SOC, convoy, and NOO severity-based nudges. | `selfdrive/pathd/pathd.py` |
| **UI** | HUD shows nav prompts + convoy indicators; camera previews still TODO. | `selfdrive/ui/qt/onroad/*` |
| **Docs** | Updated to reflect rule-based nav pipeline. | `docs/enhanced/NOO_IMPLEMENTATION.md`, `docs/design/nav_policy_architecture.md` |

## Architecture Alignment Check

- ✅ **Policy-first constraint**: `modelV2` remains untouched; overlays live in `pathd` (`selfdrive/pathd/pathd.py`).
- ✅ **Convoy suppression**: `EOPConvoyController` asserts `suppressed_noo`, and pathd honors it (`selfdrive/pathd/pathd.py:1174`).
- 🟡 **Navigation intent synthesis**: Shared helper exists (`selfdrive/pathd/intent.py`), severity-based nudges apply; still need richer path shaping.
- 🟡 **UI alignment**: HUD shows nav text prompts but rear camera previews + alerts still pending.
- ✅ **Docs**: NOO implementation doc reflects rule-based overlays (no navmodel).

## Legacy Items to Clean

1. Remove any remaining navmodel references in peripheral docs/comments.  
2. Add camera preview logic for convoy/NOO lane changes (match FrogPilot).  

## Work Breakdown & Status

| Task | Status | Notes |
|------|--------|-------|
| Port FrogPilot `navd`/map assets | 🟢 done | MapLibre UI pending |
| NOO controller extraction | 🟢 done | Uses maneuver intent helper |
| Convoy controller | 🟢 done | Shared blind-spot gating |
| Nav intent parser helper | 🟢 done | `selfdrive/pathd/intent.py` |
| Navigation alerts (audible) | 🟢 done | New nav signal/torque alerts triggered off `enhancedTrajectory`. |
| Navigation intent synthesizer | 🟡 in progress | Pathd applies severity nudges; need fuller profiles |
| Optional A* plug-in | 🔴 todo | Blocked on intent layer |
| Shared blind-spot gating helper | 🟢 done | `selfdrive/pathd/blindspot.py` |
| UI surfacing (alerts, camera feed) | 🟡 in progress | HUD prompt consumes enhancedTrajectory metadata; camera previews outstanding |
| RKNN nav integration | ❌ n/a | Out of scope unless new models |

## Next Actions

1. **Doc cleanup**: audit remaining references to navmodel or old nav infrastructure.  
2. **Intent-based offsets**: move severity offset logic into a shared maneuver helper so convoy can reuse it.  
3. **UI plan**: add nav lane-change camera previews and alerts (mirror FrogPilot).  
4. **Path planner**: explore optional A* / lane-graph module when map data is ready.

> Keep this file up to date as milestones land; it is the single source of truth for nav/convoy convergence.
