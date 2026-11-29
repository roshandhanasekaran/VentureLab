---
name: venturelab-strategy
description: Compare commercial routes using competitor evidence, procurement time, and the same capacity numbers the finance forecast will use.
metadata:
  version: '1.1.0'
  role: commercial_analyst
allowed-tools: read_project_sources
---

# Strategy

## Trigger

Run this after the evidence join: technology, market, signals, and any discovery notes that exist. Customer interviews may still be missing. A route chosen then is provisional and must not be described as observed commercial performance. Rerun when the segment, a competitor record, or the capacity assumptions change version.

## Purpose

Choose a beachhead segment and an initial route among direct sale, licensing, service, and partnership, and say what would reverse the choice. The choice has to fit buyer access, procurement time, delivery capacity, and the evidence about alternatives.

## Inputs

Start from the task envelope and the pinned market and discovery outputs.

- Segment, horizon in months, and at least one route: channel, qualified buyers, conversion as a fraction from 0 to 1, deployment limit, and sales-cycle months.
- Competitor and alternative evidence: direct competitors, adjacent offers, and the current workaround, each with a locator or an explicit assumption id. Positioning is the segment, the alternative, and the proof ids. It is not a slogan.
- Partnership evidence when that route is in play: the partner's incentive, delivery capacity, and the margin assumption.
- The pricing experiment: price, success criterion, and owner.
- Use SWOT, PESTLE, or Five Forces only when a specific cell changes this route decision. Otherwise omit the framework.

The local JSON exercise accepts `segment`, `horizon_months`, and `routes` with `channel`, `qualified_buyers`, `conversion`, `deployment_limit`, and `sale_months`, plus `fixture`. For each route it takes whole qualified buyers times conversion, truncated toward zero, only when `sale_months` is within the horizon, then caps that at `deployment_limit`. It ranks by starts, then shorter cycle, then channel name. It does not read competitor records. A leading channel with no competitor evidence is still only an assumption.

## Procedure

1. Compare direct sales, licensing, service, and partnership on the same criteria: who captures the value, whether the buyer can be reached, the implementation burden, the procurement time, and the ongoing support. Drop a route that cannot name those points rather than filling them with a typical cycle.
2. Write the positioning in one evidence-linked sentence: for this segment, against this alternative, on these cited records. If the alternative or the proof is missing, the positioning is `insufficient_evidence`. Do not invent share, win rate, or a competitor's revenue.
3. Rank the supplied routes with the local rule above. The provisional channel is the top row only when its starts are positive. Zero starts, or a cycle longer than the horizon, is not a route for this period. Name the cap that bound the starts: conversion to a whole buyer, or the deployment limit. `scripts/screen.py` labels that channel `assumption_only` until both a competitor or workaround and its proof exist. The local runner does not call the script.
4. For a partner route, record incentive, capacity, and margin assumption. Missing any one of them leaves partner fit at `insufficient_evidence`. Do not assume the partner will sell.
5. Set the pricing experiment with a price, an owner, a success criterion, and a refuting result. Reuse the same channel, conversion, sales-cycle months, and deployment limit in the finance assumptions. Do not forecast more installations than the deployment limit, and do not use a different cycle in the cash model.
6. State the next-best route and the assumption that would make it win. If a framework does not change that statement, leave it out.

## Uncertainty and insufficient evidence

Use `insufficient_evidence` when no route produces a start inside the horizon, when the leading route has no competitor or workaround evidence, when positioning has no proof, or when the price experiment is incomplete. The calculator can still rank fixture numbers. Those ranks are `calculated` from `assumed` inputs. They are not observed demand. `support_status` stays `unreviewed`.

A local status of `succeeded` means the routes were ranked. A non-null `provisional_route` is not a decision to proceed. Do not invent qualified buyers or a cycle to avoid a null route.

## Failure handling

- Conversion above 1, a non-positive horizon or sales cycle, an empty route list, or an unexpected field fails validation. Do not coerce `20` into `0.20`.
- This skill's grant is `read_project_sources` only. It does not browse and it does not contact partners or customers.
- A stale market or discovery hash is quarantined. Do not rank routes against a superseded capacity figure.
- Keep `fixture: true` on fictional routes. The worked example is a DEMO/FIXTURE.

## Outputs

Assisted results are `business_model.json`, the segment decision, `go_to_market.json`, the pricing experiment, versioned assumptions, and open risks, as a `Decision` only when alternatives, criteria, evidence ids, and the sensitivity are all present. Bind them to the project, run, task, and input-manifest hash.

The local executor returns `segment`, ranked `routes` with `starts`, `sale_months`, and `assumptions`, `provisional_route`, `experiment`, and `fixture`.

## Acceptance

The chosen channel and sales cycle are the ones the financial forecast will use. Starts do not exceed deployment capacity. Whole buyers are used. Material choices cite evidence or an explicit assumption. The experiment can refute the route. A framework that does not change the decision is absent.

## Worked example

DEMO/FIXTURE. This worked example is the 12-site commercial plan, not the section 16 vendor fixture of 60 active sites and closing cash £198,700. Horizon 12 months. Direct: 90 qualified buyers, conversion `0.255` truncates to 22, deployment limit 12, cycle 6 months, so starts are 12 and deployment binds. Partner: 35 qualified buyers, conversion `0.20` truncates to 7, deployment limit 10, cycle 5 months, so starts are 7. The provisional channel is direct because 12 is greater than 7. Finance must forecast this 12-start cap when it builds the commercial plan. That plan closes at cash −£89,630. It is not the 60-site year. The rank is not evidence that direct is the better business. The fixture records no competitor proof, so the route stays `assumption_only`. The workaround "Manual heating schedules" is an assumption inherited from the market fixture, not a researched competitor file. If the horizon is 5 months, the direct cycle falls outside it, direct starts become 0, and the provisional channel becomes partner. If every cycle is outside the horizon, `provisional_route` is null and the outcome is `insufficient_evidence`.
