# VentureLab

VentureLab is a commercialisation research workbench. Its product dashboard compares 15 real products against public filings, field measurements, fuel-economy ratings, shipment guidance and crowdfunding records. The Python core also runs twelve versioned skills in a separate fictional building-controls exercise. [Documentation and repository map](docs/README.md)

## Open the product dashboard

Install uv and pnpm, then run these commands from the repository root.

```sh
uv sync --locked --extra dashboard
pnpm --dir dashboard install --frozen-lockfile
pnpm --dir dashboard build
uv run --frozen venturelab dashboard
```

Open **http://127.0.0.1:8765**. The local dashboard saves completed runs to SQLite so you can rerun the calculations and reopen a previous result. The Products, Financials, Evidence and Checks pages use the same figures as the command line. Read the [15-product report](docs/product-benchmarks.md) for the sources, field conditions and forecast cutoffs.

To run every comparison and its controlled trials, or inspect just one case:

```sh
uv run --frozen venturelab benchmarks
uv run --frozen venturelab benchmarks --case dropbox
```

## Collaboration

This repository is intended for development with human contributors and AI coding assistants, including Codex and Grok. Keep credentials and secrets out of version control; use environment variables and repository secrets instead.

## Getting started

Install Python 3.11 or newer and [uv](https://docs.astral.sh/uv/). From the repository root, run:

```sh
uv sync --locked --extra graph
uv run --frozen venturelab doctor
uv run --frozen venturelab skills list
uv run --frozen venturelab --log-json graph-demo
uv run --frozen venturelab history --run-id building-controls-graph-v1 --stage publish
uv run --frozen pytest -q
```

The case reports £2,400 in first-year customer benefit under the fictional assumptions. The graph writes business records to `data/venturelab.sqlite` and execution checkpoints to `data/checkpoints.sqlite`. Running it again reopens the same case. Use `--run-id ID` for a separate case. The original ten-stage `venturelab demo` also runs with a base installation. Both examples operate locally after installation.

To run an individual skill with your own JSON, use the [skills guide](docs/skills.md). For human decisions, safe restart and operational logging, follow the [operations guide](docs/operations.md). The [Astra handoff](BUILD_STATUS.md) and [responsibility map](docs/astra-coverage.md) identify the integration points for Grok.

## Implementation plan

Read the complete [VentureLab implementation plan for Grok](docs/VENTURELAB_IMPLEMENTATION_PLAN.md).
