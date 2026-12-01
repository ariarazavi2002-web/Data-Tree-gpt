# GitHub adapter — host protocol

No custom MCP required when authorized host exposes Git object operations. Not an OAuth client. Never request tokens in chat.
1. Verify explicitly approved private destination, write permission, manifest, workspace ID, branch and activity scopes. Public repositories and skill repository forbidden as memory targets.
2. Pin HEAD and tree. Read entity metadata and derive parent, profile and relevant authorized scopes from hierarchy.md; do not load siblings.
3. Prepare session envelope and canonical Markdown files at <entity-base>/memory/<record-type>/<record-id>.md, session at <activity-base>/sessions/<id>.json. Use plan-session where execution available. Verify paths, source evidence, conflicts and approval. For handoff see handoffs.md; recheck authorization at delivery.
4. Create one tree and commit with pinned parent. Advance authorized branch non-forced with expected HEAD; if unavailable, review branch or unsaved proposal. No force push.
5. Read back branch and files by exact commit SHA, compare bytes or SHA-256 and report changed paths, commit, coverage and unresolved items. Commit object alone is not saved session. Archive separately; report status.
Local Codex path: clean checkout, approved remote and branch, stage only approved files, validate, commit/push without force, verify remote. No on-close guarantees.
