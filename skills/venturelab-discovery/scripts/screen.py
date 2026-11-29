"""Discovery gates for interviews, questions, and jobs to be done.

The local exercise counts referenced interviews and pilots. This screen also
rejects leading questions and incomplete job maps. It never drafts a quote
and it never marks a message as sent.
"""

_LEADING = (
    "would you buy",
    "would you consider buying",
    "would you pay",
    "willing to pay",
    "would you use",
    "don't you think",
    "do you think this is a good idea",
    "how much would you pay",
)
_PAST = (
    "last time",
    "when did",
    "what did you",
    "how much did",
    "who approved",
    "how long did",
    "what did it cost",
)
_JOB_FIELDS = ("job", "circumstance", "pains", "gains", "alternative")


def question_kind(text: str) -> str:
    lowered = " ".join(text.lower().split())
    if any(phrase in lowered for phrase in _LEADING):
        return "leading"
    if any(phrase in lowered for phrase in _PAST):
        return "past_behaviour"
    return "unclassified"


def guide_outcome(questions: list[str]) -> str:
    if not questions:
        return "insufficient_evidence"
    kinds = [question_kind(question) for question in questions]
    if "leading" in kinds:
        return "revise"
    if "past_behaviour" not in kinds:
        return "insufficient_evidence"
    steps = guide_steps(questions)
    if steps["outcome"] != "specified":
        return "insufficient_evidence"
    return "usable"


def guide_steps(questions: list[str]) -> dict:
    """A usable guide asks for a commitment and names the next advancement."""
    text = " ".join(questions).lower()
    commitment = "commitment" in text
    advancement = "next step" in text
    if commitment and advancement:
        return {"outcome": "specified", "commitment": True, "advancement": True}
    return {"outcome": "insufficient_evidence", "commitment": commitment, "advancement": advancement}


def evidence_counts(observations: list[dict]) -> dict:
    """Match the local rule: kind plus a reference, and nothing else."""
    interviews = sorted(
        {
            item["reference"]
            for item in observations
            if item.get("kind") == "interview" and item.get("reference")
        }
    )
    pilots = sorted(
        {
            item["reference"]
            for item in observations
            if item.get("kind") == "paid_pilot" and item.get("reference")
        }
    )
    return {
        "documented_interview_references": interviews,
        "reported_paid_pilot_references": pilots,
    }


def willingness(observation: dict) -> str:
    if observation.get("kind") == "paid_pilot" and observation.get("reference"):
        return "reported_payment"
    if observation.get("kind") == "interview" and observation.get("reference"):
        return "discussed"
    return "insufficient_evidence"


def job_map(fields: dict) -> dict:
    missing = [
        name
        for name in _JOB_FIELDS
        if not isinstance(fields.get(name), str) or not fields[name].strip()
    ]
    if missing:
        return {"outcome": "insufficient_evidence", "missing": missing}
    return {"outcome": "draft", "missing": [], "support_status": "unreviewed"}


def experiment_outcome(*, behaviour: str | None, stop_rule: str | None, owner: str | None) -> str:
    if all(isinstance(value, str) and value.strip() for value in (behaviour, stop_rule, owner)):
        return "specified"
    return "insufficient_evidence"


def outreach_status(*, authorised_to_draft: bool) -> dict:
    """Drafting permission never means a message was sent."""
    return {"sent": False, "draft_allowed": authorised_to_draft}
