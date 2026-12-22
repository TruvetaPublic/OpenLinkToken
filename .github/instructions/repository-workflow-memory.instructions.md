---
description: "Repository-specific workflow reminders and verification habits"
applyTo: "**"
---

# Repository Workflow Memory

- [Pin exact versions of all dependencies](#pin-exact-versions-of-all-dependencies)
- [Manage dependencies in pyproject.toml](#manage-dependencies-in-pyprojecttoml)
- [Run prek after edits](#run-prek-after-edits)
- [Superpowers specs](#superpowers-specs)

Keep repository-specific completion steps consistent.

## Pin exact versions of all dependencies

When adding or updating packages in `setup.py` `install_requires`/`extras_require` or `pyproject.toml` dependency lists, always use exact version pins (`==`) rather than ranges or unpinned names.

```text
# Good — reproducible, no surprise upgrades
pyarrow==24.0.0
packaging==24.2

# Avoid — allows unexpected version changes
pyarrow>=19.0.0
packaging
```

**Exception:** Use a minimum-version bound (`>=X.Y`) only when a strict pin would create a cross-package conflict within the same uv workspace (e.g., a shared transitive dependency like `packaging` that is also constrained by a dev tool). Document the reason inline when you do.

## Manage dependencies in pyproject.toml

Keep runtime dependencies in each package's `pyproject.toml` and shared development/tooling dependencies in the workspace dependency groups. Do not add or regenerate `requirements.txt` or `dev-requirements.txt` exports. Sync shared groups with `uv sync --default-index https://pypi.org/simple --group <group> --no-install-workspace`, then sync a selected package and its extras with `uv sync --default-index https://pypi.org/simple --package <package> --no-default-groups --inexact`. The second command preserves the dependencies installed by the first.

After changing dependency metadata, run `uv lock --default-index https://pypi.org/simple` to verify the workspace resolves across supported Python versions. The explicit index prevents environment-specific mirrors from entering the committed lockfile. For the standalone interoperability project, run `uv lock --project tools/interoperability/pyproject.toml`.

## Run prek after edits

After finishing changes to files in this repository, run `prek run --files <changed-files>` from the repository root before considering the task complete. Use the exact files changed for the current task rather than running prek across the whole repository. If it reports problems, address them or clearly report the blocker.

## Superpowers specs

Keep Superpowers design specifications as local working artifacts; never commit files under `docs/superpowers/`.

## launch.json coverage for CLI commands

Every CLI command must have a corresponding entry in `.vscode/launch.json`. When adding or updating any command in `lib/python/openlinktoken-cli/src/main/openlinktoken_cli/commands/`, add or update the matching debug configuration.

Requirements for each configuration:

- `PYTHONPATH` must include all three source roots: `lib/python/openlinktoken-cli/src/main:lib/python/openlinktoken/src/main:lib/python/openlinktoken-core-ai/src/main`
- Use `${input:*}` variables for runtime-variable values (file paths, exchange config paths)
- For commands with potentially destructive side effects, prefer safe defaults (e.g., `--dry-run`, `--demo-mode`)
- Add any new required `inputs` entries to the shared `inputs` array at the bottom of the file
