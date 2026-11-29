# Jev judgments

Jev is TypeSafe's System One model. VentureLab sends it a piece of state and one or more typed questions. It returns calibrated probabilities: a Noul (the probability of yes), a Choice (a distribution over named options), or a Score (a distribution over described levels). It does not write prose, and it does not produce figures.

The shared client lives in `src/venturelab/judgments/`. Jev makes the judgments. Plain code applies an explicit truth table and makes the decision. A judgment log is advisory. It is not a foreign key into claim support, source type, release status, or mastery.

## Switch

`VENTURELAB_JUDGMENTS` defaults to `off`. The only value that places a live call is `jev`. `demo` answers from the in-process fake transport, labels the row as a fixture, and does not open a network connection. Any other value is rejected.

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

The published price used for the reservation is $0.042 per million input tokens. Output tokens are free. The reservation is `(UTF-8 bytes ÷ 3) × $0.042 / 1,000,000 × (1 + retries)`, rounded up to the ledger's tick. After a response, the ledger is reconciled to `usage.input_tokens`. A missing token count stays `unknown_cost` and keeps the reservation. A call that is refused before dispatch is not charged.

A failed call, a timeout, a missing key, a missing permission, or an exhausted budget is an error or a skip. Truth tables treat that row like Jev being off. They never read it as a no.

## What the code decides

Question wording is in `questions.py`. Each Choice is sent with a companion Noul that asks whether any option fits, because a Choice always picks something. The claim relation is asked in both option orders; the orders must agree. Thresholds are 0.70 for yes, 0.30 for no, and 0.80 for a Choice's top option. The band between 0.30 and 0.70 is unsettled.

| Decision | What Jev is asked | What code does with the answer |
| --- | --- | --- |
| Research triage | Relevance, source kind, checkability, injection, snippet | Orders capture. A host rule such as `gov.uk` or `doi.org` wins over the suggested source kind. Injection keeps the page out of later model prompts. |
| Claim pre-screen | Supports, contradicts, goes beyond, or says nothing | Orders the review queue only. It cannot set `supported`. Numbers are compared with `Decimal` before the call. |
| Publish | Profit or guarantee wording, a figure without a unit, which pre-parsed metric a sentence states | A unitless figure blocks only when the regex and Jev agree. Site counts, year, and geography are compared in code. A scope mismatch blocks. |
| Discovery lint | Leading, pitching, hypothetical, past behaviour | Rejects a question from the guide or warns. Jev does not rewrite it. |
| Signal dedupe | Whether one post repeats another | Asked only for pairs code has shortlisted. Unsure counts as one origin until a person reviews it. |
| Curriculum typing | Document kind and requirement kind | Stores a suggestion. An offer letter is not a rubric. Coverage is a checklist label and cannot confirm alignment. |
| Learning feedback | Understanding and a few misconceptions | Hints for an assessor. It cannot mark mastery. |

`scripts/smoke_jev.py` makes one live call on a fictional sentence. It requires both `VENTURELAB_JUDGMENTS=jev` and `TYPESAFE_API_KEY`. With either absent it prints `SKIP`. It uses the configured persistent ledger and log. Run it with the same database paths as the application so both share budget history. A live response reporting a different model records the token count, discards the answers and retains the reservation until the actual price is known. The test suite uses `FakeJevTransport` and does not need a key or the network.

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
