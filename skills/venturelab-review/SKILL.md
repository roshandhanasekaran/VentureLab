---
name: venturelab-review
description: Independently challenge citation scope, finance, artifact versions and the commercial decision using pinned evidence and explicit findings.
metadata:
  version: '1.0.0'
  role: 'independent_reviewer'
allowed-tools: read_project_sources review_evidence inspect_artifacts calculate_finance
---

# Review

## Inputs

Frozen decision packet, source passages and access policies, assumptions, model outputs, artifact versions, reports of prior repairs and open findings. Start from the task envelope and pinned project inputs.

## Procedure

1. Read the original passage for each material assertion. Check the specific denominator, comparison, origin, time and location. Seek counterevidence and record uncertainty explicitly.
2. Recompute material arithmetic from independent expected inputs. Trace each report and slide figure back to the same model version, including costs and timing. Check that the recommended decision follows from the evidence and identified alternatives.
3. Record severity, affected version, reproduction, repair owner and acceptance check. After two unsuccessful repair rounds surface unresolved questions for human decision.

## Outputs

issues.json, evidence and numerical audits, disposition and a recommendation to proceed, pivot, validate further or stop. Submit a versioned result bound to the original project, run, task and input-manifest hash.

## Acceptance

A reviewed artifact has no unresolved critical correctness finding, and each material assertion has eligible support or a clear assumption label. Keep incomplete checks visible. When required evidence is missing, return a partial result with the outstanding question.

## Worked example

A deck applies a 20% saving to £120,000 while the source assumption applies only to 60% of the bill. Record the affected slide and model pins, reproduce £24,000 against £14,400, then require the rebuilt deck to match its pinned model.
