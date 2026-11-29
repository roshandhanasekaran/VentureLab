---
name: venturelab-discovery
description: Separate real interviews and paid pilots from personas and social posts, and draft past-behaviour questions rather than a pitch.
metadata:
  version: '1.1.0'
  role: commercial_analyst
allowed-tools: read_project_sources
---

# Discovery

## Trigger

Run this after market sizing and signals have a segment and at least one hypothesis. Draft the question guide before any interview exists. Do not treat the guide, a persona, or a signal as a completed interview. Rerun when new permitted notes arrive. This skill does not send outreach.

## Purpose

Decide who uses the product, who pays, who can block the purchase, and what job they are already trying to get done. Distinguish willingness to talk from willingness to pay. The result is an experiment plan, not a claim that customers have bought.

## Inputs

Start from the task envelope, the segment, the hypotheses, and the source permissions.

- Buying roles: user, economic buyer, approver, and gatekeeper. Beneficiaries who do not buy stay labelled as such.
- Observations with kind `interview`, `social`, `simulated`, or `paid_pilot`, a role, an insight, and a reference when a real record exists.
- Real notes only when the project is allowed to process them. A reference such as `notes:7` points at that permitted record. It is not a substitute for the notes.
- Jobs-to-be-done fields when they are known: the job, the circumstance, the pains, the gains, and the current alternative. Leave unknown fields null.
- Any draft questions, and a separate authorisation if a person has asked for an outreach draft. Authorisation to draft is not authorisation to send, and this skill never sends.

The local JSON exercise accepts `segment` and `observations` with `role`, `kind`, `reference`, and `insight`, plus `fixture`. It counts an interview or a paid pilot only when that kind has a reference. It always returns the same three past-behaviour questions. It does not store jobs-to-be-done fields and it does not send messages.

## Procedure

1. Map the decision-making unit before interpreting quotes. Keep user, economic buyer, budget approver, and gatekeeper distinct. Select who to speak with against an explicit inclusion rule tied to the segment. A job title alone is not the inclusion rule.
2. Write the job to be done in the customer's circumstance, with the pains, the gains, and the alternative they use now. This is a jobs-to-be-done framing: the job is the progress they are trying to make, not a demographic persona. If any of those five is missing, the value-proposition canvas is `insufficient_evidence`. Do not fill it from the inventor's hope.
3. Draft questions in the spirit of the Mom Test. Ask about the last time the problem occurred, what they did, what it cost, who approved the spend, and how long procurement took. Ask for specifics from past behaviour. Do not ask "would you buy", "would you consider buying", "would you pay", "willing to pay", "how much would you pay", or "don't you think this is a good idea". Those are leading. Then ask for a commitment (time, data, or money they have already given or will give) and an advancement (the next step and who has to agree). A guide with no past-behaviour question, no commitment, no next step, or with a leading question left in, is not ready. `scripts/screen.py` classifies questions.
4. Code supplied notes by role and kind. A simulated persona, an imagined conversation, an AI persona, or a social post never counts as an interview or a paid pilot, even when it has a reference string. An interview without a permitted reference does not count. A paid pilot counts only with a reference to a purchase order or paid-pilot contract. Talking, a trial, a procurement step, and a payment are four different grades. Willingness to discuss is not willingness to pay.
5. Specify the experiment before reading the result: the behaviour that would support the hypothesis, the behaviour that would refute it, the sample limit, the owner, and the stop rule. Do not move the stop rule after seeing the answers.
6. Prepare an outreach draft only when a separate instruction names the recipients and the content. Do not send it. Research tools do not message people.

## Uncertainty and insufficient evidence

Use `insufficient_evidence` when a required buying role has no permitted note, when the job, circumstance, pains, gains, or current alternative is missing, when the only "interviews" are social or simulated, or when the question guide is leading or hypothetical. An empty interview list is not evidence that the segment is wrong. It means the interviews have not been done.

Provenance for a sentence from permitted notes is `observed`. A persona is `assumed`. `support_status` stays `unreviewed` until the note and its scope are reviewed. Do not invent quotes, sample sizes, prices customers "would" pay, or pilot results.

A local status of `succeeded` means the supplied rows were classified. It does not mean discovery is complete. The fixture's missing roles are a gap.

## Failure handling

- An unknown role or kind, or an unexpected field, fails validation. Do not relabel a social post as an interview to make the count non-zero.
- This skill's grant is `read_project_sources` only. The local handler does not browse and does not send email or social messages.
- Missing permission to read notes leaves those notes out. Do not reconstruct them.
- A stale manifest hash is quarantined. Do not describe last year's conversation as this week's interview.
- Keep `fixture: true` on fictional personas and examples. The worked example is a DEMO/FIXTURE.

## Outputs

Assisted results are an ideal customer profile, a decision-making unit, a value-proposition canvas, an interview guide, coded evidence, and an experiment plan with an owner and a decision rule. Bind them to the project, run, task, and input-manifest hash.

The local executor returns `segment`, `discovery_records`, `documented_interview_references`, `reported_paid_pilot_references`, `missing_roles`, `interview_guide`, and `fixture`.

## Acceptance

A simulated persona stays a practice example. A real interview needs attributable, permitted notes. A social post counts as zero interviews. A paid pilot needs its own contract reference. The guide asks about past behaviour and names a refuting observation. No message is sent.

## Worked example

DEMO/FIXTURE. The Predictive Building Controls segment is "Facilities teams". The only supplied observation is a simulated user insight, "Test whether manual schedules cause downtime." It has no reference. Documented interviews and paid pilots are both empty, and buyer, approver, and gatekeeper are missing. Outcome: `insufficient_evidence` for a customer claim. A social post about high bills can motivate a question and still counts as zero interviews. Ask who signed the last controls purchase and how long it took. Do not ask whether they would buy a 20 percent saving. That 20 percent is the finance fixture's assumption, not a discovered price. Do not send the question to anyone from this skill.
