"""Local analytical procedures over operator-supplied records."""

from collections import defaultdict
from decimal import Decimal
from typing import Literal

from pydantic import Field

from venturelab.contracts.base import Amount, Id, StrictModel, Text
from venturelab.review import MarketScope, market_size


class Exercise(StrictModel):
    fixture: bool = False


class Requirement(StrictModel):
    deliverable: Text
    source: Text | None = None
    locator: Text | None = None
    applicability: Literal["cohort", "public_programme", "practice"]
    word_limit: int | None = Field(default=None, gt=0)


class Intake(Exercise):
    project: Text
    objective: Text
    geography: Text
    requirements: list[Requirement]

    def evaluate(self):
        groups = defaultdict(list)
        for item in self.requirements:
            groups[item.deliverable].append(item)
        mapping = []
        for name, entries in groups.items():
            cohort = [r for r in entries if r.applicability == "cohort" and r.source and r.locator]
            limits = {r.word_limit for r in cohort if r.word_limit is not None}
            status = "conflict" if len(limits) > 1 else "confirmed" if cohort else "provisional"
            mapping.append(
                {
                    "deliverable": name,
                    "alignment": status,
                    "word_limit": next(iter(limits)) if len(limits) == 1 else None,
                    "sources": [r.model_dump() for r in entries],
                }
            )
        return {
            "project": self.project,
            "objective": self.objective,
            "geography": self.geography,
            "curriculum_map": mapping,
            "clarification_needed": [r["deliverable"] for r in mapping if r["alignment"] != "confirmed"],
        }


class Trial(StrictModel):
    environment: Literal["simulation", "laboratory", "deployment"]
    metric: Text
    measurement: Text
    baseline: Text | None = None
    source: Text | None = None


class Feasibility(Exercise):
    mechanism: Text
    trials: list[Trial]

    def evaluate(self):
        field = [t for t in self.trials if t.environment == "deployment" and t.source and t.baseline]
        return {
            "mechanism": self.mechanism,
            "trials": [t.model_dump() for t in self.trials],
            "comparable_field_records": len(field),
            "trl": None,
            "next_check": "Verify the cited field measurements and baseline."
            if field
            else "Measure a deployment against a defined baseline.",
        }


class Market(Exercise):
    geography: Text
    segment: Text
    buyer_role: Text
    buying_unit: Text
    currency: Text
    year: int
    total_units: int
    serviceable_units: int
    channel_reach: int
    sales_capacity: int
    deployment_capacity: int
    conversion: Amount
    annual_price: Amount
    assumptions_version: Id
    alternatives: list[Text]
    input_sources: dict[str, str] = Field(default_factory=dict)

    def evaluate(self):
        spec = {
            k: getattr(self, k)
            for k in type(self).model_fields
            if k not in {"fixture", "alternatives", "input_sources"}
        }
        scope = MarketScope(**{key: spec.pop(key) for key in MarketScope.__dataclass_fields__})
        estimate = market_size(scope, **spec)
        return {
            "scope": vars(scope),
            "assumptions_version": self.assumptions_version,
            "alternatives": self.alternatives,
            "obtainable_units": estimate.obtainable_units,
            "annual_tam": str(estimate.annual_tam),
            "annual_sam": str(estimate.annual_sam),
            "annual_som_run_rate": str(estimate.annual_som_run_rate),
        }


class Post(StrictModel):
    origin: Id
    link: Text
    theme: Text
    kind: Literal["first_hand", "promotional", "opinion", "repost"]


class SignalRelation(StrictModel):
    relationship_type: Text
    procurement_kind: Text | None = None
    procurement_evidence: Text | None = None
    document_kind: Text | None = None


class Signals(Exercise):
    posts: list[Post]
    relationships: list[SignalRelation] = Field(default_factory=list)

    def evaluate(self):
        from venturelab.skill_tools.origin import independent_origins

        summary = independent_origins([post.model_dump() for post in self.posts])
        clusters = defaultdict(set)
        for post in self.posts:
            clusters[post.theme].add(post.origin.strip())
        return {
            "capture_count": summary["capture_count"],
            "origin_count": summary["origin_count"],
            "themes": {k: sorted(v) for k, v in clusters.items()},
            "posts": [p.model_dump() for p in self.posts],
            "interpretation": "Candidate hypotheses for primary discovery",
        }


class Observation(StrictModel):
    role: Literal["user", "buyer", "approver", "gatekeeper"]
    kind: Literal["interview", "social", "simulated", "paid_pilot"]
    reference: Text | None = None
    insight: Text


class Discovery(Exercise):
    segment: Text
    observations: list[Observation]
    questions: list[Text] | None = Field(default=None, min_length=1, max_length=25)

    def evaluate(self):
        interviews = {r.reference for r in self.observations if r.kind == "interview" and r.reference}
        pilots = {r.reference for r in self.observations if r.kind == "paid_pilot" and r.reference}
        return {
            "segment": self.segment,
            "discovery_records": [o.model_dump() for o in self.observations],
            "documented_interview_references": sorted(interviews),
            "reported_paid_pilot_references": sorted(pilots),
            "missing_roles": sorted(
                {"user", "buyer", "approver", "gatekeeper"} - {o.role for o in self.observations}
            ),
            "interview_guide": self.questions
            or [
                "When did this problem last occur?",
                "What did you do, and what did it cost?",
                "Who approved the spend and how long did procurement take?",
                "What commitment of time, data, or money did you make last time?",
                "What is the next step, and who has to agree before it happens?",
            ],
        }


class IPRecord(StrictModel):
    family: Text
    jurisdiction: Text
    reported_status: Literal["application", "grant", "expired", "unknown"]
    source: Text
    owner: Text | None = None


class IntellectualProperty(Exercise):
    records: list[IPRecord]

    def evaluate(self):
        return {
            "records": [r.model_dump() for r in self.records],
            "families": sorted({r.family for r in self.records}),
            "ownership_to_check": sorted({r.family for r in self.records if r.owner is None}),
            "application_records": sum(r.reported_status == "application" for r in self.records),
            "grant_records": sum(r.reported_status == "grant" for r in self.records),
            "freedom_to_operate": "requires specialist review",
        }


class Route(StrictModel):
    channel: Text
    qualified_buyers: int = Field(ge=0, le=10**8)
    conversion: Amount = Field(le=Decimal(1))
    deployment_limit: int = Field(ge=0, le=10**8)
    sale_months: int = Field(gt=0, le=120)


class Strategy(Exercise):
    segment: Text
    horizon_months: int = Field(gt=0, le=120)
    routes: list[Route] = Field(min_length=1)

    def evaluate(self):
        candidates = []
        for r in self.routes:
            signed = int(r.qualified_buyers * r.conversion) if r.sale_months <= self.horizon_months else 0
            candidates.append(
                {
                    "channel": r.channel,
                    "starts": min(signed, r.deployment_limit),
                    "sale_months": r.sale_months,
                    "assumptions": r.model_dump(mode="json"),
                }
            )
        ranked = sorted(candidates, key=lambda r: (-r["starts"], r["sale_months"], r["channel"]))
        return {
            "segment": self.segment,
            "routes": ranked,
            "provisional_route": ranked[0]["channel"] if ranked[0]["starts"] else None,
            "experiment": "Test buyer access, conversion and procurement timing for the leading route.",
        }
