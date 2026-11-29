# Jev judgments

Jev is TypeSafe's System One model. VentureLab sends it a piece of state and one or more typed questions. It returns calibrated probabilities: a Noul (the probability of yes), a Choice (a distribution over named options), or a Score (a distribution over described levels). It does not write prose, and it does not produce figures.

The shared client lives in `src/venturelab/judgments/`. Jev makes the judgments. Plain code applies an explicit truth table and makes the decision. A judgment log is advisory. It is not a foreign key into claim support, source type, release status, or mastery.

## Switch

`VENTURELAB_JUDGMENTS` defaults to `off`. The `jev` setting requests paid execution, subject to the adapter's cost ceiling below. `demo` answers from the in-process fake transport, labels the row as a fixture, and does not open a network connection. Any other value is rejected.

Live calls send the pinned model `jev-1.14.0`. `VENTURELAB_JEV_MODEL` may only repeat that id. Aliases such as `jev-latest` are not followed. The log stores the model id returned by the API.

The API key is read from `TYPESAFE_API_KEY` in the environment at the moment of a live call. It is not a setting field, not written into the log, and not accepted from a task bundle.

## Data-sending policy — PROVISIONAL

This policy is a proposal. It is pending a decision from Roshan. Do not treat it as approved.

| Material | Proposed default |
| --- | --- |
| Public web pages and public social posts | May be sent |
| Course documents | Ask per document |
| Inventor packs | Not sent |
| Employer data, including JLR material | Not sent |
| Interview notes | Not sent |

TypeSafe does not train on customer requests. Zero data retention is an enterprise feature, so a normal account should be assumed to keep requests under TypeSafe's standard retention terms.

The client enforces the choice in code. `typesafe` is one of the allowed processing destinations on a source, next to `local`, `native_grok`, and `xai_api`. A call is refused, and nothing is sent, unless every record that contributed to the state lists `typesafe` in `permitted_processing`. A mixed batch is refused as a whole. Private invention packs and employer data do not get `typesafe` by default.

The log stores the question id, the question-set pin (`id@version#sha256`), the model id, probabilities, latency, token count, cost, and a SHA-256 of the redacted payload. It does not store the passage, the note, or the learner's words. Email addresses, phone numbers, and key-shaped strings are stripped before the hash is taken.

## Spending caps

Caps use the existing cost ledger, in a separate database file (`VENTURELAB_JUDGMENTS_LEDGER`, default `data/judgments-ledger.sqlite`), so the xAI ledger policy is not replaced. The judgment policy is enabled only for a `jev` call.

| Cap | Default | Override |
| --- | --- | --- |
| Per run | $0.25 | `VENTURELAB_JEV_RUN_BUDGET_USD` |
| Per UTC month | $5 | `VENTURELAB_JEV_MONTH_BUDGET_USD` |

The pinned tariff is $0.042 per million billable input tokens and zero for output. A transport must establish a maximum billable input for a single submission before it can receive a dispatch grant. The ceiling includes provider-added framing. The installed TypeSafe SDK 0.7.6 exposes usage on the response and has no enforced input-token or monetary cap on `SystemOneRequest`. The built-in SDK transport therefore returns `skipped_budget / unbounded_provider_cost` before opening a connection. No environment variable overrides this check. The in-process test transport has a known synthetic maximum. SDK automatic retries are disabled. `VENTURELAB_JEV_MAX_RETRIES` accepts zero.

Each metered operation binds project, run, caller task, entity, question-set pin, model and digest of the redacted state and questions. The default task is scoped to its project and run. A changed entity, input or pin creates a fresh operation subject to the same limits. Admission, the budget reservation and the single dispatch grant commit together in SQLite. A repeat of the same request after completion returns the recorded judgment. Permissions are checked before replay. An in-flight or crashed submission without a receipt returns `dispatch_unresolved`; it retains its reservation and cannot automatically submit again. On upgrade, a matching legacy random-ID submission also blocks repeat dispatch when execution cannot be excluded.

The ledger stores the terminal judgment and its cost disposition in one transaction. The append-only question log is a separate projection with deterministic IDs. Replaying a terminal receipt after a log-write failure repairs the projection without double-counting cost. Missing usage or an unexpected model keeps cost unknown and retains the reservation. Timeout and uncertain remote failures retain both the hold and the concurrency slot for reconciliation against independent provider evidence. An error or skip supplies no judgment to the truth table.

## What the code decides

Question wording is in `questions.py`. Each Choice is sent with a companion Noul that asks whether any option fits, because a Choice always picks something. The claim relation is asked in both option orders; the orders must agree. Thresholds are 0.70 for yes, 0.30 for no, and 0.80 for a Choice's top option. The band between 0.30 and 0.70 is unsettled.

| Decision | What Jev is asked | What code does with the answer |
| --- | --- | --- |
| Research triage | Relevance, source kind, checkability, injection, snippet | Orders capture. A host rule such as `gov.uk` or `doi.org` wins over the suggested source kind. Injection keeps the page out of later model prompts. |
| Claim pre-screen | Supports, contradicts, goes beyond, or says nothing | Orders the review queue only. It cannot set `supported`. Numbers are compared with `Decimal` before the call. |
| Publish | Profit or guarantee wording, a figure without a unit, which pre-parsed metric a sentence states | A unitless figure blocks only when the regex and Jev agree. Site counts, year, and geography are compared in code. A scope mismatch blocks. |
| Discovery lint | Leading, pitching, hypothetical, past behaviour | Returns an advisory keep, warn or reject disposition. The original question remains available for the operator to revise. |
| Signal dedupe | Whether one post repeats another | Asked only for pairs code has shortlisted. Unsure counts as one origin until a person reviews it. |
| Curriculum typing | Document kind and requirement kind | Stores a suggestion. An offer letter is not a rubric. Coverage is a checklist label and cannot confirm alignment. |
| Learning feedback | Understanding and a few misconceptions | Hints for an assessor. It cannot mark mastery. |

`scripts/smoke_jev.py` exercises the configured mode with a fictional sentence. It skips when the opt-in or key is absent. With the stock SDK it reports the blocked live preflight. The test suite verifies receipts, crash recovery and budget checks with no provider credentials or network calls. Use the same dedicated Jev ledger and log paths across workers and restarts.

## Import surface

```python
from venturelab.judgments import JudgmentService

service = JudgmentService()  # off until VENTURELAB_JUDGMENTS=jev
decision = service.research_triage(
    entity_ref="src-1",
    project_id="p",
    run_id="run-1",
    task_objective="Who buys this, and where?",
    passage=passage,
    permissions=(source.permitted_processing,),
    url_host=host,
)
```

`question_manifest()` returns the `id@version#sha256` pin for each static question set. Other entry points on `JudgmentService` are `claim_prescreen`, `publish_sentences`, `discovery_question`, `signal_origin`, `document_kind`, `requirement_kind`, `requirement_coverage`, and `learning_feedback`. The pure functions `decide_*` apply the truth tables to a `JudgmentResult` and are what the tests lock.

## Discovery and publication advice in the project workbench

In **Evidence → Review wording with Jev**, select a source version, passage, review purpose and wording. The workbench executes the discovery or publication skill locally and presents its result alongside the advisory finding. The publication excerpt form has no financial figures. Its local skill can therefore report an evidence gap even when the narrower wording review completes. A blocked publication packet stops before advisor dispatch.

The authenticated endpoint is `POST /api/projects/{project_id}/research/skill-advice`. Supply the ordinary JSON exercise, a source pin and the field to check. A discovery exercise accepts an optional `questions` list for an authored guide. Publication exercise fields available for review are `title`, `recommendation`, `figure_name` and `limitation`. The optional zero-based `index` selects an entry in a list. Example for a stored question:

```json
{
  "skill_id": "venturelab-discovery",
  "exercise": {"segment": "Facilities teams", "observations": [], "questions": ["When did you last pay to resolve this problem?"]},
  "field": "question",
  "index": 0,
  "passage": {"source_id": "SOURCE_ID", "version": 1, "locator": "STORED_LOCATOR"}
}
```

The server resolves the current project and source-version permissions before each advisor request. The selected local output must occur verbatim in the approved passage. Only that excerpt and a fixed field label enter the provider state. Other exercise fields remain local. Off mode returns the local result; demo mode executes a labelled in-process fixture. Live mode requires TypeSafe processing rights, an eligible transport and budget. Fictional exercises must use demo for advice.

The response contains the pinned execution under `skill` and a separate `advice` object with the source, field, status, model, provider decision and cost. A metered response reports the amount attached to the underlying operation. Reopening the same operation may return its original receipt and amount. The ledger deduplicates by project, stable task, source-bound selection and provider request. A missing charge is reported as unknown. The local fixture incurs zero paid charges. Advisory findings do not edit the guide, unblock publication or adjudicate evidence.
