"""Curriculum map and Roshan's own notes.

Word limits stay null until a project pack is supplied. Saving an explanation
does not mark the concept mastered unless he explicitly says he understands it.
Generated artifacts never set that flag.
"""

from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from venturelab.finance import finance_fixture
from venturelab.finance.presentation import DEMO_LABEL
from venturelab.storage.orm import LearningNoteRow
from venturelab.util import utcnow

CURRICULUM_PATH = Path(__file__).resolve().parents[2] / "configs" / "curriculum_map.json"


def load_curriculum() -> dict:
    document = json.loads(CURRICULUM_PATH.read_text(encoding="utf-8"))
    for entry in document["entries"]:
        entry["word_limit"] = entry.get("word_limit")
        entry["slide_limit"] = entry.get("slide_limit")
        entry["locator"] = entry.get("locator")
        if entry.get("alignment_status") != "provisional":
            entry["alignment_status"] = "provisional"
    return document


def learning_view(session: Session) -> dict:
    curriculum = load_curriculum()
    notes = {row.concept: row for row in session.scalars(select(LearningNoteRow)).all()}
    entries = []
    for entry in curriculum["entries"]:
        note = notes.get(entry["concept"])
        entries.append(
            {
                **entry,
                "explanation": "" if note is None else note.explanation,
                "understands": False if note is None else bool(note.understands),
                "mastered_by_artifact": False,
            }
        )
    example = finance_fixture()
    return {
        "source_note": curriculum["source_note"],
        "official_source_id": curriculum["official_source_id"],
        "assisted_handoff": curriculum.get("assisted_handoff"),
        "entries": entries,
        "worked_example": {
            "data_class": "fixture",
            "demo_label": DEMO_LABEL,
            "fictional": True,
            "presented_as_research": False,
            "concept": "Supplemental finance",
            "first_year_net_benefit_gbp": example["customer"]["first_year_net_benefit"],
            "first_year_roi": example["customer"]["first_year_roi"],
            "vendor_operating_result_gbp": example["year_one_vendor"]["flows"]["operating_result"],
            "vendor_operating_cash_movement_gbp": example["year_one_vendor"]["flows"][
                "operating_cash_movement"
            ],
            "note": (
                "Fictional worked example from the stored finance functions. "
                "Cash movement is not the same figure as the operating result. "
                "Word limit: not supplied."
            ),
            "word_limit": None,
        },
    }


def save_note(session: Session, concept: str, explanation: str, understands: bool) -> dict:
    known = {entry["concept"] for entry in load_curriculum()["entries"]}
    if concept not in known:
        from venturelab.errors import NotFound

        raise NotFound(f"curriculum concept {concept}")
    row = session.get(LearningNoteRow, concept)
    if row is None:
        row = LearningNoteRow(
            concept=concept,
            explanation=explanation,
            understands=bool(understands),
            updated_at=utcnow(),
        )
        session.add(row)
    else:
        row.explanation = explanation
        row.understands = bool(understands)
        row.updated_at = utcnow()
    session.flush()
    return {
        "concept": row.concept,
        "explanation": row.explanation,
        "understands": row.understands,
        "mastered_by_artifact": False,
        "word_limit": None,
        "alignment_status": "provisional",
    }
