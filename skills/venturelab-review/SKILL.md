---
name: venturelab-review
description: Challenge citations, units, dates, and arithmetic independently, and stop automatic repair after two rounds.
metadata:
  version: '1.1.0'
  role: independent_reviewer
allowed-tools: read_project_sources review_evidence inspect_artifacts calculate_finance
---

# Review

## Trigger

Run this at the evidence join and again after finance, before publish. The reviewer is not the author of the claim under test. Rerun after a repair on the new version only. Stop automatic repair after two rounds and hand the remainder to a person. Do not rerun review merely to obtain a more confident wording.

## Purpose

Decide whether the cited passage supports the specific statement and scope, whether the arithmetic matches an independent expectation, and whether the commercial recommendation follows. The recommendation is proceed, pivot, validate further, or stop. Agreement from a second model is not that decision.

## Inputs

Start from the immutable target version, not from a draft the reviewer can edit in place.

- Numeric checks: label, actual, expected, tolerance, and unit. Actual and expected are decimal strings.
- Assertions: the statement, provenance (`observed`, `calculated`, `assumed`, or `inferred`), a locator when one is claimed, and the check label for a calculated statement.
- Source passages, access policy, and any saved passage verdict (`supports`, `contradicts`, or `insufficient`). The reviewer identity has to be independent of the author.
- Prior repair round, counted from zero.

The local JSON exercise accepts `target_version`, `checks`, and `assertions`, plus `fixture`. A numeric difference beyond tolerance is a critical finding. Every `observed` or `inferred` assertion is a critical finding, with or without a locator. A calculated assertion without a matching check label is critical. An empty packet is critical. The decision is `repair` or `accept`. It does not read the passage and it does not emit proceed, pivot, validate further, or stop.

## Procedure

1. Read the original passage for each material assertion. Check the denominator, the comparison, the origin, the time, and the place. A plausible citation, a title, or a URL is not support. If the passage supports a different assertion, or an older market year has been relabelled as current, record a scope or date mismatch and do not average the two figures. `scripts/screen.py` is pinned review data and is not executed. The registered gate keeps a repair decision on the task so the graph can schedule the repair transition.
2. Recompute material arithmetic from independent expected inputs. Tolerance for currency display is £0.01 only where the check states that tolerance. A fraction of `20` against an expected `0.20` is a mismatch, not a rounding. Applying a reduction to the whole bill when the assumption used the addressable share is a mismatch. Use `calculate_finance` or the finance module for customer and vendor figures. Do not compare the generator with itself.
3. Treat `accept` as the numeric and structure gate only. It is not a recommendation to proceed. Record proceed, pivot, validate further, or stop only as an explicit reviewer choice, and do not record proceed while critical findings remain. Until that choice is recorded, the commercial recommendation is `insufficient_evidence`. A second model's agreement does not create `support_status: supported`.
4. For each finding record severity, the affected version, how to reproduce it, the responsible role, and the resolution if one exists. After repair rounds 0 and 1, return `repair`. At round 2, stop and return `human_decision` even if findings remain. Do not open a third automatic round.

## Uncertainty and insufficient evidence

Use `insufficient_evidence` when the passage was not read, the locator is missing, the verdict is anything other than a recorded supports or contradicts, or no reviewer choice has been made. A locator with no independent verdict stays unreviewed. Contradictory verdicts are disputed. Do not invent a passage, a tolerance, or a preferred commercial conclusion. The reviewer is not told which recommendation the author prefers.

A local status of `succeeded` means the checks ran. `accept` with only an assumption and matching arithmetic is still not customer proof and not a proceed decision. The worked example is a DEMO/FIXTURE.

## Failure handling

- A non-numeric actual, `NaN`, an unknown provenance, or an unexpected field fails validation. Do not drop the bad check.
- A blocked source stays blocked and cannot be marked supported. A snippet is not the passage.
- This skill may call `review_evidence`, `inspect_artifacts`, and `calculate_finance` when the task grants them. The local exercise calls `read_project_sources` and `review_evidence` and does not browse.
- A stale target version is quarantined. Findings cite the version that was reviewed, not a later replacement.
- Keep `fixture: true` on fictional mismatches. Do not copy fixture findings into a real project as if they were that project's defects.

## Outputs

Assisted results are `issues.json`, an evidence audit, a financial audit, and a recommendation review, using the `Finding` contract where the fields exist. Bind them to the project, run, task, and input-manifest hash.

The local executor returns `target_version`, `checks`, `findings`, `decision`, `review_scope`, and `fixture`. Its findings are a reduced record: severity, reason, and the check or assertion. They are not a complete `Finding`.

## Acceptance

A packet marked reviewed has no unresolved critical correctness finding. Each material assertion has eligible support or an explicit assumption label. Incomplete passage review stays visible. Automatic repair stops after two rounds. `accept` is not proceed.

## Worked example

DEMO/FIXTURE. The target `building-controls-v1` checks first-year benefit actual `2400` against expected `2400`, and one assumption: savings depend on a 20 percent reduction. The local decision is `accept`. That is the numeric gate. It is not a recommendation to proceed, and the 20 percent remains an assumption.

A deck that applies 20 percent to the whole £120,000 bill produces £24,000 against the addressable gross saving of £14,400. Record a critical numeric mismatch on that version and send it to repair. An observed sentence "All sites saved 20 percent" with a page locator is still critical, because the locator was not adjudicated. A second model agreeing with the sentence does not clear it. If the same critical finding is still open at repair round 2, stop for a person. Do not invent the passage the citation points at.
