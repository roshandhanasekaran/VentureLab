"""UKRI, CORDIS, Crossref and OpenAlex parsers.

The shapes below were checked against public responses on 29 November 2026
for UKRI search and CORDIS search. Crossref and OpenAlex follow their
published work objects. A parsed record is metadata. It does not mark the
full text as read, and a UKRI fund value is not stored as the total cost.
"""

from __future__ import annotations

import json
import re
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import urlencode

from venturelab.contracts import Source, SourceChunk
from venturelab.contracts.base import SourceRef
from venturelab.research.consortium import ConsortiumDraft, OrganisationDraft, StoredConsortium, materialise
from venturelab.research.identity import canonical_url, safe_id, sha256_hex
from venturelab.research.store import ResearchStore, write_blob

_MAX = 5


def parse_ukri(payload: dict) -> tuple[ConsortiumDraft, ...]:
    projects = payload.get("project")
    if isinstance(projects, list):
        return _parse_ukri_projects(projects)
    bean = payload.get("facetedSearchResultBean")
    results = bean.get("results") if isinstance(bean, dict) else payload.get("results")
    drafts = []
    for item in _dicts(results)[:_MAX]:
        composition = item.get("projectComposition")
        if not isinstance(composition, dict):
            continue
        project = composition.get("project") if isinstance(composition.get("project"), dict) else {}
        title = _text(project.get("title"))
        external_id = _text(project.get("grantReference")) or _text(project.get("id"))
        if not title or not external_id:
            continue
        fund = project.get("fund") if isinstance(project.get("fund"), dict) else {}
        funder = fund.get("funder") if isinstance(fund.get("funder"), dict) else {}
        lead = composition.get("leadResearchOrganisation")
        lead = lead if isinstance(lead, dict) else {}
        organisations: list[OrganisationDraft] = []
        lead_name = _text(lead.get("name"))
        if lead_name:
            organisations.append(
                OrganisationDraft(
                    lead_name,
                    _text(lead.get("id")) or None,
                    "research_organisation",
                    _country(lead.get("address")),
                    "coordinator",
                    "leadResearchOrganisation.name",
                    lead_name,
                )
            )
        organisations.extend(_ukri_roles(composition))
        funder_name = _text(funder.get("name"))
        if funder_name:
            amount = _decimal(fund.get("valuePounds"))
            organisations.append(
                OrganisationDraft(
                    funder_name,
                    _text(funder.get("id")) or None,
                    "funder",
                    None,
                    "funder",
                    "fund.valuePounds" if amount is not None else "fund.funder.name",
                    _amount(amount, "GBP") if amount is not None else funder_name,
                )
            )
        reference = _text(project.get("grantReference"))
        url = (
            "https://gtr.ukri.org/projects?" + urlencode({"ref": reference})
            if reference
            else _https(_text(project.get("resourceUrl")))
        )
        drafts.append(
            ConsortiumDraft(
                "ukri",
                external_id,
                title,
                _text(project.get("abstractText")),
                url,
                funder_name or None,
                None,
                _country(lead.get("address")),
                _epoch_date(fund.get("start")),
                _epoch_date(fund.get("end")),
                _decimal(fund.get("valuePounds")),
                "GBP" if _decimal(fund.get("valuePounds")) is not None else None,
                None,
                None,
                _text(fund.get("type")) or None,
                tuple(organisations),
            )
        )
    return tuple(drafts)


def parse_cordis(payload: dict) -> tuple[ConsortiumDraft, ...]:
    content = payload.get("content") if isinstance(payload.get("content"), dict) else {}
    hits = content.get("hits")
    if not isinstance(hits, list):
        older = payload.get("hits") if isinstance(payload.get("hits"), dict) else {}
        hits = older.get("hit")
    drafts = []
    for hit in _dicts(hits)[:_MAX]:
        project = hit.get("source") if isinstance(hit.get("source"), dict) else hit.get("project")
        project = project if isinstance(project, dict) else hit
        external_id = _text(project.get("id")) or _text(project.get("rcn"))
        title = _text(project.get("title"))
        if not external_id or not title:
            continue
        organisations = _cordis_organisations(project)
        programme = next(
            (
                _text(item.get("frameworkProgramme"))
                for item in _associations(project)
                if item.get("contenttype") == "programme" and _text(item.get("frameworkProgramme"))
            ),
            "",
        )
        coordinator = next((item for item in organisations if item.role == "coordinator"), None)
        drafts.append(
            ConsortiumDraft(
                "cordis",
                external_id,
                title,
                _text(project.get("objective")),
                f"https://cordis.europa.eu/project/id/{external_id}",
                None,
                programme or None,
                coordinator.location if coordinator else None,
                _iso_date(project.get("startDate")),
                _iso_date(project.get("endDate")),
                _decimal(project.get("ecMaxContribution")),
                "EUR" if _decimal(project.get("ecMaxContribution")) is not None else None,
                _decimal(project.get("totalCost")),
                "EUR" if _decimal(project.get("totalCost")) is not None else None,
                None,
                tuple(organisations),
            )
        )
    return tuple(drafts)


def parse_crossref(payload: dict) -> tuple[dict, ...]:
    message = payload.get("message") if isinstance(payload.get("message"), dict) else {}
    records = []
    for item in _dicts(message.get("items"))[:_MAX]:
        doi = _text(item.get("DOI"))
        titles = item.get("title") if isinstance(item.get("title"), list) else [item.get("title")]
        title = _text(next((part for part in titles if _text(part)), ""))
        url = _text(item.get("URL")) or (f"https://doi.org/{doi}" if doi else "")
        if not title or not url:
            continue
        issued = item.get("issued") if isinstance(item.get("issued"), dict) else {}
        records.append(
            {
                "provider": "crossref",
                "identifier": doi or url,
                "title": title,
                "url": url,
                "publisher": _text(item.get("publisher")) or None,
                "published_on": _crossref_date(issued.get("date-parts")),
                "text": _plain(_text(item.get("abstract"))) or title,
                "full_text": bool(_text(item.get("abstract"))),
            }
        )
    return tuple(records)


def parse_openalex(payload: dict) -> tuple[dict, ...]:
    records = []
    for item in _dicts(payload.get("results"))[:_MAX]:
        title = _text(item.get("display_name"))
        url = _text(item.get("doi")) or _text(item.get("id"))
        if not title or not url:
            continue
        abstract = _inverted_abstract(item.get("abstract_inverted_index"))
        records.append(
            {
                "provider": "openalex",
                "identifier": _text(item.get("id")) or url,
                "title": title,
                "url": url,
                "publisher": None,
                "published_on": _iso_date(item.get("publication_date")),
                "text": abstract or title,
                "full_text": bool(abstract),
            }
        )
    return tuple(records)


PARSERS = {
    "ukri": parse_ukri,
    "cordis": parse_cordis,
    "crossref": parse_crossref,
    "openalex": parse_openalex,
}


def ingest_public_payload(
    store: ResearchStore,
    data_root: Path,
    *,
    project_id: str,
    adapter_id: str,
    payload: dict,
    retrieved_at: datetime,
    data_label: str = "real",
) -> tuple[StoredConsortium, ...]:
    """Store parsed public metadata. The original page is not marked as opened."""
    if adapter_id in {"crossref", "openalex"}:
        for record in PARSERS[adapter_id](payload):
            _store_metadata(
                store,
                data_root,
                project_id=project_id,
                record=record,
                retrieved_at=retrieved_at,
                data_label=data_label,
            )
        return ()
    stored = []
    for draft in PARSERS[adapter_id](payload):
        source, locator = _store_project(
            store,
            data_root,
            project_id=project_id,
            draft=draft,
            retrieved_at=retrieved_at,
            data_label=data_label,
        )
        stored.append(materialise(store, project_id=project_id, draft=draft, source=source, locator=locator))
    return tuple(stored)


def _store_project(
    store: ResearchStore,
    data_root: Path,
    *,
    project_id: str,
    draft: ConsortiumDraft,
    retrieved_at: datetime,
    data_label: str = "real",
) -> tuple[Source, str]:
    """Store the project excerpt. The project start date is not a publication date."""
    return _store_passages(
        store,
        data_root,
        project_id=project_id,
        provider=draft.provider,
        url=draft.url,
        title=draft.title,
        passages=_retained_passages(draft),
        source_type=f"{draft.provider}_project",
        published_on=None,
        retrieved_at=retrieved_at,
        full_text_locator="abstract" if draft.summary else None,
        data_label=data_label,
    )


def _store_metadata(
    store, data_root, *, project_id: str, record: dict, retrieved_at: datetime, data_label: str = "real"
) -> None:
    _store_text(
        store,
        data_root,
        project_id=project_id,
        provider=record["provider"],
        url=record["url"],
        title=record["title"],
        text=record["text"],
        locator="abstract" if record["full_text"] else "title",
        source_type=f"{record['provider']}_work",
        published_on=record["published_on"],
        retrieved_at=retrieved_at,
        full_text=False,
        data_label=data_label,
    )


def _retained_passages(draft: ConsortiumDraft) -> tuple[tuple[str, str], ...]:
    """Fields kept from a project record. People, streets and VAT numbers are not included."""
    primary = "abstract" if draft.summary else "title"
    rows = [(primary, draft.summary or draft.title)]
    seen = {primary}
    for organisation in draft.organisations:
        if organisation.evidence_field and organisation.evidence_field not in seen:
            seen.add(organisation.evidence_field)
            rows.append((organisation.evidence_field, organisation.evidence_text or organisation.name))
    for field, value in _money_fields(draft):
        if field not in seen:
            seen.add(field)
            rows.append((field, value))
    return tuple(rows)


def _money_fields(draft: ConsortiumDraft) -> tuple[tuple[str, str], ...]:
    if draft.provider == "cordis":
        rows = []
        if draft.grant_contribution is not None:
            rows.append(("ecMaxContribution", _amount(draft.grant_contribution, draft.grant_currency)))
        if draft.total_cost is not None:
            rows.append(("totalCost", _amount(draft.total_cost, draft.total_currency)))
        return tuple(rows)
    if draft.provider == "ukri" and draft.total_cost is not None:
        return (
            ("participantValues.participant.projectCost", _amount(draft.total_cost, draft.total_currency)),
        )
    return ()


def _amount(value: Decimal | None, currency: str | None) -> str:
    if value is None:
        return ""
    text = format(value, "f")
    return f"{text} {currency}".strip() if currency else text


def _store_passages(
    store,
    data_root,
    *,
    project_id: str,
    provider: str,
    url: str,
    title: str,
    passages: tuple[tuple[str, str], ...],
    source_type: str,
    published_on: date | None,
    retrieved_at: datetime,
    full_text_locator: str | None,
    data_label: str = "real",
) -> tuple[Source, str]:
    body = json.dumps(
        [{"locator": locator, "text": text} for locator, text in passages], sort_keys=True
    ).encode()
    digest = sha256_hex(body)
    canonical = canonical_url(url)
    source_id = safe_id("src-", f"{provider}:{canonical}")
    source = Source(
        schema_version=1,
        project_id=project_id,
        source_id=source_id,
        version=1,
        url=url,
        original_file_id=safe_id("blob-", digest),
        publisher=provider,
        title=title,
        published_on=published_on,
        retrieved_at=retrieved_at,
        content_hash=digest,
        source_type=source_type,
        access_status="partial",
        permitted_processing=["local"],
        data_label=data_label,
        independent_origin_id=safe_id("origin-", canonical),
    )
    chunks = tuple(
        SourceChunk(
            schema_version=1,
            project_id=project_id,
            chunk_id=safe_id("chk-", f"{source_id}:1:{locator}"),
            source=SourceRef(source_id=source_id, version=1, locator=locator),
            text=text,
            extraction_quality="complete" if locator == full_text_locator else "partial",
        )
        for locator, text in passages
    )
    stored, _chunks = store.save_capture(
        source,
        chunks,
        canonical_url=canonical,
        access_reason="Normalised field capture; the original page was not opened",
        media_type="application/json",
        storage_key=write_blob(data_root, body),
    )
    return stored, passages[0][0]


def _store_text(
    store,
    data_root,
    *,
    project_id: str,
    provider: str,
    url: str,
    title: str,
    text: str,
    locator: str,
    source_type: str,
    published_on: date | None,
    retrieved_at: datetime,
    full_text: bool,
    data_label: str = "real",
) -> tuple[Source, str]:
    body = text.encode()
    digest = sha256_hex(body)
    canonical = canonical_url(url)
    source_id = safe_id("src-", f"{provider}:{canonical}")
    source = Source(
        schema_version=1,
        project_id=project_id,
        source_id=source_id,
        version=1,
        url=url,
        original_file_id=safe_id("blob-", digest),
        publisher=provider,
        title=title,
        published_on=published_on,
        retrieved_at=retrieved_at,
        content_hash=digest,
        source_type=source_type,
        access_status="partial",
        permitted_processing=["local"],
        data_label=data_label,
        independent_origin_id=safe_id("origin-", canonical),
    )
    quality = "complete" if full_text else "partial"
    chunk = SourceChunk(
        schema_version=1,
        project_id=project_id,
        chunk_id=safe_id("chk-", f"{source_id}:1:{locator}"),
        source=SourceRef(source_id=source_id, version=1, locator=locator),
        text=text,
        extraction_quality=quality,
    )
    stored, _chunks = store.save_capture(
        source,
        (chunk,),
        canonical_url=canonical,
        access_reason="API metadata captured; the original page was not opened",
        media_type="application/json",
        storage_key=write_blob(data_root, body),
    )
    return stored, locator


def _parse_ukri_projects(projects: list) -> tuple[ConsortiumDraft, ...]:
    """Parse https://gtr.ukri.org/gtr/api/projects. Page size must be at least 10."""
    drafts = []
    for item in _dicts(projects)[:_MAX]:
        title = _text(item.get("title"))
        identifiers = item.get("identifiers")
        if isinstance(identifiers, dict):
            identifiers = identifiers.get("identifier")
        external_id = ""
        for ident in _dicts(identifiers):
            value = _text(ident.get("value"))
            if not value:
                continue
            external_id = value
            if _text(ident.get("type")).upper() in {"RCUK", "GRANT_REFERENCE"}:
                break
        if not external_id:
            external_id = _text(item.get("id"))
        if not title or not external_id:
            continue
        participants = item.get("participantValues")
        if isinstance(participants, dict):
            participants = participants.get("participant")
        organisations: list[OrganisationDraft] = []
        grant = Decimal("0")
        total = Decimal("0")
        saw_grant = False
        saw_total = False
        for participant in _dicts(participants):
            name = _text(participant.get("organisationName"))
            role_code = _text(participant.get("role")).upper()
            if name:
                organisations.append(
                    OrganisationDraft(
                        name,
                        _text(participant.get("organisationId")) or None,
                        "organisation",
                        None,
                        "coordinator" if role_code == "LEAD_PARTICIPANT" else "member",
                        "participantValues.participant.role",
                        f"{role_code}: {name}" if role_code else name,
                    )
                )
            offer = _decimal(participant.get("grantOffer"))
            cost = _decimal(participant.get("projectCost"))
            if offer is not None:
                grant += offer
                saw_grant = True
            if cost is not None:
                total += cost
                saw_total = True
        funder = _text(item.get("leadFunder"))
        if funder:
            organisations.append(
                OrganisationDraft(
                    funder,
                    None,
                    "funder",
                    None,
                    "funder",
                    "participantValues.participant.grantOffer" if saw_grant else "leadFunder",
                    _amount(grant, "GBP") if saw_grant else funder,
                )
            )
        drafts.append(
            ConsortiumDraft(
                "ukri",
                external_id,
                title,
                _text(item.get("abstractText")),
                f"https://gtr.ukri.org/projects/{external_id}",
                funder or None,
                None,
                None,
                _epoch_date(item.get("start")) or _iso_date(item.get("start")),
                _epoch_date(item.get("end")) or _iso_date(item.get("end")),
                grant if saw_grant else None,
                "GBP" if saw_grant else None,
                total if saw_total else None,
                "GBP" if saw_total else None,
                _text(item.get("grantCategory")) or None,
                tuple(organisations),
            )
        )
    return tuple(drafts)


def _ukri_roles(composition: dict) -> list[OrganisationDraft]:
    roles = composition.get("organisationRoles")
    drafts = []
    for role in _dicts(roles):
        organisation = role.get("organisation") if isinstance(role.get("organisation"), dict) else role
        name = _text(organisation.get("name"))
        if not name:
            continue
        code = _text(role.get("role")).upper()
        kind = "coordinator" if code in {"LEAD_RO", "LEAD", "COORDINATOR"} else "member"
        drafts.append(
            OrganisationDraft(
                name,
                _text(organisation.get("id")) or None,
                "organisation",
                _country(organisation.get("address")),
                kind,
                "organisationRoles.role",
                f"{code}: {name}" if code else name,
            )
        )
    return drafts


def _cordis_organisations(project: dict) -> list[OrganisationDraft]:
    drafts = []
    for item in _associations(project):
        if item.get("contenttype") != "organization":
            continue
        name = _text(item.get("legalName")) or _text(item.get("shortName"))
        if not name:
            continue
        attributes = item.get("attributes") if isinstance(item.get("attributes"), dict) else {}
        role_name = _text(attributes.get("type"))
        role = "coordinator" if role_name == "coordinator" else "member"
        organisation_type = "third_party" if role_name == "thirdParty" else "organisation"
        drafts.append(
            OrganisationDraft(
                name,
                _text(item.get("id")) or None,
                organisation_type,
                _country(item.get("address")),
                role,
                "relations.associations.attributes.type",
                f"{role_name}: {name}" if role_name else name,
            )
        )
    return drafts


def _associations(project: dict) -> list[dict]:
    relations = project.get("relations") if isinstance(project.get("relations"), dict) else {}
    return _dicts(relations.get("associations"))


def _dicts(value) -> list[dict]:
    if isinstance(value, dict):
        return [value]
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def _text(value) -> str:
    if value is None:
        return ""
    return " ".join(str(value).split())


def _plain(value: str) -> str:
    return " ".join(re.sub(r"<[^>]+>", " ", value).split())


def _inverted_abstract(index) -> str:
    if not isinstance(index, dict):
        return ""
    positions: list[tuple[int, str]] = []
    for word, indexes in index.items():
        if not isinstance(indexes, list):
            continue
        for position in indexes:
            if isinstance(position, int):
                positions.append((position, str(word)))
    positions.sort()
    return " ".join(word for _, word in positions)


def _country(address) -> str | None:
    if not isinstance(address, dict):
        return None
    country = address.get("country") or address.get("countryName")
    if isinstance(country, str) and country.strip() and len(country.strip()) <= 80:
        return country.strip()
    return None


def _decimal(value) -> Decimal | None:
    if isinstance(value, bool) or value is None or value == "":
        return None
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    if not amount.is_finite():
        return None
    return amount


def _iso_date(value) -> date | None:
    if not isinstance(value, str) or len(value) < 10:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def _epoch_date(value) -> date | None:
    if not isinstance(value, int) or value < 0:
        return None
    seconds = value / 1000 if value > 10_000_000_000 else float(value)
    try:
        return datetime.fromtimestamp(seconds, UTC).date()
    except (OverflowError, OSError, ValueError):
        return None


def _crossref_date(value) -> date | None:
    if not isinstance(value, list) or not value or not isinstance(value[0], list) or not value[0]:
        return None
    parts = value[0]
    if not isinstance(parts[0], int):
        return None
    year = parts[0]
    month = parts[1] if len(parts) > 1 and isinstance(parts[1], int) else 1
    day = parts[2] if len(parts) > 2 and isinstance(parts[2], int) else 1
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _https(url: str) -> str:
    if url.startswith("http://"):
        return "https://" + url[len("http://") :]
    return url
