# Repository Guidelines

## Project Structure & Module Organization
- `selfdrive/` remains the canonical openpilot process tree (controls, car interfaces, UI); `nagaspilot/selfdrive` overrides RK3588-specific assets and controllers.
- `system/` contains device services (manager, logger, hardware daemon) plus `system/tests` for process-level regression checks.
- `common/` offers reusable numerical and messaging helpers; keep new shared logic here.
- `cereal/` stores Cap'n Proto schemas; regenerate messaging bindings with `scons` before committing changes.
- Utilities and references live in `scripts/`, `docs/`, and `tools/`; hardware bring-up artefacts sit under `dragonpilot/` and `porting/`.

## Build, Test, and Development Commands
- `pip install -e ".[dev,testing]"` sets up the local virtualenv with developer and test extras.
- **RKNN Model Conversion (required before first build):**
  - Must be done on **x86_64 PC** with `rknn-toolkit2` installed (not ARM device)
  - `python3 tools/rknn/convert_models.py` converts all ONNX models to `.rknn` format for RK3588 NPU
  - Copy generated `.rknn` files to RK3588 device under `selfdrive/modeld/models/`
  - See `selfdrive/modeld/models/README_RKNN.md` for detailed conversion guide
- `scons -u -j$(nproc)` builds native messaging, visiond, and UI binaries after schema or C++ changes.
- `pytest` (configuration in `pyproject.toml`) runs the full Python and C++ harness; use `pytest -m "not slow"` for quicker iterations.
- `./scripts/lint/lint.sh --fast` covers `ruff`, shebang checks, and optional mypy/codespell when `--fast` is omitted.
- `./launch_openpilot.sh` brings up the full stack with bundled flags; tailor `launch_env.sh` for containerized workflows.

## Coding Style & Naming Conventions
- Python follows `ruff` with `indent-width = 2` and `line-length = 160`; prefer `time.monotonic` over `time.time`, and avoid banned direct-import modules noted in `[tool.ruff.lint.flake8-tidy-imports]`.
- Adopt snake_case for Python, UpperCamelCase for class names, and use descriptive scopes when extending C++/capnp files.
- Run `ruff format` before committing UI or control changes; C/C++ patches should satisfy `.clang-tidy` and existing SCons warnings.

## Testing Guidelines
- Tests live alongside code (`selfdrive/test`, `system/tests`, `common/tests`, plus board bring-up suites like `test_rk3588_hardware.py`).
- Name new Python tests `test_<feature>.py` and mark long-running cases with `@pytest.mark.slow`.
- Maintain coverage by adding route replays or hardware simulations when touching control loops; include log snippets under `tools/replay`.
- Use `pytest --lf` to re-run failures and capture artifacts in `release/` when investigating regressions.

## Commit & Pull Request Guidelines
- Follow the existing Conventional Commits style (`feat(rk3588): …`, `fix(ui): …`) with concise, imperative subjects.
- Squash WIP commits before opening a PR; include a summary, validation steps (tests, replays), and link relevant GitHub or Jira issues.
- Add screenshots or route logs for UI/vision changes, and call out hardware assumptions or calibration needs in the PR description.
