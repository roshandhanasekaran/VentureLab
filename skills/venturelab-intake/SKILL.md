---
name: venturelab-intake
description: Map a supplied venture brief and permitted course materials into sourced requirements, and stop when a hard constraint has no source.
metadata:
  version: '1.1.0'
  role: director
allowed-tools: read_project_sources
---

# Intake

## Trigger

Run this when a project is opened and again when the brief, the permitted source set, or the requirements version changes. Downstream market, technical, signal, and finance work waits until this map exists. Do not rerun it only because a later number changed.

## Purpose

State the decision, the invention as described by the inventor, the audience, the geography, the reporting currency, and the deadline. Separate a confirmed marking rule from a public programme description, a practice exercise, and an offer letter.

## Inputs

Start from the task envelope and the pinned project inputs. Use contract records rather than a fresh shape.

- `Project`: id, name, objective, geography, reporting currency, source policy, requirements version, created and updated times.
- `Source` and `SourceChunk`: source id, version, title, publisher, publication and retrieval dates, content hash, access status, permitted processing, and the page, section, or table locator.
- Each candidate constraint: deliverable, applicability (`cohort`, `public_programme`, or `practice`), source, locator, word limit or null, and document kind when it is known.

Missing private course materials are a gap. Null means unknown. Do not guess a word limit, weighting, deadline, or assessment rule.

The local JSON exercise accepts `project`, `objective`, `geography`, and `requirements` with `deliverable`, `applicability`, `source`, `locator`, and `word_limit`, plus `fixture`. It rejects unexpected fields. It has no document-kind field, so apply the offer-letter rule before treating its alignment as final.

## Procedure

1. Read the source manifest before writing the brief. Record the decision, audience, inventor's description of the invention, geography, reporting currency, deadline, and the comparison baseline. Name the missing fact that would change the decision.
2. For each hard requirement, keep the document version, whether it applies to this cohort, and the exact locator. A confirmed cohort rule needs both a source and a locator. Unknown limits stay null.
3. A public programme page, including a published Cambridge EnterpriseTECH schedule, is provisional context. It does not confirm a marking rubric and it is not university endorsement. A public word limit does not override or numerically conflict with a cohort rule, and it is not copied into the confirmed limit.
4. An offer letter, brochure, or supplier page shows that an offer or description exists. It does not set a word limit, weighting, or required exhibit. Do not code it as `applicability: cohort`. If it arrives coded that way, the marking rule stays unconfirmed.
5. If two applicable cohort sources give different limits for the same deliverable, set alignment to `conflict`, set the limit to null, and ask the owner to choose. Do not average the limits or keep the more convenient one.
6. Map each requirement to a workflow and a learning output. Use `confirmed` only for one consistent cohort source with a locator, `provisional` for public or practice context, `conflict` when applicable cohort sources disagree, and `unmapped` when no workflow fits. The local executor returns `confirmed`, `provisional`, and `conflict` only. When the right label is `unmapped`, put that in the inventor questions rather than claiming the executor returned it.
7. A requirement the user explicitly selects as practice stays `practice`. It can guide a preparation exercise. It does not become a cohort rule.
8. Ask the inventor for the smallest evidence that closes the remaining high-impact gaps. Do not copy secrets, credentials, personal contact details, or unnecessary private source text into the result.

## Uncertainty and insufficient evidence

Use outcome `insufficient_evidence` when no hard requirement is confirmed, when any hard requirement lacks a source or an explicit practice basis, or when the document could not be read. The fixture that only cites a public programme page is provisional and is insufficient evidence of a marking rule.

A local task status of `succeeded` means the supplied JSON parsed and the exercise ran. It does not mean the curriculum is confirmed. Leave `support_status` as `unreviewed` until a reviewer checks the passage. Use provenance `observed` only for a constraint copied from a passage that was actually read. Do not invent an official Cambridge requirement.

## Failure handling

- A validation error or an unexpected field fails the local run. Do not fill the missing value and retry.
- Blocked, missing, or unreadable documents stay missing. Record the access gap and continue with the permitted sources.
- Conflicting cohort instructions wait for an owner decision.
- This skill's grant is `read_project_sources` only. The local handler reads the supplied JSON and does not open the network. Searching the web is outside the grant.
- A result whose input manifest hash does not match the assigned task is quarantined by the core import rule. Do not relabel a stale brief as the current requirements version.
- Keep `fixture: true` on fictional inputs, including the worked example. Set it false or omit it only for real project records. Sample data in this file is a DEMO/FIXTURE.

## Outputs

Assisted results are `project_brief.json`, `curriculum_map.json`, `requirements.json`, inventor questions, the source policy, and the requirements version. Bind them to the project, run, task, and input-manifest hash.

The local executor returns `project`, `objective`, `geography`, `curriculum_map` (`deliverable`, `alignment`, `word_limit`, `sources`), `clarification_needed`, and `fixture`. It does not write those files and it does not return currency, deadline, or document kind. `scripts/screen.py` is pinned review data and is not executed. The registered gate names `ready`, `conflict`, or `insufficient_evidence` for the offer-letter check.

## Acceptance

Every hard requirement has an applicable primary passage or an explicit user-selected practice basis. Unknown limits remain null. An offer letter is not a rubric. A public page is not a confirmed constraint. Reopening the project uses the same pinned procedure. When evidence is missing, the outcome is `insufficient_evidence` and the outstanding question is named.

## Worked example

DEMO/FIXTURE. The fictional Predictive Building Controls brief targets UK commercial sites and reports in GBP. A public programme page mentions a report and gives no word limit. Record a provisional report row with a null limit and outcome `insufficient_evidence` for the marking rule. Do not invent a 2,000-word limit. If two later cohort pages, still inside this fixture, state 1,500 and 1,800 words for the same report, record `conflict`, a null limit, and an owner question. Those numbers are contradictory fixture inputs, not Cambridge rules.
