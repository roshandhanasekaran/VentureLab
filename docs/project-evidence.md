# Source ingestion and review

The portal serves a project’s document uploads and research captures through `/api/projects/{id}/research`. The local session is required. In **Sources**, open a revision to read its exact passages. A corrected capture at the same URL creates a new version. For a corrected text upload, supply the original `document_id` at `POST /api/projects/{id}/documents/text`. Original document bytes, chunks, index entries and version metadata commit together. Public-data and social imports keep source fields and derived records in the same transaction. Earlier uploads made before original-byte storage was introduced can still have passages while the original download is unavailable.

| Action | Endpoint under the project’s research path |
| --- | --- |
| List current sources | `GET /sources` |
| Import supplied text and its original URL | `POST /sources` with `url` and `text` |
| Search allowed current passages | `POST /query` with `query`, optional `k` and optional `destination` |
| Read a pinned revision and its passages | `GET /sources/{source_id}/versions/{version}` |
| Download that revision’s retained bytes | `GET /sources/{source_id}/versions/{version}/original` |
| Read or change allowed project destinations | `GET /policy` or `PUT /policy` with `destinations` |
| Change a revision’s allowed destinations | `PUT /grants` with `source_id`, `version`, `destinations` and an optional `purpose` |
| Record or view curated social posts | `POST /signals` or `GET /signals` |
| Import an official-format record supplied by an operator | `POST /public-data/{provider}` for UKRI, CORDIS, Crossref or OpenAlex, using the lowercase provider ID |
| View consortium records, organisations and cited relationships | `GET /organisations` |
| Request optional advisory feedback on stored passages | `POST /advice` |
| Inspect recorded assessments and superseded sources | `GET /reviews/{claim_id}` |
| Record an independent passage assessment | `POST /reviews` |

Operator-supplied research records retain their curated or fictional label. Source IDs, versions and locators identify the input to a decision. UKRI and CORDIS imports retain selected project fields and record a reference for each relationship. PDF ingestion uses the bounded local reader. Text it recovers has partial quality, which requires additional review before a supported finding.

Set a destination at both project and revision level to permit further processing. Each export, advisory call or provider dispatch resolves the exact stored passage against the current destination grant. Private interview and paid-pilot notes are local-only. Research import permissions cannot authorise external access. The grant history includes the local operator, timestamp and purpose.

For Jev, choose `research_triage`, `document_kind`, `requirement_kind` or `learning_feedback` in the `purpose` field, and supply `passage` as a source ID, version and locator object. Learning feedback also requires an `explanation` passage. Each contributing passage needs its own `typesafe` grant. Off mode performs no inference, demo mode uses the offline transport, and the live SDK remains subject to the provider spending guard. Advice never changes a claim’s support status or a learner’s mastery record.

A local operator can assess a task-authored claim with `claim_id`, `passage`, `verdict`, `rationale` and optional evidence `use`. The server records reviewer identity and the digest of the exact claim and passage. A conflicting assessment remains visible. An import or a simple status update cannot promote a claim. Revisions from either backing store remain project-scoped.


The Settings connection table describes the operation available at `/signals/search`. A configured adapter still needs a successful request to demonstrate reachability. LinkedIn accepts curated records, and paid X Search stays disabled. Generic web seed navigation is a separate bounded operation. OpenAlex permits basic first-page queries without a key. The workbench can send an optional key as a bearer token. [OpenAlex authentication](https://help.openalex.org/api/authentication/)
