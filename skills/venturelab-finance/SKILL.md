---
name: venturelab-finance
description: Calculate customer value and vendor cash from frozen assumptions, and keep a failed or skipped check visible instead of inventing a figure.
metadata:
  version: '1.1.0'
  role: 'financial_analyst'
allowed-tools: read_project_sources calculate_finance
---

# Finance

## Trigger

Run this after strategy has a route, or earlier for a clearly labelled conditional scenario. The assumptions version must be frozen first. Do not describe a scenario run before interviews as observed commercial performance. Rerun when that assumptions version changes, and treat downstream reports as stale until they are rebuilt.

## Purpose

Answer two different questions with two different denominators. The customer question is whether the saving justifies the purchase. The venture question is whether delivery produces a sustainable business. Cash collected is not the same figure as revenue earned.

## Inputs

Start from the task envelope and one frozen assumptions version. Use decimal strings. Percentages are fractions from 0 to 1: 20 percent is `0.20`, not `20`.

Customer, under constant tariffs unless a separate tariff model is supplied: annual energy bill, addressable share, cost reduction on that share, annual subscription, annual maintenance, and installation. State whether the subscription is prepaid or accrues. The local model is GBP and assumes constant tariffs, so a kWh reduction is not automatically the same percentage off the bill when tariffs or demand charges vary. Do not use that shortcut.

Vendor: prices, installation fee and cost, monthly service cost, acquisition cost, monthly operating cost, opening cash, collection lags, and a month-by-month schedule of eligible starts, deployment capacity, and renewals. `renewals: null` renews every site that expires. A number renews only that many. The section 16 fixture is 24 months of five starts, with no churn, tax, debt, capex, or payment delay.

The local exercise accepts those objects, optional reduction scenarios, an optional commercial plan, and `fixture`. It calls `calculate_finance`. It sets `workbook_recalculation` to `not_run`.

Set the top-level `currency` to `GBP`, `USD`, or `EUR`. Omission selects GBP. Supply every monetary input in that currency, with precision to 0.01. The calculator applies no exchange rate. Convert before submitting the assumptions. Do not relabel a GBP fixture as dollars without changing the currency field, and do not mix currencies inside one run. A varying tariff is still outside this model: do not treat a kWh reduction as the same percentage of the bill when tariffs or demand charges vary.

## Procedure

1. Calculate the customer on the addressable bill only. Addressable spend is the bill times the addressable share. Gross saving is that spend times the reduction. Recurring net saving subtracts subscription and maintenance. First-year net benefit subtracts installation once. First-year ROI divides that benefit by installation plus subscription plus maintenance, once each. Do not put the installation in the denominator a second time, and do not apply the reduction to the whole bill unless the addressable share is actually 1.
2. Simple payback is installation divided by recurring net saving, times 12, and only when the saving accrues evenly and the subscription is not prepaid. If recurring net saving is zero or negative, the status is `no_payback`. Do not return 0 months, infinity, or NaN. If the subscription is prepaid, leave simple payback null and use the cumulative cash schedule. The status is `achieved`, `no_payback`, or `outside_horizon`.
3. Build the vendor month by month. Separate earned subscription revenue, subscription receipts, deferred revenue, installation revenue, cash, and operating result. Opening deferred revenue plus receipts minus earned service equals closing deferred revenue. Do not recognise service beyond the paid term, and do not let deferred revenue go negative. In month 13, apply the renewal rule before adding new sites. A cohort that does not renew produces neither a renewal receipt nor further service revenue.
4. Run downside, base, and upside through the same function by changing the frozen reduction, not the label. If two labels share a value, say the label changed nothing. Do not invent a spread.
5. Hand formula workbooks to the artifact workflow. `not_run` means the spreadsheet was not recalculated. Do not mark it passed. `scripts/guards.py` is pinned review data and is not executed. The registered gate leaves spreadsheet recalculation as not run. A negative operating result is not a profit, including when cash increases because customers prepaid.

## Uncertainty and insufficient evidence

Use `insufficient_evidence` when a required price, share, cost, or schedule is missing. Leave the figure null. Do not borrow the fixture's £120,000 bill or 20 percent reduction to fill a real project. Calculated outputs are provenance `calculated`. They stay conditional on assumed inputs. `support_status` stays `unreviewed` until the independent review recomputes them.

A local status of `succeeded` means this version of the inputs produced finite numbers. It does not mean the business is viable or that a workbook was checked. The fixture numbers below are a DEMO/FIXTURE, not researched economics.

## Failure handling

- A fraction above 1, a negative amount, a missing customer field, `NaN`, or an unexpected field fails validation. Do not coerce `20` into `0.20`.
- Renewals above the expiring cohort fail the vendor model. Do not drop the extra renewals silently.
- This skill's grant is `read_project_sources` and `calculate_finance`. Neither handler uses the network.
- A stale assumptions hash is quarantined. Do not mix months from two versions in one total.
- If LibreOffice recalculation is unavailable, the Python result may still be used and the workbook status stays `not_run`. Do not report a skipped check as passed.
- Keep `fixture: true` on the golden case. The worked example is a DEMO/FIXTURE.

## Outputs

Assisted results are `model_results.json`, the assumptions register, the customer-value model, the monthly operating model, scenarios, and the workbook inputs, with units, timing, and source pins. Bind them to the project, run, task, and input-manifest hash.

The local executor returns `assumptions_version`, `currency`, `customer`, `vendor_years`, `vendor_months`, `cash_shortfall`, `scenarios`, `workbook_recalculation`, and `fixture`. A commercial plan, when supplied, adds `commercial_forecast`.

The output's `currency` labels all customer, vendor, commercial forecast and scenario amounts. ROI and savings fractions retain their dimensionless units, and payback uses months.

## Acceptance

The golden customer and vendor cases reconcile, including both month-13 renewal policies. Customer value uses the addressable bill and counts installation once. Zero or negative net saving is `no_payback` with a null month count. Prepaid cash is not earned revenue. A cash increase beside an operating loss is not called profit. Workbook status stays `not_run` until an independent recalculation and a changed-input check have actually passed.

## Worked example

DEMO/FIXTURE. Predictive Building Controls, not a measured customer. Annual bill £120,000, addressable share `0.60`, reduction `0.20`, subscription £4,800, maintenance £1,200, installation £6,000, subscription not prepaid.

Addressable spend £72,000. Gross saving £14,400. Recurring net saving £8,400. First-year net benefit £2,400. ROI £2,400 / £12,000 = 0.20. Five-year undiscounted net benefit £36,000. Simple payback is 6,000 / 8,400 × 12 months. Cash payback on the fixture schedule is month 9, status `achieved`. Replacing the addressable share with 1 changes the benefit and must not be reported as £2,400. Reduction `0` gives recurring net saving −£6,000, status `no_payback`, and a null simple payback.

Two fictional vendor pictures share this case and must not be added together.

- Section 16 vendor fixture: five new sites at the start of each of twelve months, so 60 sites are active at the year end. Year-one operating result is −£33,300, operating cash movement is +£98,700, closing cash is £198,700, deferred revenue is £132,000, and equity is £66,700. The cash increase does not make the year profitable. Publish quotes these 60-site figures. With five starts in each of 13 months and renewal of the expiring cohort, month 13 has 65 active sites, subscription receipts £48,000, earned subscription revenue £26,000, and deferred revenue £154,000. With no renewal of that first cohort, month 13 has 60 active sites, receipts £24,000, earned subscription revenue £24,000, and deferred revenue still £132,000.
- Strategy cap: the direct route's deployment limit is 12 starts after a 6-month sale cycle. The commercial forecast built from that cap closes at 12 active sites and cash −£89,630. That cash figure is the 12-site plan, not the 60-site year.

`workbook_recalculation` is `not_run`.
