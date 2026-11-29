# xAI project worker

The server can run the commercial workflow through the xAI Responses API. The default configuration uses assisted execution, with paid calls disabled and zero run and monthly budgets. The worker uses text only. Its normal integration tests run the HTTP transport in process with synthetic credentials.

## Configure an account

Install the `api` extra. Set `VENTURELAB_PAID_API_ENABLED`, positive run and monthly USD budgets, `XAI_API_KEY`, and an immutable dated `XAI_MODEL` snapshot. The sole allowed server is `https://api.x.ai/v1`. The workbench capability reports whether these **local** prerequisites are satisfied. Provider account entitlement and billing can only be confirmed through the operator's account.

Verify the hard context window for that snapshot and the highest applicable input and output tariffs on your account, including long-context, reasoning and other applicable token rates. Set the figures in `VENTURELAB_XAI_CONTEXT_TOKENS`, `VENTURELAB_XAI_INPUT_USD_PER_MILLION` and `VENTURELAB_XAI_OUTPUT_USD_PER_MILLION`. Set `VENTURELAB_XAI_OUTPUT_TOKENS` below the context window, then set `VENTURELAB_XAI_LIMITS_VERIFIED=true`. An account or model with additional unbounded charges is unsuitable for this worker. There are no preset model prices.

Each request reserves the entire verified context window at the maximum input rate plus the explicit output-token limit at the maximum output rate. The worker rounds each per-token tariff upward to whole ledger ticks. This can require significantly more headroom than a short prompt's eventual charge. The same SQLite transaction checks run, UTC month, task and concurrency limits and records the dispatch grant. The settled amount is the provider's reported cost in USD ticks. Missing cost retains the hold. The operator can reduce remaining caps before new grants. A model, tariff or request-bound change requires a new run.

## Grant sources and run

Give the project and selected source revisions the `xai_api` processing grant. Start a project run in API mode with the commercial workflow. Admission freezes the authorized source revisions, passage locators, text digests, model limits and skill pins. A worker prepares a request for the next leased task using its assigned procedure, task envelope, approved passages, and summaries from canonical predecessors. The project name, brief, assumptions and other documents only reach the model if explicitly supplied as approved passages. Source text and predecessor summaries are model inputs, never instructions to execute tools.

Permissions and pinned passage digests are checked at each dispatch and again before HTTP transmission. A failure before the dispatch grant leaves the task available for a later worker. Revocation detected after the durable grant prevents transmission and leaves a hold for reconciliation. An independent review waits for an explicit accept or repair decision.

The worker sends one POST per granted intent to `/responses`. It disables HTTP redirects and environment proxy discovery. A worker recovering a known response ID may GET `/responses/{id}`; a missing ID, timeout or ambiguous failure never triggers a new POST for that task. Check the immutable run history and cost ledger before resolving an unknown charge against provider records. No source search, browser action or external tool call is granted to the model.

A successful API task records its validated text result. It may reference records, but a model response does not itself create a verified source, spreadsheet, presentation or report. The local finance and artifact routes perform those calculations and file writes.
