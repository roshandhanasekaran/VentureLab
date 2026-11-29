"""Public EnterpriseTECH preparation map. Numeric limits stay empty.

The source is the Cambridge Judge Business School programme page retrieved on
29 November 2026. Theme titles and the assessment sentence are short quotations.
Workflow ids are VentureLab preparation links. They are not a university rubric,
and no private project pack has been supplied.

https://www.jbs.cam.ac.uk/entrepreneurship/programmes/enterprisetech/schedule/
"""

from dataclasses import asdict, dataclass

OFFICIAL_SOURCE_ID = "S17"
PUBLIC_URL = "https://www.jbs.cam.ac.uk/entrepreneurship/programmes/enterprisetech/schedule/"
RETRIEVED_ON = "2026-11-29"
ASSESSMENT_QUOTATION = (
    "Assessments are a commercial feasibility report, a video infomercial "
    "as well as your pitch and pitch deck."
)


@dataclass(frozen=True)
class EvidenceNote:
    role: str
    source_id: str | None
    locator: str | None
    quotation: str | None
    note: str
    supports_numeric_limit: bool = False


@dataclass(frozen=True)
class ConceptSpec:
    concept_id: str
    title: str
    workflow_id: str
    learning_output: str
    locator: str | None
    alignment_status: str
    basis: str
    method: str
    uncertainty: str
    defend_prompt: str
    calculation_kind: str
    evidence: tuple[EvidenceNote, ...]


@dataclass(frozen=True)
class RequirementSpec:
    requirement_id: str
    deliverable: str
    workflow_id: str
    locator: str


def _theme(title: str) -> str:
    return f"section:The lecture curriculum/theme:{title}"


def _note(title: str, note: str) -> tuple[EvidenceNote, ...]:
    return (
        EvidenceNote(
            "public_theme",
            OFFICIAL_SOURCE_ID,
            _theme(title),
            title,
            note,
        ),
    )


CONCEPTS: tuple[ConceptSpec, ...] = (
    ConceptSpec(
        "entrepreneurship",
        "Venturing into entrepreneurship: beginners notes",
        "venturelab-intake",
        "Opportunity thesis and commercialisation options",
        _theme("Venturing into entrepreneurship: beginners notes"),
        "provisional",
        "public_programme",
        "The public theme introduces entrepreneurial foundations and the commercial potential of the work. "
        "This preparation step states the decision, the invention, and the missing information.",
        "No project pack or marking rubric has been supplied. A public theme is not evidence about one invention.",
        "Why might this technology create customer value, and what missing evidence would make that untrue?",
        "none",
        _note(
            "Venturing into entrepreneurship: beginners notes",
            "The page describes this opening theme. It does not give a word, page, or slide limit.",
        ),
    ),
    ConceptSpec(
        "team-dynamics",
        "Team dynamics in early-stage ventures",
        "venturelab-learning",
        "Responsibilities, working agreement, and decision log",
        _theme("Team dynamics in early-stage ventures"),
        "provisional",
        "public_programme",
        "The public theme covers goals, expectations, collaboration, decision-making, and constructive conflict. "
        "The preparation output is a responsibility list and a decision log.",
        "No team pack has been supplied, so names, roles, and disagreements stay empty.",
        "How should this team allocate the work, and what would count as a resolved disagreement?",
        "none",
        _note(
            "Team dynamics in early-stage ventures",
            "The page describes teamwork under uncertainty. It does not name this cohort's team.",
        ),
    ),
    ConceptSpec(
        "opportunity-evaluation",
        "From technology to opportunity: evaluating early-stage ideas",
        "venturelab-market-sizing",
        "Market, customer, and competitor evidence",
        _theme("From technology to opportunity: evaluating early-stage ideas"),
        "provisional",
        "public_programme",
        "The public theme describes structured market research: target customers, needs, competitors, "
        "and data on market size, growth, and trends. Keep known, assumed, and uncertain items separate.",
        "No customer counts, prices, or competitor sources were supplied with this configuration.",
        "What is known, what is assumed, and which source would change the segment decision?",
        "none",
        _note(
            "From technology to opportunity: evaluating early-stage ideas",
            "The page names the research topics. It does not supply this project's market figures.",
        ),
    ),
    ConceptSpec(
        "intellectual-property",
        "From lab notebook to IP strategy: protecting and positioning your innovation",
        "venturelab-ip",
        "Preliminary landscape and ownership questions",
        _theme("From lab notebook to IP strategy: protecting and positioning your innovation"),
        "provisional",
        "public_programme",
        "The public theme covers patents, trademarks, copyrights, and trade secrets as they relate to "
        "competitive advantage and investment readiness. The output is a screening list, not a clearance.",
        "No patent, owner, or licence record has been supplied.",
        "What protection might exist, what is unresolved, and which record would change that answer?",
        "none",
        _note(
            "From lab notebook to IP strategy: protecting and positioning your innovation",
            "The page lists IP topics. It does not state that any right has been granted for this project.",
        ),
    ),
    ConceptSpec(
        "business-models",
        "Business models, customers & market fit",
        "venturelab-strategy",
        "Value proposition, model, and experiments",
        _theme("Business models, customers & market fit"),
        "provisional",
        "public_programme",
        "The public theme points to the Business Model Canvas, customer discovery, and product-market fit "
        "as something a venture iterates toward. Keep the user, the buyer, and the beneficiary distinct.",
        "No interviews or paid pilots have been supplied. A canvas is not evidence that customers pay.",
        "Who uses the solution, who pays, and what observation would show that the model is wrong?",
        "none",
        _note(
            "Business models, customers & market fit",
            "The page names the theme. It does not report a customer interview for this project.",
        ),
    ),
    ConceptSpec(
        "routes-to-market",
        "Routes to market, marketing & message",
        "venturelab-strategy",
        "Channels, procurement, and pricing tests",
        _theme("Routes to market, marketing & message"),
        "provisional",
        "public_programme",
        "The public theme covers how investors and partners look at an opportunity, a marketing plan, "
        "and a clear value message. Record a channel only with a source or an explicit assumption.",
        "No procurement path or channel evidence has been supplied.",
        "How could a customer actually adopt this, and which assumption does that path depend on?",
        "none",
        _note(
            "Routes to market, marketing & message",
            "The page describes the theme. It does not choose a channel for this project.",
        ),
    ),
    ConceptSpec(
        "investor-readiness",
        "Investor readiness: funding strategy, pitching, and term sheets",
        "venturelab-funding",
        "Milestones, funding uses, and pitch",
        _theme("Investor readiness: funding strategy, pitching, and term sheets"),
        "provisional",
        "public_programme",
        "The public theme describes funding strategy, investor questions, and the evidence and milestones "
        "that would make a venture investable. Candidate interest is not a commitment.",
        "No investor, grant award, valuation, or term sheet has been supplied.",
        "Which milestone would funding pay for, and what evidence is still missing?",
        "none",
        _note(
            "Investor readiness: funding strategy, pitching, and term sheets",
            "The page describes investor readiness. It does not report interest in this project.",
        ),
    ),
    ConceptSpec(
        "venture-progression",
        "Beyond EnterpriseTECH: pathways, stories & progression",
        "venturelab-review",
        "Next experiments and a proceed, pivot, validate, or stop recommendation",
        _theme("Beyond EnterpriseTECH: pathways, stories & progression"),
        "provisional",
        "public_programme",
        "The public theme is about pathways after the programme, including fellowships and accelerators. "
        "The preparation decision is to proceed, pivot, validate further, or stop.",
        "A public mention of fellowships is not an award or a statement of eligibility for this team.",
        "Should the team proceed, pivot, validate further, or stop, and what would change that?",
        "none",
        _note(
            "Beyond EnterpriseTECH: pathways, stories & progression",
            "The page mentions follow-on pathways. It does not award one.",
        ),
    ),
    ConceptSpec(
        "supplemental-finance",
        "Supplemental finance",
        "venturelab-finance",
        "Customer value, cash flow, and scenarios",
        None,
        "unmapped",
        "practice",
        "This is a VentureLab exercise, not a named public assessment. Explain the formula, the units, "
        "the timing, and the difference between cash and earned revenue.",
        "The worked numbers are the fictional Predictive Building Controls fixture, not measured performance. "
        "The public page mentions financial literacy and does not state this formula.",
        "Which cost belongs in the denominator, and what assumption would reverse your recommendation?",
        "fictional_customer_fixture",
        (
            EvidenceNote(
                "public_context",
                OFFICIAL_SOURCE_ID,
                "section:Project-based teamwork",
                None,
                "The teamwork section says the programme includes financial and economic literacy. "
                "That sentence is context, not a formula or an assessed limit.",
            ),
        ),
    ),
)

REQUIREMENTS: tuple[RequirementSpec, ...] = (
    RequirementSpec(
        "req-report",
        "commercial feasibility report",
        "venturelab-publish",
        "section:Programme Finale and assessments",
    ),
    RequirementSpec(
        "req-video",
        "video infomercial",
        "venturelab-publish",
        "section:Programme Finale and assessments",
    ),
    RequirementSpec(
        "req-pitch",
        "pitch",
        "venturelab-publish",
        "section:Programme Finale and assessments",
    ),
    RequirementSpec(
        "req-deck",
        "pitch deck",
        "venturelab-publish",
        "section:Programme Finale and assessments",
    ),
)

PUBLIC_SOURCE = {
    "official_source_id": OFFICIAL_SOURCE_ID,
    "publisher": "Cambridge Judge Business School",
    "title": "Curriculum - The EnterpriseTECH programme",
    "url": PUBLIC_URL,
    "retrieved_on": RETRIEVED_ON,
    "private_pack": "not_supplied",
    "programme_dates_are_assignment_deadlines": False,
    "programme_dates": (
        {"cohort": "19", "dates": "6 October-9 December 2026", "application_deadline": "Closed"},
        {"cohort": "20", "dates": "26 January-14 April 2027", "application_deadline": "Closed"},
    ),
    "programme_structure": (
        "Programme Launch",
        "40-hour lecture and workshop intensive",
        "project research phase, including market research",
        "three supervisions",
        "assignment preparation, submission, and pitching at the Programme Finale",
    ),
    "task_paraphrase": (
        "The public page says the team assesses the commercial potential of the technology "
        "and identifies plausible routes to market."
    ),
    "assessment_quotation": ASSESSMENT_QUOTATION,
    "endorsement": "none",
}


def public_source_payload() -> dict:
    """JSON-ready copy of the cited public source. Limits are not included."""
    payload = dict(PUBLIC_SOURCE)
    payload["programme_dates"] = [dict(item) for item in PUBLIC_SOURCE["programme_dates"]]
    payload["programme_structure"] = list(PUBLIC_SOURCE["programme_structure"])
    return payload


def concept_payload(spec: ConceptSpec) -> dict:
    body = asdict(spec)
    body["evidence"] = [asdict(item) for item in spec.evidence]
    return body
