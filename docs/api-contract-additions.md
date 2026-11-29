# Proposed API additions for curriculum, documents, and appraisal

This is a proposal for the FastAPI service. The handlers are not mounted. They live in `venturelab.curriculum.backend` and the document store, and they do not change Astra's workflow tables or the dashboard application.

Call them only after the service has checked the project ACL. Errors use `error_code`, `message`, `retryable`, and `resource`. These handlers do not contact the network. Fictional outputs include the literal string `DEMO / FIXTURE` in `demo_label`. A boolean flag is not that label. Public curriculum citations leave `demo_label` null.

## Curriculum configuration

`POST /api/projects/{project_id}/curriculum/baseline` calls `install_public_curriculum`. It creates version 1 from the public EnterpriseTECH page retrieved on 29 November 2026, or returns the current version if one already exists.

The cited page is `https://www.jbs.cam.ac.uk/entrepreneurship/programmes/enterprisetech/schedule/` (plan source S17). The stored quotation is: "Assessments are a commercial feasibility report, a video infomercial as well as your pitch and pitch deck." Theme titles are the public lecture titles. Workflow ids are VentureLab skills. Alignment is `provisional` for those themes and `unmapped` for supplemental finance. Word, page, slide, and duration limits are null. Programme dates are stored as programme dates, not assignment deadlines. Nothing in this response is a university endorsement or a private project pack.

`GET /api/projects/{project_id}/curriculum?version=` calls `read_curriculum`. An unknown version returns `not_found`.

`POST /api/projects/{project_id}/curriculum/requirements` calls `add_requirement` with `expected_version`. The body is a supplied requirement:

| Field | Rule |
| --- | --- |
| `basis` | `cohort` or `practice` |
| `source_id`, `locator` | Required. A number without a source is rejected. |
| `page`, `word_limit`, `page_limit`, `slide_limit`, `duration_seconds` | Positive integer or null. Null means the source did not state that number. |
| `permitted_processing` | One or more of `local`, `native_grok`, `xai_api` |
| `alignment_status` | `confirmed` only for a cohort source with a locator. Practice stays `provisional`. |
| `workflow_id` | An installed skill id |

A stale `expected_version` returns `version_conflict` and does not write. Two cohort sources with different numbers for the same deliverable return `constraint_conflict` when the new row asks to be confirmed. A provisional copy of that disagreement is stored only when the caller asks for `provisional`, and the conflict is listed on the new version. Version 1 remains readable.

## Documents and retrieval

`POST /api/projects/{project_id}/documents` calls `upload_document`. The bytes are the body; the JSON fields are `media_type`, `category`, `fictional`, `permitted_processing`, and optional `filename` and `document_id`. `fictional` is required. Categories are `course_requirements`, `academic_methods`, `project_inventor`, `external_intelligence`, and `working_assumptions`.

The filename is metadata. The store hashes the bytes and keeps earlier versions. Text, Markdown, and CSV chunks keep page, heading, and table-cell locators. PDF reading uses Docling when it is installed, then pypdf, then the limited FlateDecode reader. This process does not download either library or its models. pypdf text does not recover tables. Docling markdown keeps a table only when Docling emits one. An encrypted or unreadable PDF is stored with `extraction_status=unsupported` and no invented text. Inflated PDF bytes stop at 128 streams or 8MB.

`POST /api/projects/{project_id}/retrieval/query` calls `query_documents`. The body has `query`, `destination`, and optional `k`, `category`, `document_id`, and `version`. Allowed hits include text. Withheld hits include the locator and category and omit the text. The default version is the latest. Another project's chunks are not returned.

`POST /api/projects/{project_id}/retrieval/evaluate` calls `evaluate_retrieval`. It loads a small fictional corpus, including one short public assessment quotation, and scores the answerable questions with `score_retrieval`. The installation amount in that corpus is the fictional section 16 fixture, labelled in the chunk. A remote destination that lacks a grant is reported as withheld and is not scored as a hit.

## Learning, experiments, and funding

`GET /api/projects/{project_id}/learning/{concept_id}` calls `read_lesson`. The parts are, in order: method, evidence, calculation, main uncertainty, defend prompt. Supplemental finance calculates the fictional Predictive Building Controls customer case through `customer_value` and labels it fictional. Other concepts have no calculation. Team dynamics returns an empty responsibility list when no team pack exists.

`POST /api/projects/{project_id}/learning/{concept_id}/explanation` stores the learner's text and does not grant mastery.

`POST /api/projects/{project_id}/learning/{concept_id}/artifacts` records a report, deck, video, workbook, or script. `mastery_status` does not change. `mastered_by_artifact` is false.

`POST /api/projects/{project_id}/learning/{concept_id}/assessment` is the only mastery write. The body is `mastered` and `rationale`. An `actor` field in the body is ignored. The assessor id comes from server-side `AssessmentConfig`. Who may assess is Roshan's decision and stays configurable. Ids containing "automated" or "report" are refused. Mastery also requires a recorded learner explanation; a report pipeline cannot set it.

`POST /api/projects/{project_id}/experiments` opens an experiment. `fictional` is required. `POST /api/projects/{project_id}/experiments/{experiment_id}/outcomes` records `evidence_kind` of `interview`, `social`, `simulated`, or `paid_pilot`. An interview or paid pilot needs `reference_id`. Social and simulated outcomes are not primary. `refutes: true` is not counted as support. `GET /api/projects/{project_id}/experiments` returns the counts.

`POST /api/projects/{project_id}/funding/scenarios` runs the funding procedure for a default cash path and a separate scenario path. The default path includes dated receipts from the service's trusted ledger for the assigned project. Supply `schedule_start` as the first day of month one. Use `milestones[].receipt_refs` containing `evidence_id` and `version`, or nominate a received candidate by `source_id` and `version`. The service takes amounts, currency and actual dates from the ledger. It counts each payment once in its actual period. Unsupported amounts stay in `unverified_committed`; `evidence_outcome` and `issues` explain gaps. `scenario_path` includes explicit scenario receipts. Opening cash, verified receipts and hypothetical receipts remain separately visible. [Receipt-ledger example](finance-reference-cases.md#reconcile-a-dated-funding-receipt-locally)

## Appraisal

`POST /api/projects/{project_id}/finance/appraisal` calls `appraise`. It does not read the operating forecast.

`method: dcf` requires `currency`, `period` (`year` or `month`), `discount_rate_per_period`, `cash_flow_basis` (`equity` or `firm`), `time_zero_investment`, `period_end_cash_flows`, and `terminal`. The rate matches the period and is not divided by twelve. Terminal `kind` is `none`, `explicit`, or `gordon`. Gordon requires `next_cash_flow` and `growth_rate_per_period`, and the growth rate must be below the discount rate. `minor_unit` rounds each present value half-up. The response always includes `npv_exact` and, when `minor_unit` is set, `npv_rounded`. `npv` matches the rounded value when rounding was requested and the exact value otherwise. Decimal inputs are strings.

`method: irr` uses the same investment and period-end flows. `status` is `unique`, `ambiguous`, `no_sign_change`, or `no_root_in_range`. More than one sign change is `ambiguous`. `candidates_may_be_incomplete` is true when the search found fewer roots than sign changes, including a close pair such as 11 percent and 13 percent that falls between grid points. A missing root is not returned as infinity. Use a rate only when `status` is `unique` and the candidate list is complete.

The hand references covered by tests are: three annual inflows of 500 discounted at 10 percent against an investment of 1000, which is 243.43 when rounded to a penny; a Gordon terminal of 1275 from a supplied next cash flow of 102, a 10 percent discount rate, and 2 percent growth; and an IRR of the quadratic root for inflows 600 and 600 on an investment of 1000. Two sign changes at rates 0 and 1 stay ambiguous.

`venturelab.curriculum.http_app.create_app` mounts these handlers for tests. It is not the dashboard FastAPI service.

## Review constraints

- A committed receipt that matches only a candidate or applied programme is rejected. A received programme is included in committed cash and is not reported as excluded.
- `committed_capital_to_maintain_buffer` is the committed-only figure. `scenario_capital_to_maintain_buffer` includes scenario receipts.
- Conflicting cohort limits, including names that differ only by case, stay provisional and remain on later versions.
- Text with NUL bytes or a PDF header is rejected. Search tokens are quoted. Chunk counts are capped and writes are batched.
- PDF inflation stays within the byte and object caps, and object headers are scanned linearly.
- IRR returns close roots such as 11 percent and 13 percent. No real root is `no_root`, which is separate from an incomplete ambiguous search. A discount rate above 1 is rejected. A Gordon terminal needs a positive discount rate.

## Open questions

1. The private project pack is still absent. Which file should become the cohort source for word, page, slide, and video limits?
2. Should supplemental finance stay `unmapped`, given that the public page mentions financial literacy but not this formula?
3. Resolved on this branch: this learning model wins. Mastery requires a recorded learner attempt, the assessor comes from server-side config, and producing a report does not mark a topic mastered. Who may assess remains Roshan's setting. Automated and report actors are refused.
4. pypdf and Docling are not dependencies of the core package. Should the Lead add them before PDF table extraction is promised?
5. DCF and IRR are not wired to the vendor forecast. Which cash-flow definition should include tax, debt, capital expenditure, and the terminal value?
6. A committed programme still stays out of cash until a milestone receipt is entered. Is that the rule when an award has no payment date?
7. Who may grant `native_grok` or `xai_api` processing for the project pack? The public baseline grants `local` only.
8. Cohort 19 and 20 dates on the public page are programme dates. Are assignment deadlines only in the pack?
