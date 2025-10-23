# Archived UI Migration Documents

**Date Archived:** 2025-09-30
**Reason:** Consolidated into `UI_MIGRATION_STATUS.md` master tracker

## Files Archived

1. **pyQt5_analysis.md** (68KB)
   - Initial feasibility study
   - Assumed 1920x1080 resolution (wrong)
   - Superseded by gap analysis

2. **pyqt5_architect.md** (15KB)
   - Architecture reference diagram
   - Hardcoded 1920x1080
   - Info merged into status tracker

3. **pyqt5_nagasware_integration.md** (18KB)
   - Component portability matrix
   - Details now in gap analysis
   - Superseded by actual implementation

4. **ui_migration_plan.md** (44KB)
   - Original 7-phase migration plan
   - Assumed 1920x1080
   - Now using UI_MIGRATION_STATUS.md

5. **PHASE1_MIGRATION_PLAN.md** (14KB)
   - Duplicate phase 1 details
   - Phase 1 already complete

6. **PHASE2_MIGRATION_PLAN.md** (21KB)
   - Duplicate phase 2 details
   - Phase 2 already complete

## Active Documents

Use these instead:

- **`/home/vcar/nagaspilot/porting/UI_MIGRATION_STATUS.md`**
  - Master tracker with current status
  - Correct 1024x600 resolution
  - Updated daily

- **`/home/vcar/nagaspilot/porting/UI_MIGRATION_GAP_ANALYSIS.md`**
  - Validation results
  - Component analysis
  - Keep for reference

## Recovery

If needed, these files are version controlled:
```bash
git log --all --full-history -- porting/pyQt5_analysis.md
git show <commit>:porting/pyQt5_analysis.md
```
