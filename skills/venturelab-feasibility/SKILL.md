---
name: venturelab-feasibility
description: Assess technical feasibility and readiness from measured performance, deployment conditions and traceable supporting evidence.
metadata:
  version: '1.0.0'
  role: 'evidence_analyst'
allowed-tools: read_project_sources search_public_web open_permitted_url
---

# Feasibility

## Inputs

Technology description, inventor statements, accessible original studies, baseline, deployment context and constraint register. Start from the task envelope and pinned project inputs.

## Procedure

1. Describe the mechanism, measurement boundary, control group and deployment interface. Check which observation actually measures which performance assertion.
2. Capture trial size, period, baseline tariff or operating conditions, uncertainty and repeatability. Seek contradictory conditions and failure modes.
3. Identify what must be demonstrated next. Assign a provisional readiness level only when the evidence documents that level in the relevant environment.

## Outputs

technical_brief.json, scoped claims with source locators, integration risks and test questions for the inventor. Submit a versioned result bound to the original project, run, task and input-manifest hash.

## Acceptance

Measured claims specify conditions and baseline. A projection remains conditional. Any gap has a named experiment or source request. When required evidence is missing, return a partial result with the outstanding question.

## Worked example

A laboratory simulation estimates a 20% heating reduction at one test setting. Record a simulation claim and propose a metered field trial against weather-normalised controls before applying that figure to operating buildings.
