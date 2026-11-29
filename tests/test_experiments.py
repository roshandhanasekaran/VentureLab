"""Primary evidence is an interview or a paid pilot with a reference."""

import pytest

from venturelab.curriculum import CurriculumStore
from venturelab.curriculum.experiments import experiment_summary, open_experiment, record_outcome


def test_simulated_and_social_outcomes_are_not_primary(tmp_path):
    store = CurriculumStore(tmp_path / "experiments.sqlite")
    opened = open_experiment(
        store,
        "project-a",
        "exp-trial",
        hypothesis="Operators will book a procurement meeting after a site visit.",
        expected_observation="A named buyer requests a meeting.",
        stopping_criterion="Stop after five visits with no meeting request.",
        owner="commercial-analyst",
        fictional=True,
    )
    assert opened["support_class"] == "planned"
    assert opened["fictional"] is True
    assert opened["demo_label"] == "DEMO / FIXTURE"
    assert opened["observation"] is None
    with pytest.raises(ValueError, match="reference"):
        record_outcome(
            store,
            "project-a",
            "exp-trial",
            evidence_kind="interview",
            observation="Someone seemed interested in the product.",
        )
    social = record_outcome(
        store,
        "project-a",
        "exp-trial",
        evidence_kind="social",
        observation="FICTIONAL post about high bills. Not an interview.",
        reference_id="post-1",
    )
    assert social["support_class"] == "not_primary"
    simulated = record_outcome(
        store,
        "project-a",
        "exp-trial",
        evidence_kind="simulated",
        observation="FICTIONAL practice persona. Not a customer interview.",
    )
    assert simulated["support_class"] == "not_primary"
    open_experiment(
        store,
        "project-a",
        "exp-pilot",
        hypothesis="A paid pilot will be signed.",
        expected_observation="A countersigned pilot order.",
        stopping_criterion="Stop if no order is offered.",
        owner="commercial-analyst",
        fictional=True,
    )
    primary = record_outcome(
        store,
        "project-a",
        "exp-pilot",
        evidence_kind="paid_pilot",
        observation="FICTIONAL countersigned pilot order for the acceptance case.",
        reference_id="order-1",
    )
    assert primary["support_class"] == "not_primary"  # Simulated pilot in a fictional project.
    record_outcome(
        store,
        "project-a",
        "exp-pilot",
        evidence_kind="interview",
        observation="FICTIONAL interview says the last purchase was refused.",
        reference_id="interview-1",
        refutes=True,
    )
    summary = experiment_summary(store, "project-a")
    assert summary["primary_evidence_count"] == 0
    assert summary["non_primary_count"] == 1
    assert summary["refuted_count"] == 1
    assert summary["experiments"][1]["version"] == 3
