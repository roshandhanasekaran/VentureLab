---
name: venturelab-intake
description: Map a supplied venture brief and course materials into a bounded project objective, versioned requirements and inventor questions.
metadata:
  version: '1.0.0'
  role: 'director'
allowed-tools: read_project_sources
---

# Intake

## Inputs

Project brief, project ID, authorised source manifest, reporting geography and currency, assignment or public programme guidance. Accept missing private materials as an explicit gap. Start from the task envelope and pinned project inputs.

## Procedure

1. State the decision, audience, baseline and deadline. Identify which assumptions would change the decision.
2. Separate assignment requirements from practice exercises. Record document version, cohort, exact page and applicability for each constraint. If two applicable authoritative sources conflict, request an owner decision.
3. Map each requirement to a workflow and deliverable. Preserve unknown limits as null. Ask the inventor for the smallest evidence set that resolves the remaining high-impact gaps.

## Outputs

project_brief.json, curriculum_map.json and requirements.json. Record inventor questions, the source policy used and the requirements version. Submit a versioned result bound to the original project, run, task and input-manifest hash.

## Acceptance

Each hard requirement has an applicable primary passage or an explicit user-selected practice basis. Reopening the project recovers the same pinned instructions. When required evidence is missing, return a partial result with the outstanding question.

## Worked example

The fictional controls brief targets UK commercial sites and GBP. A public programme page mentions a report. Until the actual assignment gives a word limit, create a provisional report mapping with a null limit.
