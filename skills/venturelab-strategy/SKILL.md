---
name: venturelab-strategy
description: Select and test an initial commercial route using evidence-linked customer, pricing, channel and delivery assumptions.
metadata:
  version: '1.0.0'
  role: 'commercial_analyst'
allowed-tools: read_project_sources
---

# Strategy

## Inputs

Buyer map, competitor evidence, market scenario, integration costs, procurement timeline, current alternatives and evidence gaps. Start from the task envelope and pinned project inputs.

## Procedure

1. Compare direct sales, licensing, service and partnership against the same criteria: customer value captured, buyer access, burden of implementation and ongoing support.
2. Choose a beachhead segment, channel, pricing hypothesis and proposed trial. Record why the next-best alternative ranked lower and what would change the choice.
3. Reconcile the assumed channel reach, annual conversion, acquisition cost and deployment lead time with the market and vendor models. Define the smallest priced experiment with owner and success criterion.

## Outputs

business_model.json, segment decision, go_to_market.json, pricing experiment, versioned assumptions and open risks. Submit a versioned result bound to the original project, run, task and input-manifest hash.

## Acceptance

All material choices identify their evidence or assumptions. The proposed route fits sales and deployment capacity and includes an experiment capable of falsifying it. When required evidence is missing, return a partial result with the outstanding question.

## Worked example

Direct enterprise sales might reach 90 sites, while installers can service only 12 in the year. Compare a partner channel on actual commissioning capacity and margin per accepted site before forecasting extra installations.
