---
name: venturelab-learning
description: Teach one commercialisation concept with a worked example, then store the learner's own explanation without marking it mastered.
metadata:
  version: '1.1.0'
  role: director
allowed-tools: read_project_sources
---

# Learning

## Trigger

Run this when a person is practising a concept, or when the team needs a working agreement before a decision. It can run beside the workflow. It does not replace finance, review, or publish. Do not run it to stamp a generated report as understood.

## Purpose

Show the method, the units, the source, and the assumption that would change the recommendation, then ask the learner to defend one decision. Team preparation records who owns a decision and what evidence a disagreement still needs. Neither output is a mark of mastery.

## Inputs

Start from the task envelope, the concept, and the permitted worked case.

- Concept. The local exercise implements `roi` and `prepaid_service` only. Other preparation areas in plan section 21, including team dynamics, intellectual property, routes to market, and investor readiness, use the same pattern in an assisted session and are rejected by the local exercise if sent as `concept`.
- For `roi`: `annual_benefit` and `annual_cost` as decimal strings. The exercise computes `(benefit − cost) / cost`. Pass the gross benefit and the full cost. Do not pass a benefit that already has the cost subtracted.
- For `prepaid_service`: `prepaid_contracts` and `annual_fee`. The exercise collects the annual fee at the start and earns one month of service.
- The learner's explanation, stored separately from any generated document. Null until they write it.
- For a team packet: roles, the disagreement, and the evidence that would resolve it.

The local exercise returns `awaiting_explanation` or, once an explanation is present, `awaiting_review`. It never returns mastered. It does not read a team packet.

## Procedure

1. State the decision the concept informs. Show one worked example with the formula, the units, the source or the fixture label, and the strongest uncertainty. For ROI, name the denominator. The customer fixture's 0.20 is £2,400 of first-year net benefit divided by £12,000 of first-year cost, which is the same arithmetic as `(14400 − 12000) / 12000`. Passing £2,400 as the benefit makes the local exercise subtract £12,000 again and is the wrong lesson. `scripts/screen.py` is pinned review data and is not executed. The registered gate stops a zero-cost ROI. Passing an already-net benefit still produces the wrong fraction in the exercise.
2. For prepaid service, show receipts, service revenue, and deferred revenue for the first month. Ask what changes if the same contracts pay monthly. Do not call the cash receipt earned revenue.
3. Ask the learner which assumption, if it moved, would reverse the recommendation, and to show that effect with the same formula. Store their words, the assumption they named, and the review result separately from the report, the deck, and the workbook. An explanation that says the concept is mastered is still `awaiting_review`.
4. Completing a document, finishing a workflow stage, or generating a script does not mark the concept mastered. There is no automatic mastery flag. A person records the review later, outside this exercise.
5. For team preparation, write the working agreement, the responsibility for the decision, the disagreement, and the evidence needed. Partner fit, if a partnership route is in play, points back to the strategy skill's incentive, capacity, and margin assumption. Do not invent agreement where the log shows a disagreement. Do not imply university endorsement of the exercise.

## Uncertainty and insufficient evidence

Use `insufficient_evidence` when the benefit or the cost is missing, when the benefit is already net, when the cost is zero, or when a team log lacks an owner, a disagreement, or the evidence that would settle it. Zero cost does not produce an infinite ROI. The local exercise returns a null fraction in that case. Do not replace it with a number.

A local status of `succeeded` means the example arithmetic ran or the explanation was stored. It does not mean the learner can defend the decision. The worked example is a DEMO/FIXTURE.

## Failure handling

- An unknown concept, a missing pair of inputs, a negative amount, or an unexpected field fails validation. Do not fill the ROI from the customer fixture unless this session is explicitly that fixture.
- This skill's grant is `read_project_sources` only. It does not browse, grade against a hidden rubric, or submit an assignment.
- A stale finance version is quarantined. Do not teach a figure from a superseded model as the current result.
- Keep `fixture: true` on fictional tuition numbers.

## Outputs

Assisted results are learning notes, concept progress, the learner's explanation, the next question, and a team decision log when one was requested. Bind them to the project, run, task, and input-manifest hash. Progress values used here are `awaiting_explanation` and `awaiting_review`.

The local executor returns the lesson fields (`concept`, `method`, the worked numbers, `question`), `learner_explanation`, `progress`, and `fixture`.

## Acceptance

Document completion earns no mastery credit. The stored explanation is the learner's, not a generated paragraph substituted for it. The ROI denominator and the prepayment timing are explicit. A zero cost does not become an infinite return. The learner can point at the assumption that reverses the recommendation before the concept is treated as understood.

## Worked example

DEMO/FIXTURE. Prepaid service: five contracts at £4,800. First-month cash receipts are £24,000. First-month service revenue is £2,000. Closing deferred revenue is £22,000. Ask how monthly collection would change cash, service revenue, and deferred revenue. Progress is `awaiting_explanation` until the learner answers, and `awaiting_review` after they do. The sentence "I have mastered this" does not change that.

ROI on the same fixture, if practised, uses benefit £14,400 and cost £12,000, fraction 0.20. Do not pass benefit £2,400 and cost £12,000 into the local exercise. That double subtraction is not the customer-module ROI. Neither lesson marks the concept mastered.
