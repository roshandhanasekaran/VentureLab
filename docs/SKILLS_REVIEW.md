# Skills review

Reviewed against `docs/VENTURELAB_IMPLEMENTATION_PLAN.md` sections 6, 7, 12, 13, 15, 16, 21, and 23, and against Astra's installed executor in `src/venturelab/skill_tools`. The changes are procedure text, worked examples, offline scripts, and tests. The registry, task envelope, role names, tool names, and local executors are unchanged.

`venturelab skills run` still evaluates the JSON exercise Astra already owns. It does not browse, and it does not call `skills/<id>/scripts/`. Those scripts encode gates the runner does not apply. The native handoff copies `SKILL.md` only, so each procedure states the rule in the file itself. Wiring a script into the runner, or adding a thirteenth catalog skill, is an interface change and is listed under proposals rather than done here.

## Review

| Skill | Issues found | Changes made | Still open |
| --- | --- | --- | --- |
| venturelab-intake | No trigger. A public programme page and an offer letter were not distinguished from a marking rubric. The local `succeeded` status could be read as curriculum confirmation. Unknown limits were mentioned, but the fixture did not say that inventing a word limit is forbidden. The executor has no `unmapped` alignment and no document kind. | Version 1.1.0 states the trigger, the offer-letter and public-page rules, conflict handling, null limits, fixture labelling, and `insufficient_evidence`. `scripts/screen.py` returns `ready`, `conflict`, or `insufficient_evidence` and rejects a non-rubric document coded as cohort. Tests cover the public-page fixture, equal and conflicting limits, a missing locator, practice rows, and validation failure. | The executor still confirms any cohort row that has a source and a locator, including an offer letter forced into that shape. It does not emit `unmapped`, currency, or deadline. Proposal: add document kind and map a non-rubric or empty confirmation set to task status `partial` with outcome `insufficient_evidence`. |
| venturelab-feasibility | No trigger. The procedure allowed a provisional readiness level but did not say the local exercise always returns `trl: null`, so a reader could treat that null as a level or treat the fixture's "20% assumed" as measured deployment performance. | Version 1.1.0 separates mechanism from performance, counts a field record only for a sourced deployment with a baseline, and refuses an unattested readiness level. `scripts/readiness.py` records a level only with an explicit attestation. Tests cover the simulation fixture, laboratory and unsourced deployments, and invalid environments. | The executor cannot store a provisional level or the evidence that would change it. Proposal: keep `trl` null unless a reviewed attestation is part of the input, and return `insufficient_evidence` rather than `succeeded` when no trial supports the claim under test. |
| venturelab-market-sizing | The procedure named TAM, SAM, and SOM but did not require a cited bottom-up count, did not say the local calculator multiplies unsourced inputs, and did not forbid taking an arbitrary percentage of a headline market as SOM. It did not name the binding constraint or the competitor and workaround gap. | Version 1.1.0 states the bottom-up method, the whole-win capacity rule, top-down reconciliation, duplicate sites, scenario labels, and fixture labelling. `scripts/size.py` calls `market_size`, names the bottleneck, and returns no figure for a headline share. Tests lock the fixture at £4.8m / £1.92m / £57,600, move the bottleneck, and reject conversion `20`, an oversized serviceable count, and a relabelled year. | The executor still returns a SOM with no source labels and does not name the bottleneck. Proposal: require `source:` or `assumption:` on each multiplied input and include the binding constraint in the exercise output. Do not treat a successful multiplication as a supported market claim. |

## Skills not added

The plan says to add methods inside the twelve workflows rather than a separate agent for every acronym (sections 1 and 6). Competitor analysis stays in market sizing and strategy. Regulation and sector constraints stay in intellectual property. Pitch and presentation preparation stay in publish. Team and partner fit stay in learning and strategy. The registry also rejects a thirteenth skill directory, so opening the catalog would be an Astra change.

## Interface proposals for Astra

These are proposals. This branch does not change `src/venturelab`.

1. Local task status is `succeeded` unless a publish exercise sets `status: blocked`, which the runner maps to `partial`. Other skills cannot return `insufficient_evidence` as a task status. Map that outcome to `partial`, and copy the outstanding questions into `unresolved_questions`, without inventing the missing facts.
2. Intake cannot represent document kind or alignment `unmapped`. An offer letter with a source and a locator is confirmed.
3. The runner does not execute `skills/<id>/scripts/`, and the handoff bundle does not include them.
4. The runner sends the whole `SKILL.md`, including the worked example, as model instructions. Prefer the procedure body, and load references only when the task needs them.
