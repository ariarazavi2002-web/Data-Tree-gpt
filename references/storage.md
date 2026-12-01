# Storage contract v2

Workspace layout (all paths relative to a separate private root):
- workspace.json: schema_version, workspace_id, skill_version, purpose
- entities/{user,agent,project,chat,shared,environment}/{id}.json: metadata, linked entity IDs, authorized scope.
- memory/{kind}/{owner-id}/{record-id}.md: immutable evidence-backed memory record.
- sessions/{chat-id}/{session-id}.json: coverage, platform binding, source references and record IDs.
- proposals/: pending or conflicting changes (not active context).
- archive-index/: external archive identifiers and checksums.
- recovery/: derived exports, preferably outside the live tree.

Markdown records are canonical: UTF-8 text with a JSON object between delimiter lines `---` (JSON is a YAML-compatible subset), followed by the Markdown content. JSON metadata files describe entities, sessions and manifests. Never maintain competing authoritative copies. This v2 layout replaces the unpublished v1 JSON-record prototype; do not silently import older workspaces. Entity references use "kind:id". IDs match ^[a-z0-9][a-z0-9-]{0,79}$.

Record fields: id, scope (entity reference), type (identity, instruction, knowledge, correction, decision, experience, state, task, environment), content, created_at, verification (user_confirmed, source_verified, unverified), status (active, proposed, conflicted, superseded, deleted), sources (nonempty list of references or explicit unknown marker), supersedes (record IDs). Active records require verified evidence; proposed or conflicted records are never loaded as active knowledge. Supersession is append-only: a newer active verified record lists prior records; old records are retained but excluded from active view. Deletion markers are handled conservatively: exclude affected data from recovery; physical deletion needs separate approval.

Canonical source identity can be an export ID, message ID, document path/hash, or an explicitly labeled user statement with timestamp. Never invent unavailable IDs. Store dates in ISO 8601. Use stable IDs, not personal names in paths. Avoid duplicates. Preserve original evidence in an external archive if authorized.

GitHub writes: resolve exact private repo and branch; inspect manifest and current head. Read current files. Construct a complete proposed patch; require approval for identity, instruction, deletion, permissions and conflicts. Use one tree/commit with expected head and non-forced ref update; abort on mismatch. Read back exact revision. On unsupported atomic writes, use a review branch or manual proposal, never pretend partial writes are atomic. Local CLI is single-writer; no concurrent modification guarantee. Commit local changes with Git separately.

No credentials or personal data in the skill repo. Never overwrite a workspace with a fresh initializer.
