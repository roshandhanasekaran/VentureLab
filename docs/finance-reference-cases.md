# Predictive Building Controls finance reference cases

The commercial workflow's direct-sales scenario finishes year one with **12 active sites and £6,850 cash**. The accounting fixture in section 16 finishes the same year with **60 active sites and £198,700 cash**. Both use the same fictional GBP prices and costs. Their deployment schedules answer different questions. Neither schedule records observed sales. [Commercial assumptions](research-decisions.md) · [Implementation plan, sections 15–16](VENTURELAB_IMPLEMENTATION_PLAN.md)

## Deployment and timing

| Assumption | Commercial route | Section 16 accounting fixture |
| --- | --- | --- |
| Demand and capacity | 90 qualified buyers × 25.5% gives 22 whole potential wins. Deployment capacity limits the direct route to 12. The partner alternative yields 7. | Five new sites start at the beginning of every month. |
| Year-one starts by month | 0, 0, 0, 0, 0, 1, 2, 2, 1, 2, 2, 2. The first deployment occurs in month 6. | 5 each month, starting in month 1. |
| Year-two assumption | All 12 renew at their first anniversary. No second sales pipeline is supplied. | The 24-month implementation extends the five-start monthly schedule and renews every expiring site. Section 16 separately specifies a month-13 expiry alternative. |

Each site prepays £4,800 for 12 months of service. The vendor earns £400 per active site-month and incurs £70 of service cost. Installation earns and collects £6,000 on acceptance and costs £4,500. Customer acquisition costs £1,800 per new site. Fixed operating expense is £12,000 a month. Both cases begin with £100,000 of equity funded in cash. Costs are paid when incurred and the cases assume zero tax, capital expenditure, debt, distributions and payment delays. [Frozen fixture inputs](../src/venturelab/finance/fixture.py) · [Commercial scheduling rule](../src/venturelab/skill_tools/decisions.py)

## Vendor reconciliation

Year one covers months 1–12 and year two covers months 13–24. Amounts are GBP. Closing balances and recurring run-rates are measured at period end. Other monetary rows sum activity within the period.

| Measure | 12-site year one | 12-site year two | Section 16 year one | Five-start continuation year two |
| --- | ---: | ---: | ---: | ---: |
| New sites / renewals | 12 / 0 | 0 / 12 | 60 / 0 | 60 / 60 |
| Closing active sites | 12 | 12 | 60 | 120 |
| Service site-months | 45 | 144 | 390 | 1,110 |
| Closing annual recurring run-rate | 57,600 | 57,600 | 288,000 | 576,000 |
| Subscription revenue earned | 18,000 | 57,600 | 156,000 | 444,000 |
| Subscription cash receipts | 57,600 | 57,600 | 288,000 | 576,000 |
| Installation revenue and receipts | 72,000 | 0 | 360,000 | 360,000 |
| **Total earned revenue** | **90,000** | **57,600** | **516,000** | **804,000** |
| Total cash receipts | 129,600 | 57,600 | 648,000 | 936,000 |
| Direct installation and service costs | 57,150 | 10,080 | 297,300 | 347,700 |
| Gross profit | 32,850 | 47,520 | 218,700 | 456,300 |
| Acquisition expense | 21,600 | 0 | 108,000 | 108,000 |
| Fixed operating expense | 144,000 | 144,000 | 144,000 | 144,000 |
| **Operating result** | **−132,750** | **−96,480** | **−33,300** | **204,300** |
| Change in deferred revenue | 39,600 | 0 | 132,000 | 132,000 |
| **Operating cash movement** | **−93,150** | **−96,480** | **98,700** | **336,300** |
| Closing cash before financing | 6,850 | −89,630 | 198,700 | 535,000 |
| Closing deferred revenue | 39,600 | 39,600 | 132,000 | 264,000 |
| Closing equity | −32,750 | −129,230 | 66,700 | 271,000 |

For the 12-site case, the active counts from months 6–12 are 1, 3, 5, 6, 8, 10 and 12. They sum to 45 site-months, earning £18,000 of the £57,600 subscription receipts in year one. The remaining £39,600 is owed as future service. Cash movement therefore equals the £132,750 operating loss plus £39,600, or **−£93,150**. In year two, renewal receipts equal service revenue and the deferred balance stays at £39,600. The £30,000 buffer is first breached at month 7 (£29,220). Projected cash first falls below zero at month 13 (−£5,990) and reaches its lowest month-end balance at month 24 (−£89,630). **£89,630** would cover the month-end shortfall, or **£119,630** would maintain the buffer, assuming the money arrives in time. These are funding needs under the scenario. [Commercial workflow](../src/venturelab/skill_tools/examples.py)

For the section 16 fixture, 5 × (1 + 2 + … + 12) gives 390 service site-months. Customer prepayments exceed earned subscription revenue by £132,000. Adding this liability increase to the £33,300 operating loss explains the **£98,700 cash increase**. Closing cash of £198,700 equals £132,000 of deferred revenue plus £66,700 of equity.

| Section 16 month-13 branch | Closing sites | Subscription receipts | Service revenue earned | Closing deferred revenue |
| --- | ---: | ---: | ---: | ---: |
| Five new sites and all five expiring sites renew | 65 | £48,000 | £26,000 | £154,000 |
| Five new sites and all five expiring sites leave | 60 | £24,000 | £24,000 | £132,000 |

## Customer economics and scope of the check

For one customer, £120,000 annual energy spend × 60% addressable × 20% assumed saving gives £14,400 gross annual savings. Subtracting £4,800 subscription and £1,200 maintenance leaves £8,400 a year. A £6,000 installation leaves **£2,400 first-year net benefit**, or **20% ROI** on £12,000 of total first-year costs. Simple payback assuming even accrual is 8.57 months. The first nonnegative month-end cash balance occurs in month 9 under monthly billing and month 10 with annual prepayment. [Customer calculation](../src/venturelab/finance/customer.py)

The finance and publishing figures in PR #3 agree with section 16. Its market-sizing £57,600 is annual recurring run-rate at 12 sites. The funding skill's standalone two-month example starts with £40,000. With no verified receipt, its £1,000 claimed inflow stays outside cash, month two closes at £21,000 and the buffer gap is £9,000. Verifying that payment in month one reduces the buffer gap to £8,000. The integrated 12-site funding case uses £100,000 opening cash and the 24 months shown above. The finance skill accepts a single GBP, USD or EUR denomination per run, with GBP as default, and applies no currency conversion. The fictional cases here use GBP. [PR #3 at reviewed revision](https://github.com/roshandhanasekaran/VentureLab/pull/3/files/c0a021448b9dabae980800f52173c5ace283487d)

The reconciliation used the public finance and skill interfaces and independently computed monthly active sites, prepaid contracts, earned service, expenses and cash from the schedules above. It checks arithmetic under the stated assumptions. Actual savings, sales, renewal rates and funding remain unverified. The finance exercise reports workbook recalculation as `not_run`. [Commercial comparison test](../tests/test_commercial_finance_bridge.py) · [Section 16 reference tests](../tests/test_finance.py)

## Reconcile a dated funding receipt locally

Save the exercise below as `plan.json`. Month 1 begins in January. Two references point to the same £2,500 receipt.

```json
{
  "currency": "GBP", "opening_cash": "0", "minimum_buffer": "0", "schedule_start": "2026-01-01",
  "milestones": [
    {"month": 1, "objective": "Install pilot", "cost": "5000",
     "receipt_refs": [{"evidence_id": "bank:0123", "version": "v1"}]},
    {"month": 2, "objective": "Settle instalment", "cost": "0", "committed_receipts": "2500",
     "receipt_refs": [{"evidence_id": "bank:0123", "version": "v1"}]}
  ]
}
```

The operator supplies the authoritative payment snapshot separately. Save this fictional example as `receipts.json`. In actual use, supply records checked against the bank or accounting source. Each receipt ID identifies one economic payment. A ledger snapshot may contain only one current version of a payment per project. The local command assigns project `local`; service integrations pass the ledger separately from the task payload and use the project's assigned task envelope.

```json
{"receipts": [
  {"project_id": "local", "evidence_id": "bank:0123", "version": "v1",
   "currency": "GBP", "amount": "2500.00", "received_on": "2026-02-05",
   "status": "received", "access_status": "accessible"}
]}
```

```sh
uv run --frozen venturelab skills run venturelab-funding --input plan.json --receipt-ledger receipts.json
```

January closes at −£5,000. February closes at −£2,500, and the peak month-end funding need remains £5,000. Opening cash already covers receipts before the schedule starts. The calculator excludes such references and reports them for review. With no ledger, the unverified £2,500 stays outside cash, February closes at −£5,000 and the result records the evidence gap.
