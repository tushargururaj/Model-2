# TideProof Git Workflow

Team EcoVoxels follows a clean, PR-based branching model to keep `main` stable and deployable at all times.

---

## Core Branching Rules

1. **Never commit directly to `main`** once teammates have joined and the initial scaffold is pushed.
2. Create a feature branch from `main` for every task or module:
   ```bash
   git checkout main
   git pull origin main
   git checkout -b feat/<module-name>
   ```
   Examples:
   - `feat/data-pipeline-ndvi`
   - `feat/backend-claims-api`
   - `feat/frontend-map-inspector`
3. Open a **Pull Request (PR)** into `main` when ready. Keep PRs focused and small.

---

## Commit Message Convention

Use clear, imperative prefixes:
- `feat: ...` — New feature or endpoint
- `fix: ...` — Bug fix
- `docs: ...` — Documentation updates
- `chore: ...` — Tooling, dependencies, scaffolding
- `refactor: ...` — Code cleanup without behavior change

---

## Git Safety Rules

- **Never run `git push --force`** or rewrite shared commit history on `main`.
- **Always check `git status`** and verify your build/tests/scripts pass before committing.
- **Never commit large satellite rasters (`*.tif`, `*.tiff`)**, `.env` files, `node_modules/`, or `.venv/` directories. All of these are excluded in `.gitignore`.
