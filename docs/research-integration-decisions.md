# Decisions for the Research engineer · Milestone 3

These answers apply to PR #4 at `3553d25`, compared with main at `367b547`, Foundation #1 at `88b8685`, Curriculum/Documents #2 at `b865419` and Skills #3 at `c0a0214`. They define the interfaces to integrate. The application owner and independent QA still need to verify the combined revision. Security sign-off and permission to enable a live provider are separate decisions. [Research PR](https://github.com/roshandhanasekaran/VentureLab/pull/4) · [Foundation](https://github.com/roshandhanasekaran/VentureLab/pull/1) · [Documents](https://github.com/roshandhanasekaran/VentureLab/pull/2) · [Skills](https://github.com/roshandhanasekaran/VentureLab/pull/3)

### 1. How should X-search tool outputs enter a task?

Keep the current text-only API graph and `accept_response` strict. X-search stays unavailable for dispatch in v1. A future version may support it through an explicitly budgeted, typed provider adapter. The adapter maps permitted citations to **candidate** records containing provider, original URL or post ID, collection time, available excerpt, upstream origin and access route. Only the application assigns project identity, processing grants and canonical source IDs. Resolve the original where permitted, or label the evidence as a limited excerpt. Keep provider tool items outside the v1 `TaskResult` wire object. Accepted domain records and their manifest digest travel through the canonical result writer.

Provider owns request limits and accounting. Research owns citation mapping. Backend owns acceptance. Verify the legacy worker rejects an unexpected tool item, unknown usage retains its reservation, a duplicate result creates one record set, and no snippet gains reviewed status through schema validation. [Result boundary](../src/venturelab/providers/responses.py) · [API contract](api-contract.md)

### 2. Should the canonical writer copy `rs_` source/chunk rows?

Use `rs_` as the Research capture/staging store during integration. Establish one authoritative evidence reader/writer for accepted project data. Foundation's proposed `sources.id` and `claim_sources(claim_id,source_id)` cannot identify the exact version and locator that Astra needs. Documents already has `doc_documents`, `doc_chunks`, `doc_grants` and derived FTS rows. Route both producers through one version-aware boundary. Avoid ongoing independent writes to two copies of an accepted claim.

| Record | Canonical identity and required relationship |
| --- | --- |
| Source version | Primary key `(project_id, source_id, version)`. Preserve immutable capture hash, access status, provenance, upstream origin, capture time and blob reference. |
| Chunk / citation | A chunk has a project-scoped stable ID. Bind it to `(project_id, source_id, version, locator)` and enforce locator uniqueness within a source version. A claim citation pins a `SourceRef(source_id, version, locator)` in the same project. |
| Imported document | Map `(project_id, document_id, version)` to the canonical source version. Preserve the original `doc_` ID, page/section/table locator, immutable document checksums and processing grants. Where IDs collide across producer namespaces, persist an explicit producer-to-canonical mapping. |
| Accepted result | In `Workflow.submit(commit_records=..., records_hash=...)`, the trusted callback writes accepted immutable record references and task output on the supplied SQLite connection. The result and event commit in that transaction. Stage blobs before this step. |

Backend owns the application migration. Research and Documents supply provenance-preserving adapters. Before cutover, back up populated stores, backfill and verify row counts, checksums, grant intersections, cross-project isolation and historic deep links. Mark legacy source-only citations unreviewed with unresolved locators until re-grounded. Transaction failure must leave no accepted partial record set. Replay must reuse the same versions. In PR #4, `ResearchStore.save_capture` can return a previous version solely on matching bytes and access status. Changes to extraction, provenance or permissions must still take effect. Keep revisions for re-extraction and provenance changes and check current grants independently of byte deduplication. [Wire records](../src/venturelab/contracts/records.py) · [Commit boundary](../src/venturelab/workflow/engine.py)

### 3. Are the proposed `source_type` IDs correct?

Accept these producer IDs for M3: `web_page`, `curated_import`, `fixture_signal`, `x_post`, `reddit_post`, `linkedin_post`, `youtube_video`, `hackernews_story`, `github_issue`, `ukri_project`, `cordis_project`, `crossref_work` and `openalex_work`. Core validates the ID shape and source record. Treat the list as a pinned Research vocabulary, with acquisition route, platform, fictional flag, access status, quality and grants as distinct attributes.

Keep `interview_notes`, `purchase_order` and `paid_pilot_contract` reserved for appropriately classified primary documents. Research owns source mapping. QA should follow a curated repost and a fixture through storage and display, check their original labels, and verify that neither qualifies as customer-interview or purchase evidence. [Adjudication](../src/venturelab/review/evidence.py)

### 4. What should `search_public_web` do without a search provider?

Keep the existing skill tool ID for compatibility. Advertise the current capability as **open supplied permitted seeds**. With no seeds, return an explicit discovery gap and zero pages. Inspect links from those fetched pages through `open_observed_link`, using server-recorded parent captures and observed links. Keep general web search unavailable until an actual provider is configured and tested. Label a task partial if it needed open-ended discovery.

Research owns the bounded session. Backend must enforce project, task and run limits across all handlers, including named API requests. A skill grant describes a ceiling. The active host and operator configuration determine availability. QA should verify disabled, empty-seed, blocked and permitted-seed results with honest counts and labels.

### 5. Are generic platform blocking and named APIs the right boundary?

Yes. Keep anonymous HTML collection blocked for LinkedIn, X, Reddit and YouTube. A named adapter can use its predefined HTTPS API origins, methods, paths and credential purpose under an actual grant. Keep `allow_platform_api` internal. PR #4 builds named request URLs in `catalog.py`, and `_check` passes a general Boolean to `validate_destination`. At integration establish the adapter-specific destination at the transport boundary, validate each redirect/connection, strip sensitive headers on origin change and omit credential-bearing URLs from errors, persisted records and logs. A user-supplied URL must have no way to activate the named-adapter privilege.

Research owns the adapters. Backend owns the grant check and credential store. Independent QA should validate destination binding, grant revocation, bounded resources and failure reporting with inert transports. A real capability status requires a successful separately authorised probe, with scope and time recorded.

### 6. Should all captures begin with local processing only?

Yes. Default to `permitted_processing=["local"]`. The supported destinations are `local`, `native_grok` and `xai_api`. Apply the intersection of the authenticated project's policy, the current source/version rights, and the task's approved destination at **each** retrieval, export and dispatch. Public discoverability, a configured API key or storage on the local machine grants no additional egress rights.

Use the authenticated project owner or an explicitly authorised data steward with rights to the material for version-specific destination grants. Record the actor, date, purpose and grant/revocation. M5's document-grant adapter must participate in the same decision. QA should verify that revocation blocks a later export of identical already-captured bytes and that private task text stays out of public search queries.

### 7. Can literal PDF extraction mark a passage complete?

A successful literal scan alone is insufficient. PR #4's `_extract_pdf` can pass extracted literals to `_finish` without establishing full reading order, font decoding, table/units association or valid page attribution. Mark this fallback `partial` or `uncertain`; explicitly distinguish unrun pypdf/Docling from a verified extraction. Reserve `complete` for a specific locator whose content and necessary context were verified, with the extractor/version and corroborating check recorded. A scanned or complex file may require human or structured extraction.

Documents owns shared bounded PDF parsing and location semantics. Research consumes that adapter rather than maintaining a second quality policy. Use a known-text single page for the positive control, a page with omitted material for the fallback control, and a table where the units matter. The latter two must remain ineligible for passage-supported claims until independently verified. [Evidence checks](../src/venturelab/review/evidence.py) · [M5 document work](https://github.com/roshandhanasekaran/VentureLab/pull/2)

### 8. Who writes reviewed support status?

Only the authenticated review service should persist a support decision. Keep imported claims `unreviewed`. `adjudicate` returns a decision to its trusted caller; the caller resolves the actual author, reviewer, immutable claim version, pinned sources, complete passages, review digest and current permissions. Persist the decision, rationale, reviewer and audit event against that version. A different claim scope or edited passage requires a fresh decision. A generated calculation still carries its assumption versions.

Backend owns the mutation. Research supplies read-only evidence and open questions. QA should verify that a forged submitted status, self-review, changed digest or missing locator cannot promote a claim. Preserve dissent, counterevidence and approvals attached to historical versions. [Adjudication](../src/venturelab/review/evidence.py) · [Provenance decisions](research-decisions.md)

### 9. Which UKRI project search URL should Research use?

Use `GET https://gtr.ukri.org/api/search/project` with URL-encoded `term`, `page` and `fetchSize` and `Accept: application/json`. On 29 November 2026 a read-only request with `term=energy&page=1&fetchSize=1` returned HTTP 200 with JSON keys `headerData` and `facetedSearchResultBean`. The identical query on `/api/content/search/project` returned 404. Record this as a dated, observed route. An app instance retains `probe_status=not_run` until its own authorised probe succeeds.

Research owns provider drift handling. Validate the response shape, surface changes, handle missing/empty `organisationRoles` as unknown and keep role parsing fixture-verified until inspected on an actual populated record. Treat `valuePounds` as grant contribution, with total project cost unknown unless separately disclosed. [Observed search endpoint](https://gtr.ukri.org/api/search/project?term=energy&page=1&fetchSize=1)

### 10. What UKRI and CORDIS information should be retained?

Keep the proposed minimisation: project IDs, cited organisations and their official roles, public project objectives, dates, programme, public deliverables, grant and total-cost fields when separately stated. Omit person lists, street addresses, VAT numbers and contact details from structured records, stored blobs, fixtures, index text and logs. Free-text abstracts may contain names or contact details. Validate and minimise the saved extract too. Hash the exact retained representation and record that it is an excerpt or normalised field capture. Use a field-specific locator and evidence for each organisation/funding edge. A project start date belongs in the project dates; keep source publication date null unless its actual publication date is known.

Research owns the projection. QA should inspect an output blob and citation, with a synthetic input containing excluded fields. A membership or grant record must retain its relationship type and cannot supply buying intent. PR #4's `_store_project` currently passes the project's start date as `published_on` and stores a title/abstract passage. Correct the date, and capture the relevant relationship or financial field when accepting one of those assertions.
