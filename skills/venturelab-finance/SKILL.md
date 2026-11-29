---
name: venturelab-finance
description: Calculate deterministic customer and vendor scenarios with explicit cash timing, cohorts, deferred revenue and independent checks.
metadata:
  version: '1.1.0'
  role: 'financial_analyst'
allowed-tools: read_project_sources calculate_finance
---

# Finance

## Inputs

Frozen assumption and scenario versions, explicit currency, unit economics, deployment schedule, billing and recognition terms, opening balances and costs. Start from the task envelope and pinned project inputs.

Set the top-level `currency` to `GBP`, `USD` or `EUR`. Omission selects GBP. Supply every monetary input in this currency, with precision to 0.01. The calculator applies no exchange rate. Prepare any conversions to the selected currency before submitting the assumptions.

## Procedure

1. Calculate addressable expenditure, gross saving, net benefit, ROI denominator and payback. State smooth accrual or actual payment schedule. Return a typed unavailable outcome for unreached payback.
2. Model customer starts by cohort, active service, billed and earned amounts, renewal or expiry, direct cost, acquisition, fixed cost, cash and equity. Reconcile monthly liabilities, receipts, revenue and closing balances.
3. Run frozen downside, base and upside assumptions through the same calculator. Compare each figure against independently derived fixtures in plan section 16. Send workbook formulas and changed-input checks to the artifact workflow.

## Outputs

model_results.json, frozen scenario assumptions, monthly operating model and workbook inputs with units, timing and source pins. Submit a versioned result bound to the original project, run, task and input-manifest hash.

The output's `currency` labels all customer, vendor, commercial forecast and scenario amounts. ROI and savings fractions retain their dimensionless units, and payback uses months.

## Acceptance

Golden customer and vendor cases reconcile, including month 13. Independent recalculation evidence is required for a reviewed spreadsheet. A financial projection retains its hypothetical status. When required evidence is missing, return a partial result with the outstanding question.

## Worked example

£120,000 annual spend × 60% addressable × 20% reduction yields £14,400 gross saving. Subtract £4,800 subscription, £1,200 maintenance and £6,000 installation to get £2,400 first-year benefit. ROI on £12,000 cost is 20%. Smooth recurring payback is 8.57 months.
