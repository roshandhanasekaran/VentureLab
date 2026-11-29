# VentureLab skills

The local package ships twelve operational procedures, version 1.1.0. Each portable file defines a trigger, a role, inputs, a procedure, an insufficient-evidence outcome, failure handling, an acceptance gate, and a DEMO/FIXTURE example. The local runner uses supplied records and deterministic Python exercises. Its result describes the checks actually performed. The complete procedure can also guide a human-assisted research task that needs source inspection or independent judgment. Scripts under `skills/<id>/scripts/` are pinned as review data and copied into the handoff bundle. The pin hashes each relative path with that file's content digest, so renaming a script changes the pin. The executor does not run the scripts. `run_task_skill` calls the registered evidence gate in `skill_tools/gates.py` and refuses a pin that is not the catalog installed with that gate. The gate version and implementation pin are stored on the graph policy and checked on recovery. The pin covers the gate module and the helper modules it calls. A completed fixture from an older release still reopens read-only. A native success summary without supporting records does not attest that the gate passed. See [SKILLS_REVIEW.md](SKILLS_REVIEW.md).

## Inspect and run

From a locked checkout, use the CLI to list installed version/hash pins, inspect the procedure and example JSON, then execute the example.

```sh
uv sync --locked
uv run --frozen venturelab skills list
uv run --frozen venturelab skills show venturelab-market-sizing
uv run --frozen venturelab skills run venturelab-market-sizing --example
```

For your own input, save a UTF-8 JSON object with the same shape as the selected skill's `example_input`. Change `"fixture": true` to `"fixture": false` or omit the field when supplying actual records. Retain `true` for fictional cases. The flag identifies the provenance of the input regardless of whether it came from a file or the built-in example. A local run on supplied non-fixture inputs reports zero provider charges and a billing kind of `local`. Decimal amounts and fractions use decimal strings. Copy the full `content_hash` from `skills list` or `skills show` when you need to enforce the reviewed procedure. Replace both placeholders below with your input path and the observed SHA-256 digest.

```sh
uv run --frozen venturelab skills run venturelab-market-sizing \
  --input /path/to/market-case.json --expected-hash REPLACE_WITH_REVIEWED_SHA256
```

The `--example` and `--input` forms select the fictional case and your supplied data respectively. For small exploratory runs you may omit `--expected-hash`. Preserve the project, task, input versions and procedure hash when storing results in a run.

The finance skill accepts `"currency": "GBP"`, `"USD"` or `"EUR"`. Omitting the field selects GBP for compatibility with the Predictive Building Controls example. Supply the customer inputs, vendor inputs and scenarios in one currency. Setting the code labels the monetary amounts and performs no exchange-rate conversion. Savings depend on the supplied addressable share, reduction and billing terms. The output records spreadsheet recalculation separately.

To compare real published product figures with VentureLab's calculations, run `uv run --frozen venturelab benchmarks`. Each case invokes the registered review procedure on its comparison inputs. Review can check arithmetic and flag missing support. The evaluation retains unknown payouts, gives forecast errors their original time basis, and links to public records for factual verification. [Product findings](product-benchmarks.md)

`venturelab graph-demo` uses the `commercial-v1` profile to run all twelve procedures with a durable graph cursor and persisted local outputs. It pins the full catalog, including each procedure's ID, role, version and content hash, in the business database before claiming work. Independent research tasks execute concurrently in the local fixture. The downstream stages read their committed inputs and a repair can retain completed research. See the [graph procedure and restart instructions](operations.md).

## Catalog

| Skill file | Operational owner | Example inputs | Completion check for the full procedure |
| --- | --- | --- | --- |
| [venturelab-intake](../skills/venturelab-intake/SKILL.md) | Director | Project purpose, geography and two versions of a course requirement | Source each confirmed constraint. Treat a public page or offer letter as insufficient evidence of a marking rule. Report conflicts and preserve unknown limits as null. |
| [venturelab-feasibility](../skills/venturelab-feasibility/SKILL.md) | Evidence Analyst | Claimed mechanism, laboratory or deployment results, baseline and measurement | Keep simulation and laboratory results distinct from deployment. Leave readiness unassigned when the evidence does not support a level. |
| [venturelab-market-sizing](../skills/venturelab-market-sizing/SKILL.md) | Evidence Analyst | Buying unit, sites, price, sales capacity, conversion and install capacity | Build TAM, SAM, and SOM bottom-up from one scope. Name the capacity bottleneck and refuse a percentage of a headline market. |
| [venturelab-signals](../skills/venturelab-signals/SKILL.md) | Evidence Analyst | Original post IDs, links, themes, classifications and upstream origins | Count one syndicated announcement once. Keep grants, total cost, membership, and buying intent apart, and leave blocked sources blocked. |
| [venturelab-discovery](../skills/venturelab-discovery/SKILL.md) | Commercial Analyst | Buyer and user roles, notes, reference IDs and type of observation | Distinguish an interview, a hypothetical persona, and a paid pilot. Ask past-behaviour questions and do not send outreach. |
| [venturelab-ip](../skills/venturelab-ip/SKILL.md) | Evidence Analyst | Patent family, jurisdiction, reported status, source and owner | Separate application, grant, ownership, and freedom to operate. A UK or EPO record is a screen, not legal clearance. |
| [venturelab-strategy](../skills/venturelab-strategy/SKILL.md) | Commercial Analyst | Channels, qualified buyers, conversion, rollout caps, sales cycle and horizon | Rank routes on capacity and procurement time. Keep the choice assumption-only until competitor and workaround evidence is attached. |
| [venturelab-finance](../skills/venturelab-finance/SKILL.md) | Financial Analyst | Price, addressable spend, saving, cohorts, renewals and billing terms | Reconcile the golden customer and vendor cases, including month 13. Keep `no_payback`, unpaid workbook checks, and operating losses explicit. |
| [venturelab-funding](../skills/venturelab-funding/SKILL.md) | Financial Analyst | Opening cash, dated milestone costs and committed receipts | Reconcile the cash need with the schedule. Keep Innovate UK, SEIS, EIS, and R&D relief as sourced candidates, not assumed awards. |
| [venturelab-review](../skills/venturelab-review/SKILL.md) | Independent Reviewer | Versioned target, independent expected numbers and source-linked assertions | Record numeric and scope mismatches. A locator or a second model is not support, and automatic repair stops after two rounds. |
| [venturelab-publish](../skills/venturelab-publish/SKILL.md) | Publisher | Model version, figures, limitations, recommendation and critical findings | Publish the report, workbook, pitch, and script from one packet. Block mismatched figures, and do not treat a local draft as a rendered file. |
| [venturelab-learning](../skills/venturelab-learning/SKILL.md) | Director | A benefit/cost scenario, the learner's explanation and review evidence | Record the learner's reasoning separately from generated documents. Completing a document does not mark the concept mastered. |

## Change a procedure

1. Edit its `skills/<id>/SKILL.md`. Keep the directory and front-matter `name` identical. Set `metadata.version` to the new semantic version, retain the agreed role, and update the worked example and acceptance criteria together.
2. Keep `allowed-tools` to the relevant registered tool names. A task can grant a subset. The registry intersects the skill ceiling with trusted host policy and the task envelope. A callable handler must also be present. Scope or role changes require corresponding registry, worker and test changes.
3. Update the matching input parser, deterministic exercise and its accepted/rejected examples when the procedure's contract changes. Run `uv run --frozen pytest -q tests/test_skill_runtime.py`, the relevant domain tests, and the CLI example. Build the wheel and repeat the list/show/run checks in a clean installation so the packaged file is verified.
4. Capture the new pin from the installed catalog. SHA-256 covers the exact UTF-8 file bytes, including metadata and line endings. The registry rejects a mismatch even if the version string was accidentally reused. Record the new pin for newly admitted work. Resume historical work with its exact saved procedure or explicitly start a new versioned run.

To introduce a thirteenth skill, revise the closed catalog and role ownership intentionally, add a validated executor and explicit tool grants, and extend the distribution and acceptance checks. Local discovery validates the complete installed set.

## Native Grok registration

An assisted run can use the portable instructions and an authorised task bundle. Resolve the product and signed-in account capabilities first. If native skill registration is supported, save the reviewed procedure using that host's documented mechanism, record its version and hash alongside the host's identifier, then try a fictional handoff and inspect the returned identity and result. If the host supports only manual transfer, attach the instructions to the assigned task and return the result by manual import. Native account access, tools and billing limits require their own verification.

The service performing dispatch restricts source egress, resolves trusted grant limits and validates each task result against its project, run, task and input hash. Host registration and source-processing permission are separate records. See the [API handoff](api-contract.md) and [research decisions](research-decisions.md).
