# Repository guidance

- Keep changes focused, reviewable, and documented.
- Never commit credentials, API keys, tokens, or private customer data.
- Update tests and documentation with behavior changes.
- Confirm before making destructive or externally visible changes.

## Which instruction wins

The four rules above win for secrets, destructive git operations, publishing, deployment, purchases, and anything that leaves this repository. The implementation plan's permission to continue routine local work applies only inside those bounds. Do not push to `main`. Open a pull request.

Codex Astra and this build agent work on separate branches and adapt to each other's commits. Do not rewrite or delete the other agent's commits. Rebase onto `main` rather than diverging from contracts that are already there.

## File ownership

| Path | Owner | Notes |
| --- | --- | --- |
| `src/venturelab/contracts/`, `src/venturelab/workflow/`, `src/venturelab/review/` | Codex Astra for the design | `workflow/planner.py` is the dashboard queue. It submits to the shared execution engine described in `docs/dashboard-convergence.md` |
| `src/venturelab/appkit/` | Grok, build and test | Inputs, rules, paths, redaction and the session helper moved here. `costs/` and `security/` no longer have source files |
| `src/venturelab/appraisal/`, `src/venturelab/curriculum/`, `src/venturelab/documents/`, `src/venturelab/fixture_mark.py` | PR #2 | Appraisal, curriculum, the document store and fixture marks. These paths are integrated in the project workbench. |
| `src/venturelab/finance/`, `src/venturelab/artifacts/`, `src/venturelab/api/`, `src/venturelab/storage/`, `src/venturelab/worker/`, `src/venturelab/research/`, `apps/web/`, `dashboard/`, `tests/`, `.github/` | Grok, build and test | Astra reviews difficult financial or security changes. `apps/web/` hosts benchmarks and projects. `dashboard/` retains compatibility assets |
| `pyproject.toml`, `uv.lock`, `package.json`, `pnpm-lock.yaml`, `pnpm-workspace.yaml` | Build lead, through a pull request | Do not install the optional `api` or `research` extras in the default environment |
| `BUILD_STATUS.md`, `docs/architecture.md`, `docs/api-contract.md`, `docs/design-system.md` | Build lead maintains; Astra can replace design sections | Do not edit `docs/VENTURELAB_IMPLEMENTATION_PLAN.md` to remove personal links |

Branch names for this agent use `cursor/<description>-67b4`. Astra uses its own branch. Both merge only through a pull request into `main`.
