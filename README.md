# VentureLab

VentureLab is a commercialisation research workbench. Its Python core runs the fictional Predictive Building Controls case locally, checks the financial results and saves the workflow history in SQLite.

## Collaboration

This repository is intended for development with human contributors and AI coding assistants, including Codex and Grok. Keep credentials and secrets out of version control; use environment variables and repository secrets instead.

## Getting started

Install Python 3.11 or newer and [uv](https://docs.astral.sh/uv/). From the repository root, run:

```sh
uv sync --locked
uv run --frozen venturelab doctor
uv run --frozen venturelab demo
uv run --frozen venturelab history
uv run --frozen venturelab history --stage finance
uv run --frozen pytest -q
```

The demo reports £2,400 in first-year customer benefit under the fictional assumptions, alongside its evidence gap. It writes to `data/venturelab.sqlite`. Running it again reopens the same case. Use `--db PATH` to select a database or `--run-id ID` to create a separate run. The fixture runs entirely on your machine after installation.

For integration, start with the [Astra handoff](BUILD_STATUS.md), [architecture](docs/architecture.md), [API contract](docs/api-contract.md) and [research decisions](docs/research-decisions.md). Use `uv run --frozen venturelab schemas` to print the current JSON schemas.

## Implementation plan

Read the complete [VentureLab implementation plan for Grok](docs/VENTURELAB_IMPLEMENTATION_PLAN.md).
