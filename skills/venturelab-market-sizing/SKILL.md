---
name: venturelab-market-sizing
description: Estimate scoped TAM, SAM and capacity-constrained SOM using comparable units, original sources and deterministic calculations.
metadata:
  version: '1.0.0'
  role: 'evidence_analyst'
allowed-tools: read_project_sources search_public_web open_permitted_url calculate_market
---

# Market Sizing

## Inputs

Frozen market assumptions, geography, year, buying unit, segment, annual price, total/serviceable counts, channel reach, sales and deployment capacity and conversion. Start from the task envelope and pinned project inputs.

## Procedure

1. Define the unit and boundary before counting. Deduplicate subsidiaries and overlapping sites. Capture the original basis of each quantity and the existing workaround, adjacent and direct alternatives.
2. Size the addressable and serviceable populations bottom-up. Cross-check a top-down estimate only after reconciling currency, time and market boundaries.
3. Use calculate_market or venturelab.review.market_size for each explicitly scoped case. Restrict worked leads to the reachable serviceable set, multiply by conversion, floor whole wins and cap deployments. Explain the bottleneck and label annual run-rate.

## Outputs

market_scope.json, market_inputs.json, competitor comparisons, frozen scenario results and conflicts/gaps. Submit a versioned result bound to the original project, run, task and input-manifest hash.

## Acceptance

Every count has a unit, period and source or marked assumption. Calculate SOM from channel and delivery capacity and preserve the inputs for independent review. When required evidence is missing, return a partial result with the outstanding question.

## Worked example

Fictional UK case with 1,000 total sites, 400 serviceable and £4,800 per site-year gives £4.8m TAM and £1.92m SAM. Of 120 reachable sites, 90 can be worked. Conversion of 25.5% yields 22 whole wins. Capacity of 12 limits annual SOM run-rate to £57,600.
