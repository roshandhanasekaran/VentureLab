# VentureLab documentation

[Astra decisions for the active integration PRs](astra-integration-decisions.md) cover the canonical dashboard, execution owner, research questions and financial reference cases.

| If you want to… | Start here |
| --- | --- |
| Use the project workspace and read the example outputs | [Workbench guide](workbench-guide.md) |
| Install the core and run a fictional case | [Project README](../README.md) |
| Explore published product results, charts and earlier evaluations | [Start the local benchmark dashboard](operations.md#local-product-benchmark-dashboard) |
| Reproduce product calculations or inspect their sources | [Product benchmarks](product-benchmarks.md) |
| Find a file or understand ownership | [Repository map](#repository-map) and [Astra responsibility coverage](astra-coverage.md) |
| Run, modify or register a skill | [Skill catalog](skills.md) |
| Run the graph, handle an interruption or inspect logs | [Operations guide](operations.md) |
| Connect an application or worker | [API and data contracts](api-contract.md) and [architecture decisions](architecture.md) |
| Review an analytical conclusion | [Evidence, market sizing and versioning](research-decisions.md) |
| Ask Jev for a probability and decide in code | [Jev judgments](JEV.md) |
| Reproduce local API performance measurements | [Workload and results](workbench-performance.md) |
| Verify the package or pick up the next product milestone | [Build status, evidence and handoff](../BUILD_STATUS.md) |
| Find the original requirements | [Full implementation specification](VENTURELAB_IMPLEMENTATION_PLAN.md) |

## Repository map

```text
README.md                       Install and use the core
AGENTS.md                       Shared contributor guidance
BUILD_STATUS.md                 Tested features, delivery owners and open integration work
capability_report.json          Observed local tools and external verification status
pyproject.toml / uv.lock        Packaging, Python extras, tools and exact dependency resolution
docs/                           Architecture, contracts, research standards and operator guidance
docs/product-benchmarks.md      Case-by-case findings, primary sources, uncertainties and forecast cutoffs
apps/web/                       Single React workbench, generated API types and browser tests
apps/web/src/features/          Benchmark lab and contextual skill advice
apps/web/src/pages/             Projects, runs, evidence, finance, learning and downloads
dashboard/                      Compatibility build command for the workbench
dashboard/public/benchmarks.json   Packaged results for viewing a snapshot without the local API
skills/<skill-id>/SKILL.md      Portable, versioned procedures and worked examples
src/venturelab/
    cli.py, demo.py             Installed commands and the original ten-stage fixture
    contracts/                  Pydantic records, grants, identity checks and JSON Schema export
    workflow/                   Canonical task graph, transactional state, migration and events
    graph_worker.py             Optional LangGraph execution and durable worker checkpoints
    skills/                     Registry, verified skill pins and scoped tool sessions
    skill_tools/                Local calculations and worked exercises for the procedures
    dispatch.py, providers/     Atomic dispatch, bounded cost accounting and Responses validation
    handoff.py, native_results.py   Portable task export, authorised import and stale receipts
    finance/                    Decimal customer value, metered savings, subscription KPIs and vendor cohorts
    benchmarks/                 Public product cases, dated baselines, evaluation trials and comparisons
    benchmarks/service.py       Optional FastAPI service and SQLite history for local benchmark runs
    review/                     Citation adjudication, market scope, retrieval and revision tracking
    research/                   Permitted fetch, extraction, signals, citations and consortium records
    judgments/                  Typed Jev client, question catalogue, truth tables and judgment log
    api/                        Local session, project, curriculum and research HTTP routes
    services/                   Project workflow admission, execution results and source permissions
    worker/                     Leased workers, provider execution and native task dispatch
    artifacts/                  Office exports, real recalculation and PDF previews
    backup.py                   Verified private data-directory backup and restore
    observability.py            Allowlisted operational events and privacy-safe correlation
tests/                          Unit, contract, concurrency, CLI and process-recovery acceptance
scripts/verify_core.py          Locked test suite and separate base/graph wheel installation checks
data/                           Local databases created at runtime (excluded from Git)
```

The source catalog lives once under `skills/`. Wheel builds include it under `venturelab/skill_assets/` so an installed command can resolve a skill from any working directory. Application data belongs in `data/` or an explicit `--db` location. The business database and graph checkpoint file must have separate paths.

The dashboard stores benchmark evaluations in its own SQLite database. Its saved reports can be reopened independently of the fictional workflow's tasks and LangGraph checkpoints.
