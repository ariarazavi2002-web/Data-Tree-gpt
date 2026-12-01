# Operation contract

These commands are a conversational convention, not platform-native slash commands.

- /init: approved workspace, stable IDs, host capability and write probe. Never initialize automatically.
- /load: current authorized scopes, exact revision, core context and known omissions.
- /recall: optional task-specific context; use keyword retrieval or host search, report omitted IDs/budget.
- /save: explicit session capture, verified incremental changes, session envelope, atomic commit and readback.
- /checkpoint: save current state and next steps without inventing full conversation coverage.
- /learn: propose candidate knowledge; unverified statements stay proposed.
- /diff: show proposed files, new record IDs, superseded IDs, approvals and pinned revision.
- /sync: fetch latest authorized revision and preserve pending changes; reconcile conflicts before commit.
- /status: report scope, last verified revision, pending proposals, coverage and known blockers.
- /audit: structural validation, privacy, conflicts and source review; no silent rewrite.
- /backup: portable snapshot or complete Git bundle (separate operation), optionally archive; verify hashes.
- /restore: recovery Markdown or verified snapshot to approved fresh destination; test continuity.
- /handoff: only approved task-relevant context, open decisions and next actions.

For unsupported actions, state the limitation and return a safe manual proposal. Never claim native install, automatic capture, universal compatibility or complete hidden memory.

## Completion receipts
Every write receipt includes operation, workspace ID, authorized scopes, prior revision, new verified revision, changed paths, coverage, archive status, pending approvals and failure details. A missing readback means persistence is uncertain. Never fabricate source IDs, commit SHAs or completion receipts.
