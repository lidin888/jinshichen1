# EP_ Prefix Migration Plan (EnhancedOpenPilot Rebrand)

**Goal**: Replace legacy `EP_`/`EnhancedOpenpilot` naming with the `EP_`/`EnhancedOpenPilot` branding, with no backward-compatibility shims. Keep a single prefix across params, env vars, UI strings, and docs.

---

## Scope
- **Runtime params/env**: `common/params_keys.h`, offroad panels, launch env scripts, daemon overrides.
- **Messaging/schema**: Cap’n Proto fields or services that still include `EP` in names.
- **UI**: Qt offroad panels, translations, onroad overlays, alerts.
- **Docs/Tests/Tools**: Scripts, test fixtures, conversion guides, and README content.

### Risks
- Param wipe required (`/data/params`) once keys change.
- UI translations must be updated in lockstep to avoid missing strings.
- Any consumer expecting legacy names (third-party tools/scripts) will break by design.

---

## Plan
1) **Inventory (done once)**  
   - `rg "EP"` across repo. Split into **runtime-critical** (params/schema/UI) vs **archive/docs**.
2) **Schema/Param rename**  
   - Update `common/params_keys.h` + Qt bindings to `EP*`.  
   - Update any `cereal` schema/service IDs carrying `EP` (e.g., `EPLQRState`) → `EP...`; regenerate bindings if touched.
3) **Daemon/UI sweep**  
   - Manager/launch_env scripts, offroad panels, sound/ui feature toggles, groundd/pathd controllers, tests.  
   - Update defaults/env var names in daemons (`EP*` → `EP*`) and remove compatibility reads.
4) **Docs/Tools cleanup**  
   - Replace branding/URLs and param names in active docs and tooling.  
   - Archive docs can be updated opportunistically; avoid blocking on them.
5) **Data reset + validation**  
   - Clear old params on devices (`rm -rf /data/params/*`).  
   - Smoke test UI panels, control toggles, monitoring, plate/groundd, etc.  
   - Verify translations build with new keys.

---

## Quick Wins (short list)
- `launch_env.sh`: rename `EPDeviceModelSelected` → `EPDeviceModelSelected`.
- Qt UI: params and settings in `selfdrive/ui/ui.cc`, `offroad/settings.cc`, `offroad/model_selector.cc`, etc.
- Groundd/Pathd controllers: update `README` and runtime toggles to `EP*`.
- Monitoring docs/tests: convert EP_* env/param references to EP_* to match new webcamd/micd conventions.

---

## Validation Checklist
- No `EP_` string in runtime code paths (`rg "EP_" --iglob '!(docs/archive)/*'`).
- Offroad/Onroad UI builds with updated translations; no missing string warnings.
- Params directory repopulated with `EP*` keys only.
- Voice/camera/ground/plate controllers still load and respond to toggles using the new keys.

