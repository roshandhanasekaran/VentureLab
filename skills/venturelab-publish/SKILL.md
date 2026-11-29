---
name: venturelab-publish
description: Produce the report, workbook, pitch, and script from one reviewed decision packet, and block publication when a figure or a critical finding does not match.
metadata:
  version: '1.1.0'
  role: 'publisher'
allowed-tools: read_project_sources inspect_artifacts render_artifact
---

# Publish

## Trigger

Run this only after independent review of the same model version. A critical finding, a stale assumption, or a missing limitation blocks the packet. Pitch and video-script preparation are part of this skill, not a separate agent. Rerun when the packet version changes. Do not rerun it to add a new market claim.

## Purpose

Turn one eligible decision packet into the commercial report, the workbook summary, the pitch deck, and the video script, all showing the same figures, units, dates, and limitations. Formatting does not create research.

## Inputs

Start from the task envelope and one versioned decision packet.

- Eligible claims, explicit limitations, the model and scenario pins, and cited source ids.
- Each figure: metric id, name, value, unit, and model version. The value has to equal the same metric on that model version.
- Critical findings still open. Any one blocks publication.
- The recommendation, which must already be one of proceed, pivot, validate further, or stop, or an explicit statement that the recommendation is not yet made.
- Render constraints: report, deck, workbook, and script. Office rendering and PDF preview happen in the product renderer, not in this local exercise.

The local JSON exercise accepts `title`, `model_version`, `figures`, `model_metrics`, `model_units`, `critical_findings`, `limitations`, `recommendation`, and `fixture`. It returns `blocked` and a null packet when a figure's version or value disagrees, when any critical finding is listed, or when a supplied unit map disagrees with a figure. Otherwise it returns `draft`. It does not write DOCX, XLSX, PPTX, or PDF files.

Supply each model value in `model_metrics` and its model-defined unit in `model_units`, keyed by the same metric ID. Copy the units from the model version used to generate the values. Carry currency, scale, quantity basis, and time period in the unit wherever they apply. A figure in millions needs a model metric in millions and the scaled value, not the unscaled number with a caption. Omitting `model_units` entirely leaves `unit_check` unverified and can still draft. Supplying the map and then missing one metric id blocks the packet.

## Procedure

1. Use one decision packet for the report, the workbook summary, the deck, and the script. Resolve citations through source ids and versions. Carry assumptions, units, dates, scenario labels, review status, and freshness into every format. A pitch states the problem, the evidence, the ask, and the limitations. It does not add a statistic that is not in the packet.
2. Generate formula workbooks and render documents only through the artifact workflow. Inspect page breaks, chart scales, and readable previews. Recalculate formulas and change one input when the converter is available. If the converter is absent, leave formula and layout validation as `not_run` and keep the artifact in draft. Do not mark a skipped check as passed. `scripts/screen.py` is pinned review data and is not executed. The registered gate blocks an operating-profit claim beside a negative operating result, including when the caption also mentions an earlier loss. A positive gross profit beside that operating loss stays a draft and is sent for review with the metric named. Ambiguous profit wording is a review question, not a passed claim.
3. Cross-check every material figure and reference across the report, the deck, the workbook, and the script. A deck number that differs from the model version blocks the packet. A chart that describes a cash increase as profit, surplus, or being in the black, while the operating result is negative, goes back to review. Hash the output bytes and record the renderer, the formula check, the layout check, and the input versions.
4. Label fixture packets DEMO or FIXTURE on the document, not only in a side note. A draft packet is not a reviewed artifact. The local status `draft` means the pins agreed. It is not a file and it is not approval to send the deck.

## Uncertainty and insufficient evidence

Use `insufficient_evidence` when the packet has no material figure, no limitation, or no recommendation, even if the local status is `draft`. Use `blocked` when versions disagree, a figure differs from its metric, a supplied unit does not match, or a critical finding is open. Do not invent a chart value to fill a layout. Claims in the packet keep the support status review gave them. This skill does not upgrade `unreviewed` to `supported`.

A local task status of `partial` is the blocked exercise. A local task status of `succeeded` with output `draft` is still not a published document.

## Failure handling

- A missing metric id, a non-decimal value, or an unexpected field fails validation. Do not drop the figure.
- The product renderer, not this exercise, verifies the Office files. Until those files exist, do not report them as generated.
- This skill may call `inspect_artifacts` and `render_artifact` when the task grants them. The local exercise calls `read_project_sources` and `render_artifact` and does not browse or send the deck to anyone.
- A stale model hash is quarantined. Do not publish a packet that mixes two model versions.
- Keep `fixture: true` on the fictional packet. The worked example is a DEMO/FIXTURE.

## Outputs

Assisted results are the requested DOCX, XLSX, PPTX, PDF previews, and video script, plus versioned artifact manifests, validation records, and download references. Bind them to the project, run, task, and input-manifest hash. Artifact review status stays `draft` until the checks that were actually run have passed.

The local executor returns `status` (`blocked` or `draft`), `unit_check`, `blocking_issues`, `decision_packet`, and `fixture`. A draft packet repeats `unit_check`. Its status is `verified`, `unverified`, or `mismatch`.

## Acceptance

One model version underlies each matching figure. Critical findings block the packet. A workbook is formula-verified only after recalculation and a changed-input check. A cash increase is not labelled profit, surplus, or in the black when the operating result is negative. Fixture documents are marked DEMO or FIXTURE. No new research claim appears in a heading, a chart, or a speaker note.

Match each figure's unit exactly against its model unit. A figure displayed in millions requires a model metric in millions with the corresponding scaled value. A mismatch or a missing entry in a supplied unit map blocks the packet. Older inputs that omit the entire map can produce a draft carrying an unverified unit check and the affected metric IDs.

## Worked example

DEMO/FIXTURE. Title "Predictive Building Controls", model `building-controls-v1`, metric `customer_year_one_net` value `2400` GBP. Limitations state that the inputs are fictional and that deployment performance still has to be measured. Recommendation: validate through a metered pilot. The local status is `draft`, which is not an Office file and not a decision to proceed.

The vendor fixture's year-one operating result is −£33,300 and the operating cash movement is +£98,700. Both figures, if used, must appear with those signs. A chart title that calls the cash increase profit is blocked and returns to review. Changing the figure to `24000`, or pointing it at model version `old`, blocks the packet and clears `decision_packet`. A critical finding does the same even when the number still matches.
