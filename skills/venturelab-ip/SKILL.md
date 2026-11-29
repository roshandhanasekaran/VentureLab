---
name: venturelab-ip
description: Screen commercialisation constraints using jurisdiction-specific patent, ownership and licensing sources and specialist-review questions.
metadata:
  version: '1.0.0'
  role: 'evidence_analyst'
allowed-tools: read_project_sources search_public_web open_permitted_url
---

# Ip

## Inputs

Description of the invention, ownership documents where permitted, deployment geography, accessible patent/licence records and known sector constraints. Start from the task envelope and pinned project inputs.

## Procedure

1. Identify the asserted technology features and jurisdictions. Search accessible original records and resolve patent family, dates, status and assignee at the observation date.
2. Separate an applicant, an inventor, a current rights holder and a licensee. Record exact source passages, scope of any licence and conflicting evidence.
3. Relate potential restrictions to deployment, data rights and route to market. Send unresolved ownership or clearance questions to the responsible specialist.

## Outputs

preliminary_ip_landscape.json, ownership and licensing questions, constraint register with affected decision and specialist handoff. Submit a versioned result bound to the original project, run, task and input-manifest hash.

## Acceptance

Claims distinguish application, grant, current status and ownership. Describe the scope actually reviewed and the evidence needed for legal clearance. When required evidence is missing, return a partial result with the outstanding question.

## Worked example

An inventor lists a UK application in the controls brief. Cite the publication and its date, record current ownership as unknown until verified and ask whether the university controls commercial licensing.
