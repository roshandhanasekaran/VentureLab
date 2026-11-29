# Local workbench read performance

A synthetic portfolio of 1,000 projects contained 12,000 claims and 1,000 permission-scoped text documents, each with an indexed chunk. One project held 60 canonical runs and 720 tasks, plus one completed financial calculation with nine generated artifacts. Twenty workflows were admitted, twenty paused and twenty cancelled. The latest 50 populated the history response. A selective search returned one project, twelve claims and one source.

The following measurements include the round trip and complete response body over authenticated loopback HTTP to one Uvicorn process. One persistent client requested each endpoint in turn. Three warm-up rounds preceded 40 measured rounds per endpoint. The median and nearest-rank p95 exclude client-side JSON parsing. Every response was parsed and checked for the expected records after timing.

| Request | Median | p95 | Response bytes |
| --- | ---: | ---: | ---: |
| Projects, first 50 | 9.19 ms | 39.81 ms | 21,766 |
| Projects, next 50 using the returned cursor | 10.06 ms | 38.43 ms | 21,766 |
| Search, selective match | 33.02 ms | 132.04 ms | 3,439 |
| Search, no match | 23.90 ms | 85.85 ms | 74 |
| Project history, 50 runs | 94.25 ms | 395.14 ms | 557,156 |
| Finance workspace, project and artifact metadata | 31.02 ms | 137.86 ms | 17,098 |
| Saved 12-month model, authenticated JSON download | 6.44 ms | 26.03 ms | 10,451 |

The shared Linux 6.18.57 x86-64 test host used Python 3.12.14, SQLite 3.53.1 and an Intel Xeon Platinum 8573C with a four-core cgroup quota and 16 GiB memory limit. Other build and test processes were active. The server process finished at 182.7 MiB RSS, also its observed process high-water mark. SQLite pages occupied 8.36 MiB. The entire temporary data directory, including the WAL and artifacts, occupied 12.70 MiB. Server memory excludes the client and temporary Office converter processes.

History returned the largest payload and had the slowest p95. It included task lists and canonical snapshots for 50 runs. These single-client warm-read figures characterize a local installation. They do not measure cold startup, concurrent writers, remote network delay or browser rendering.

## Reproduce

Run from the repository root on Linux with the locked environment. Install LibreOffice Calc, Writer and Impress to reproduce the nine-artifact dataset. The script creates temporary database and file storage, starts an authenticated loopback server with paid APIs and the background worker disabled, verifies every response, writes JSON measurements to stdout and removes the temporary directory.

```sh
uv run --frozen python scripts/measure_workbench.py
```

The separate fictional-case acceptance test recalculated 85 baseline workbook values and 85 values after three input changes. Its report and deck rendered to one and four pages. The independent expected case gives £2,400 customer net benefit in year one, a £33,300 vendor operating loss and £98,700 positive operating cash movement. See [Office export checks](office-exports.md).
