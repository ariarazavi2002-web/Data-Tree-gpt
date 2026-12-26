# Continuity engine v0.4 alpha

## Ownership and stores

The public skill repository contains code, schemas, docs and fictional examples only. Do not copy real user messages, prompts, records, credentials, or attachments into it. A separately approved private GitHub repository is the structured workspace. Preserve raw **accessible** message versions as scoped JSON events within the private workspace. Store original binary files in a separately authorized private Drive folder; the workspace contains a stable asset ID, opaque provider resource ID, SHA-256, byte count, source event IDs and explicit scope associations, not the binary. One asset can be linked to more than one approved topic without a second upload. Missing assets must remain unresolved references, not invented evidence.

Existing schema 3 workspaces remain readable. v0.4 adds optional namespaces below `archive-index/`:

```text
archive-index/
  events/<stream-id>/<event-hash>.json
  assets/<asset-id>.json
  batches/<stream-id>/<batch-hash>.json
  sync/<stream-id>.json
```

Canonical semantic records remain Markdown under the existing entity paths. Source events are assigned to their originating activity even when the discussion covers more than one topic; extract only evidence-backed decisions, knowledge, tasks, preferences and identity records into explicitly authorized scopes. For unrelated projects, explicitly grant exactly the target project scope or do not route there. A project does not confer access to sibling activities. The raw originating conversation is not copied into project records. Scope separation controls retrieval output; it is **not** a remote access control system. Anyone with access to the private repository can read its files, including raw history. Use separate repositories/folders and access controls for different readers. Do not capture credentials, private system prompts, third-party confidential data without approval or inaccessible history; redact such portions and list omissions before ingestion. Do not confuse raw visible conversations with hidden reasoning or state.

## Incremental synchronization

The host normalizes one page of accessible observations to the batch schema. Each stream has a stable logical ID and one source activity. Use the original provider message ID and explicit provider revision, or a deterministic version derived from the accessible message contents. The same stream/message/version produces the same event ID. A changed message must use a distinct version; the old version is retained. The source cursor is opaque; the prior checkpoint must match, or the plan fails closed. A retry of the latest identical batch is a no-op even if the trigger mode changes. Do not advance the capture cursor before verified remote readback. A catch-up page may include already seen events; identical event bytes are not duplicated, and competing versions are rejected. A batch produces immutable evidence, semantic records and a checkpoint in one Git commit. Exact duplicate semantic content is rejected; the host should reuse the existing record ID or produce a reviewed correction rather than silently overwrite. Protected or user-confirmed records require explicit per-record approval. The host supplies these approvals; the CLI cannot authenticate a human approval just from a string.

Three triggers share this exact intake contract:
- **Manual:** host exports actual accessible messages and calls the CLI with mode manual.
- **Scheduled:** a configured external scheduler or approved host automation collects changes since the last verified cursor, supplies mode scheduled, and calls the same CLI. If an event hook is unavailable, this is the preferred catch-up mechanism.
- **Live:** a host with a supported event hook calls the exact same CLI with mode live on each eligible event; do not assume ordinary ChatGPT supports message webhooks. Queue/retry safely and serialize writers. No background daemon, platform capture or automatic installation ships with this alpha.

All trigger modes require an authorized source, scope, real access and valid cursor. Capture, semantic extraction, delivery scheduler and host event hooks still need per-platform integration. A successful local test is not a successful live connection.

## Commands

From the repository root, against a separate **synthetic** workspace:

```sh
python scripts/continuity.py sync-plan /tmp/demo-memory batch.json \
  --scope chat:demo-chat --scope project:demo-project --revision <pinned-revision> \
  --allow-raw --out /tmp/plan.json
python scripts/continuity.py sync-copy /tmp/demo-memory batch.json \
  --scope chat:demo-chat --scope project:demo-project --revision <pinned-revision> \
  --allow-raw --out /tmp/verified-copy
python scripts/continuity.py restore-context /tmp/verified-copy \
  --scope chat:demo-chat --scope project:demo-project --out /tmp/bootstrap.md
python scripts/continuity.py export-history /tmp/verified-copy \
  --scope chat:demo-chat --out /tmp/history.jsonl
```

Use `--approve-record ID` for each explicitly user-confirmed record. Scope flags are a trusted-host authorization boundary, not a platform ACL. A plan alone is not saved memory. A fresh copy retains the original unchanged. Use a disposable workspace for testing. The existing snapshot limit is 100 MiB; segment large archives to separate private storage, do not insert binary data into Git. `restore-context` emits verified active records, scoped asset index, missing resource IDs and coverage, not a native ChatGPT import. The bootstrap includes core records first and reports approximate character-budget overflow or omissions. Raw history is retrieved separately only when explicitly selected. Multiple scopes must be approved; no permission inheritance or default all-workspace recovery.

## Private GitHub adapter

For an explicitly approved private workspace, configure a least-privilege credential in the environment (never in chat or source code). The operator supplies `DATA_TREE_GITHUB_TOKEN` outside the skill, and should limit the token to that one private repository. Use a private, initialized workspace with `workspace.json`, registered scopes and a confirmed branch. Public code repository is blocked as a memory destination. The adapter verifies private visibility and identity, compares the complete local snapshot to the pinned remote tree, validates a staged candidate, creates one tree and one commit with the pinned parent, advances the branch without force, then reads the ref and complete tree back. Any stale head, conflicting cursor, unexpected path or missing readback fails closed. Do not automatically retry uncertain remote updates.

```sh
python scripts/continuity.py sync-github /tmp/verified-private-checkout batch.json \
  --repo OWNER/PRIVATE_MEMORY --branch main --revision <verified-head-sha> \
  --scope chat:demo-chat --allow-raw --confirm-private-write
python scripts/continuity.py restore-github \
  --repo OWNER/PRIVATE_MEMORY --branch main --workspace-id demo \
  --scope chat:demo-chat --confirm-private-read --out /tmp/bootstrap.md
```

The latter downloads and checks the exact private snapshot in a temporary local directory before building a scoped context package. Because schema 3 validates the whole graph, the implementation needs authorized access to that whole workspace internally. It does not expose unrelated raw events or records in the result. Repo links alone cannot grant access. A native host GitHub connector can implement the same object and readback protocol if tokens or local execution are unavailable. Do not send user data to the public skill repo. The GitHub adapter has mock tests; no actual private repository test or account migration is certified.

## Private Drive adapter

Authorize an owner-controlled folder and supply `DATA_TREE_DRIVE_TOKEN` outside chat. The reference adapter allows only an owned My Drive folder, no shared drive, groups, domains or anyone/public permission. Individual collaborator permission IDs must be separately authorized; default is owner-only. No sharing permissions are changed. This is a conservative safety gate, not encryption. A stable preallocated Drive ID avoids accidental duplicate upload. Resumable upload and verified readback use the official Drive API; upload interruptions stop for reconciliation. A verified asset contains its original bytes hash, size, opaque ID and scoped event references. Save returned metadata as the batch's asset object; uploads that fail or lack readback remain pending.

```sh
python scripts/drive_archive.py --folder PRIVATE_FOLDER allocate-id
# Prepare asset metadata with the allocated ID, SHA-256, size and authorized references.
python scripts/drive_archive.py --folder PRIVATE_FOLDER upload asset.json /path/to/authorized-file --confirm-private-upload
python scripts/drive_archive.py --folder PRIVATE_FOLDER download asset.json /tmp/verified-file.pdf
python scripts/continuity.py verify-asset asset.json /tmp/verified-file.pdf
```

Never use a public sharing URL or cache a credential in the repository. Archive metadata is not evidence that the file is still accessible; download verifies exact bytes. Independent encrypted external backup and key recovery need a separate approved workflow. The reference adapter's download and permissions are mock-tested, not verified against a real user Drive.

## Proof of continuity

Test all of the following separately:
1. Local deterministic save, corrections, scope separation, assets, raw-history export, verified snapshot and restore.
2. Live private repository and Drive read/write/readback with explicit owner authorization and synthetic fixtures, including an intentional stale revision and inaccessible file.
3. An isolated fresh chat supplied **only** the bootstrap; test learned instructions, correction, unfinished task, missing attachment honesty and no cross-activity leakage.
4. An independent account with the same access permissions, then native host integration for each requested trigger mode.

The CLI cannot guarantee identical model behavior, recover hidden internal model state, migrate native ChatGPT projects/chats, or expose inaccessible platform data. Treat these as measurable transfer fidelity, not guaranteed identity.

Official implementation references: https://docs.github.com/en/rest/git ; https://developers.google.com/workspace/drive/api/guides/manage-uploads ; https://developers.google.com/workspace/drive/api/reference/rest/v3/permissions/list .
