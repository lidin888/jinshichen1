# Repository Guidelines

## Project Structure & Module Organization
- `selfdrive/` hosts planners, perception, and mapping (`mapd`, `pathd`); co-locate new services with their runtime peers and reuse helpers under `selfdrive/test/`. See `docs/design/navigation.md` for the navigation → trajectory flow.
- `system/manager/` orchestrates startup, with device daemons under `system/*`; tweak configs there instead of cloning scripts.
- Shared math, params, and cap'n proto schemas live in `common/` and `cereal/`; import via the `openpilot.*` namespace to satisfy lint guards.
- Developer tooling sits in `tools/` and `scripts/`, while design history and release notes live in `docs/` and `release/`. Tests stay next to code (`common/tests`, `system/**/tests`, `tools/lib/tests`).

## Build, Test, and Development Commands
- `./tools/op.sh setup` provisions the Python 3.11 environment using the extras defined in `pyproject.toml`.
- `./tools/op.sh build` (or `scons -u -j$(nproc)`) compiles native pieces; add `--asan`, `--ubsan`, or `--minimal` when debugging or targeting devices.
- `./tools/op.sh test [-m "not slow"]` runs the pytest suite with xdist grouping; record the exact command in your PR.
- `./tools/op.sh lint --fast` runs `ruff`, `mypy`, codespell, and repo checks—keep it clean before pushing.
- `./tools/op.sh replay <route>` validates behavioral changes against recorded drives; prefer simulator runs only when replay data is unavailable.

## Coding Style & Naming Conventions
- Python uses two-space indentation, a 160-character limit, and targets 3.11; run `ruff check .` before review and only `--fix` what you understand.
- Stick to `snake_case` functions, `UpperCamelCase` classes, and `SCREAMING_SNAKE_CASE` shared params. Keep new modules importable as `openpilot.<package>`.
- Add type hints on new public APIs and gate hardware-specific logic behind params or feature flags.

## Testing Guidelines
- Default to `pytest -n auto --dist=loadgroup`; reuse markers like `slow`, `tici`, and `skip_tici_setup` so CI shards remain healthy.
- Pair driving or perception changes with a replay run and mention the command in the PR description.
- Hardware-heavy suites in `system/camerad/test` and similar folders stay skipped on RK3588—follow that pattern for new fixtures.
- Avoid `pytest.main`; rely on utilities in `selfdrive/test/helpers.py` for custom harnessing.

## Commit & Pull Request Guidelines
- Favor imperative commit titles with optional scope, e.g. `feat(pathd): implement AXCL runtime` or `Add mapd daemon and split side camera processes`.
- Squash fixups and note linked issues, new params, or artifacts in the body.
- PRs should outline motivation, testing evidence, and rollout risks; attach screenshots or drive logs when UI or perception outputs change.
- Track the active target branch from `docs/status/branches.md` and avoid force-pushing while reviews are in flight.
