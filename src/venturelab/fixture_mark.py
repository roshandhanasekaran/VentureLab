"""Visible label for outputs that are not observed evidence."""

DEMO_FIXTURE_LABEL = "DEMO / FIXTURE"


def fixture_mark(fictional: bool) -> str | None:
    """Return the literal demo label when the output is fictional."""
    if type(fictional) is not bool:
        raise ValueError("fictional must be a boolean")
    return DEMO_FIXTURE_LABEL if fictional else None
