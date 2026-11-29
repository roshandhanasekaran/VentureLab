---
name: venturelab-publish
description: Build a consistent report, financial workbook, pitch deck and script from one versioned, reviewed venture decision packet.
metadata:
  version: '1.1.0'
  role: 'publisher'
allowed-tools: read_project_sources inspect_artifacts render_artifact
---

# Publish

## Inputs

Decision packet version, eligible claims, explicit limitations, model and scenario pins, cited passages, formatting constraints and reviewed findings. Start from the task envelope and pinned project inputs.

Supply each model value in `model_metrics` and its model-defined unit in `model_units`, keyed by the same metric ID. Copy the units from the model version used to generate the values. Carry currency, scale, quantity basis and time period in the unit wherever they apply.

## Procedure

1. Use one decision packet for all outputs. Resolve citations through exact versioned source references. Carry assumptions, units, dates, scenario labels, review and freshness status into the report, slide and script.
2. Generate formula-based workbooks, render reports and decks, and inspect page breaks, chart scales and mobile/readable previews. Recalculate workbook formulas and perturb a material input when the converter is available.
3. Cross-check material figures and references across formats. Hash exact output bytes and record renderer, formula check, layout check and input versions. Mark incomplete checks as pending and keep the artifact in draft.

## Outputs

DOCX, XLSX, PPTX, previews and video script as requested, plus versioned artifact manifests, validation records and download references. Submit a versioned result bound to the original project, run, task and input-manifest hash.

## Acceptance

One source and model version underlies each matching figure across outputs. A workbook can receive formula-verified status only after actual recalculation and changed-input checks pass. When required evidence is missing, return a partial result with the outstanding question.

Match each figure's unit exactly against its model unit. A figure displayed in millions requires a model metric in millions with the corresponding scaled value. A mismatch or a missing entry in a supplied unit map blocks the packet. Older inputs that omit the entire map can produce a draft carrying an unverified unit check and the affected metric IDs.

## Worked example

The fictional vendor's year-one operating result is −£33,300, operating cash movement +£98,700. Label both figures in the slide, report and workbook. A chart that describes the cash increase as profit must return to review.
