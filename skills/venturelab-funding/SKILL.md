---
name: venturelab-funding
description: Map the forecast cash need to dated milestones, funding uses and sourced opportunities under explicit assumptions.
metadata:
  version: '1.0.0'
  role: 'financial_analyst'
allowed-tools: read_project_sources calculate_finance search_public_web open_permitted_url
---

# Funding

## Inputs

Monthly cash forecast with pinned scenario, opening liquidity, minimum buffer, milestone costs, business model and candidate programme terms. Start from the task envelope and pinned project inputs.

## Procedure

1. Find the date of the first cash shortfall and its peak depth. Reconcile proposed funding uses with costs already in the operating forecast. Quantify timing risk under a delayed payment scenario.
2. Tie each planned tranche to a milestone, evidence gate and expected receipt date. Distinguish candidate awards, applications, commitments and cash received. Verify current eligibility, closing dates and terms from permitted original sources.
3. Where cap table or valuation terms are incomplete, state what figure or convention is needed before calculating. Keep financing receipts separate from earned revenue.

## Outputs

funding_strategy.json, milestone/use schedule, instrument and timing assumptions, current programme source references and unresolved conditions. Submit a versioned result bound to the original project, run, task and input-manifest hash.

## Acceptance

Cash runway and minimum required funding agree with the operating forecast and the stated reserve policy. Candidate programmes carry dated evidence and an explicit status. When required evidence is missing, return a partial result with the outstanding question.

## Worked example

The fictional base case reaches £22,000 cash before a pilot concludes; the minimum buffer is £30,000. The peak buffer gap is £8,000 before fees. An advertised £10,000 call remains an opportunity until award and payment terms are evidenced.
