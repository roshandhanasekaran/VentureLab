"""In-process handlers for the proposed curriculum and document routes.

These functions are the backend behaviour described in
docs/api-contract-additions.md. They are not mounted on FastAPI. The dashboard
service can call them after it has checked the project ACL.
"""

from venturelab.appraisal import DiscountInputs, Terminal, discount_cash_flows, internal_rate_of_return
from venturelab.documents import DocumentStore, evaluate_fictional_retrieval
from venturelab.fixture_mark import DEMO_FIXTURE_LABEL
from venturelab.skill_tools.decisions import ReceiptLedger

from .experiments import experiment_summary, open_experiment, record_outcome
from .funding import run_funding_scenario
from .learning import AssessmentConfig, attach_artifact, lesson, record_assessment, record_explanation
from .store import ConstraintConflict, CurriculumStore, SuppliedRequirement, VersionConflict


class ApiError(Exception):
    """Typed error body for a future HTTP adapter."""

    def __init__(self, code: str, message: str, *, retryable: bool = False, resource: str | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable
        self.resource = resource

    def body(self) -> dict:
        return {
            "error_code": self.code,
            "message": self.message,
            "retryable": self.retryable,
            "resource": self.resource,
        }


def install_public_curriculum(store: CurriculumStore, project_id: str) -> dict:
    return store.install_public_baseline(project_id)


def read_curriculum(store: CurriculumStore, project_id: str, version: int | None = None) -> dict:
    try:
        return store.snapshot(project_id, version)
    except VersionConflict as exc:
        raise ApiError("not_found", str(exc), resource=project_id) from exc


def add_requirement(store: CurriculumStore, project_id: str, body: dict, *, expected_version: int) -> dict:
    try:
        requirement = SuppliedRequirement(
            body["requirement_id"],
            body["deliverable"],
            body["workflow_id"],
            body["basis"],
            body["source_id"],
            body["locator"],
            body.get("page"),
            body.get("word_limit"),
            body.get("page_limit"),
            body.get("slide_limit"),
            body.get("duration_seconds"),
            tuple(body["permitted_processing"]),
            body["alignment_status"],
        )
        return store.add_supplied_requirement(project_id, requirement, expected_version=expected_version)
    except (KeyError, TypeError) as exc:
        raise ApiError(
            "invalid_requirement", "requirement fields are incomplete", resource=project_id
        ) from exc
    except VersionConflict as exc:
        raise ApiError("version_conflict", str(exc), resource=project_id) from exc
    except ConstraintConflict as exc:
        raise ApiError("constraint_conflict", str(exc), resource=project_id) from exc
    except ValueError as exc:
        raise ApiError("invalid_requirement", str(exc), resource=project_id) from exc


def read_lesson(store: CurriculumStore, project_id: str, concept_id: str) -> dict:
    try:
        return lesson(store, project_id, concept_id)
    except ValueError as exc:
        raise ApiError("not_found", str(exc), resource=concept_id) from exc


def submit_explanation(store: CurriculumStore, project_id: str, concept_id: str, body: str) -> dict:
    try:
        return record_explanation(store, project_id, concept_id, body)
    except ValueError as exc:
        raise ApiError("invalid_explanation", str(exc), resource=concept_id) from exc


def submit_artifact(
    store: CurriculumStore, project_id: str, concept_id: str, artifact_id: str, kind: str
) -> dict:
    try:
        return attach_artifact(store, project_id, concept_id, artifact_id, kind)
    except ValueError as exc:
        raise ApiError("invalid_artifact", str(exc), resource=concept_id) from exc


def submit_assessment(
    store: CurriculumStore,
    project_id: str,
    concept_id: str,
    body: dict,
    *,
    config: AssessmentConfig | None = None,
) -> dict:
    """Ignore any actor in the body. The assessor is the server-side config."""
    try:
        return record_assessment(
            store,
            project_id,
            concept_id,
            mastered=body["mastered"],
            rationale=body["rationale"],
            config=config,
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise ApiError(
            "invalid_assessment",
            str(exc),
            resource=concept_id,
        ) from exc


def submit_experiment(store: CurriculumStore, project_id: str, body: dict) -> dict:
    try:
        return open_experiment(
            store,
            project_id,
            body["experiment_id"],
            hypothesis=body["hypothesis"],
            expected_observation=body["expected_observation"],
            stopping_criterion=body["stopping_criterion"],
            owner=body["owner"],
            fictional=body["fictional"],
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise ApiError("invalid_experiment", str(exc), resource=project_id) from exc


def submit_outcome(store: CurriculumStore, project_id: str, experiment_id: str, body: dict) -> dict:
    try:
        return record_outcome(
            store,
            project_id,
            experiment_id,
            evidence_kind=body["evidence_kind"],
            observation=body["observation"],
            reference_id=body.get("reference_id"),
            refutes=body.get("refutes", False),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise ApiError("invalid_outcome", str(exc), resource=experiment_id) from exc


def read_experiments(store: CurriculumStore, project_id: str) -> dict:
    return experiment_summary(store, project_id)


def submit_funding_scenario(
    store: CurriculumStore, project_id: str, body: dict, *, receipt_ledger: ReceiptLedger | None = None
) -> dict:
    try:
        return run_funding_scenario(
            store,
            project_id,
            body["scenario_id"],
            currency=body["currency"],
            opening_cash=body["opening_cash"],
            minimum_buffer=body["minimum_buffer"],
            milestones=body["milestones"],
            candidates=body.get("candidates", []),
            schedule_start=body.get("schedule_start"),
            receipt_ledger=receipt_ledger,
            fictional=body["fictional"],
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise ApiError("invalid_scenario", str(exc), resource=project_id) from exc


def appraise(body: dict) -> dict:
    """Run DCF or IRR from explicit inputs. Cash flows are strings, not floats."""
    method = body.get("method")
    try:
        if method == "dcf":
            terminal = body["terminal"]
            result = discount_cash_flows(
                DiscountInputs(
                    body["currency"],
                    body["period"],
                    body["discount_rate_per_period"],
                    body["cash_flow_basis"],
                    body["time_zero_investment"],
                    tuple(body["period_end_cash_flows"]),
                    Terminal(
                        terminal["kind"],
                        terminal.get("amount"),
                        terminal.get("next_cash_flow"),
                        terminal.get("growth_rate_per_period"),
                    ),
                    body.get("minor_unit"),
                )
            )
            return {
                "method": "dcf",
                "currency": result.currency,
                "period": result.period,
                "cash_flow_basis": result.cash_flow_basis,
                "npv": format(result.npv, "f"),
                "npv_exact": format(result.npv_exact, "f"),
                "npv_rounded": None if result.npv_rounded is None else format(result.npv_rounded, "f"),
                "terminal_value_at_horizon": format(result.terminal_value_at_horizon, "f"),
                "rounding": result.rounding,
                "assumptions": list(result.assumptions),
            }
        if method == "irr":
            result = internal_rate_of_return(
                body["time_zero_investment"], tuple(body["period_end_cash_flows"])
            )
            return {
                "method": "irr",
                "status": result.status,
                "rates": [format(rate, "f") for rate in result.rates],
                "sign_changes": result.sign_changes,
                "candidates_may_be_incomplete": result.candidates_may_be_incomplete,
                "assumptions": list(result.assumptions),
            }
    except (KeyError, TypeError, ValueError) as exc:
        raise ApiError("invalid_appraisal", str(exc)) from exc
    raise ApiError("invalid_appraisal", "method must be dcf or irr")


def upload_document(store: DocumentStore, project_id: str, *, data: bytes, body: dict) -> dict:
    try:
        stored = store.upload(
            project_id,
            data,
            media_type=body["media_type"],
            category=body["category"],
            fictional=body["fictional"],
            permitted_processing=tuple(body["permitted_processing"]),
            filename=body.get("filename"),
            document_id=body.get("document_id"),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise ApiError("invalid_document", str(exc), resource=project_id) from exc
    return {
        "project_id": stored.project_id,
        "document_id": stored.document_id,
        "version": stored.version,
        "content_hash": stored.content_hash,
        "category": stored.category,
        "fictional": stored.fictional,
        "demo_label": stored.demo_label,
        "extraction_status": stored.extraction_status,
        "capability_note": stored.capability_note,
        "chunk_count": stored.chunk_count,
        "permitted_processing": list(stored.permitted_processing),
        "replayed": stored.replayed,
    }


def query_documents(store: DocumentStore, project_id: str, body: dict) -> dict:
    try:
        found = store.search(
            project_id,
            body["query"],
            destination=body["destination"],
            k=body.get("k", 5),
            category=body.get("category"),
            document_id=body.get("document_id"),
            version=body.get("version"),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise ApiError("invalid_query", str(exc), resource=project_id) from exc
    return {
        "allowed": [
            {
                "document_id": hit.document_id,
                "version": hit.version,
                "locator": hit.locator,
                "page": hit.page,
                "text": hit.text,
                "category": hit.category,
                "fictional": hit.fictional,
                "demo_label": hit.demo_label,
                "extraction_quality": hit.extraction_quality,
            }
            for hit in found.allowed
        ],
        "withheld": [
            {
                "document_id": item.document_id,
                "version": item.version,
                "locator": item.locator,
                "category": item.category,
            }
            for item in found.withheld
        ],
    }


def evaluate_retrieval(store: DocumentStore, project_id: str) -> dict:
    reports = tuple(_public_question(item) for item in evaluate_fictional_retrieval(store, project_id))
    return {
        "project_id": project_id,
        "fictional": True,
        "demo_label": DEMO_FIXTURE_LABEL,
        "questions": reports,
    }


def _public_question(item: dict) -> dict:
    body = dict(item)
    if "recall" in body:
        body["recall"] = str(body["recall"])
        body["reciprocal_rank"] = str(body["reciprocal_rank"])
        body["disclosed_out_of_scope"] = [
            {
                "project_id": key.project_id,
                "source_id": key.source_id,
                "version": key.version,
                "locator": key.locator,
            }
            for key in body["disclosed_out_of_scope"]
        ]
        body["fictional_hits"] = list(body["fictional_hits"])
        body["demo_labels"] = list(body["demo_labels"])
    if "withheld_documents" in body:
        body["withheld_documents"] = list(body["withheld_documents"])
    return body
