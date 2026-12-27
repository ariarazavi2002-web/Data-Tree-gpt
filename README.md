# Data Tree GPT

A reusable agent skill for portable AI identity, memory, project context and continuity. **Version 0.4.0-alpha — experimental.** This repository contains only generic instructions, executable code, schemas, templates and synthetic tests. It is not a personal memory workspace.

## Why

Keep the context of a conversation independent of its platform account. Preserve identity, training, corrections, decisions, project constraints and unfinished work; reconstruct relevant context without rereading every transcript. Preserve raw evidence separately when authorized and available. No hidden model state, automatic conversation capture or identical behavior is promised.

## New in 0.4 alpha

The continuity engine adds incremental event intake with idempotent replay and cursor validation, explicit cross-topic routing, asset indexing, scoped bootstrap and raw history export, a private GitHub object API adapter, and a private Drive archive adapter. Manual, scheduled and live **host triggers** share one batch format. Actual host hooks and independent-account behavior remain unverified. Read [continuity v0.4](references/continuity.md) before using the new operations. Use synthetic data until private end-to-end release gates pass.

## Architecture

Two separate repositories: this reusable skill, and an explicitly authorized private memory workspace. Optional private archive storage holds raw exports, attachments and independent backups. The workspace is the single source of truth for structured memory; the archive is evidence. No personal data may be committed here.

Project-centric organization with independent Chat, Work and Codex activities. Default preservation profiles are full, outcome and technical respectively; profiles can be overridden per activity. No numeric priority ratio or automatic deletion of valuable information.

### Generated workspace layout

```text
workspace/
  workspace.json
  entities/
    user/<id>/entity.json
    agent/<id>/entity.json
    shared/<id>/entity.json
    environment/<id>/entity.json
  projects/
    <project-id>/
      entity.json
      memory/<record-type>/<record-id>.md
      chats/<id>/
        entity.json
        memory/<record-type>/<record-id>.md
        sessions/<session-id>.json
      work/<id>/...
      codex/<id>/...
      handoffs/<handoff-id>.json
  standalone/
    chats/<id>/...
    work/<id>/...
    codex/<id>/...
  proposals/
  archive-index/
```

Folders are created as needed; the tree command derives the index from actual entity metadata. Project-level memory is stored once. Logical IDs remain independent of platform conversation IDs. See [hierarchy](references/hierarchy.md), [profiles](references/memory-profiles.md) and [storage](references/storage.md).

## Install or load (test environment only)

1. Obtain the repository or a CI-generated skill ZIP; unpack the inner skill package to a separate folder. The skill directory must contain SKILL.md at its root.
2. In a host supporting agent skills, follow that host's current installation procedure. Otherwise supply SKILL.md plus the referenced files explicitly. Host installation compatibility is not yet verified.
3. Verify actual read, write and execution permissions. A skill does not grant itself access.
4. Only after approval, initialize a separate private workspace. Never use this repository for memory.

For the local reference CLI, use Python 3.10+ (standard library only). From the skill repository root:

```sh
python scripts/memory.py init /tmp/demo-memory --id demo
python scripts/memory.py entity /tmp/demo-memory assets/templates/project.json
python scripts/memory.py entity /tmp/demo-memory assets/templates/activity.json
python scripts/memory.py tree /tmp/demo-memory
python scripts/memory.py profile /tmp/demo-memory --activity chat:demo-activity
python scripts/memory.py audit /tmp/demo-memory
python -m unittest discover -s tests -v
```

Use new paths on your machine; these commands use synthetic fixtures only. The CLI is single-writer and does not make network calls.

## Operations

| Command convention | Purpose |
|---|---|
| /init | Establish approved private destination and stable IDs |
| /load, /recall, /sync | Load authorized current context |
| /save, /checkpoint, /learn | Prepare and validate incremental memory updates |
| /status, /diff, /audit | Review revision, proposed changes and integrity |
| /handoff | Transfer authorized task context between project activities |
| /backup, /restore | Verify snapshots and recover scoped context |

These are conversational conventions, not guaranteed native slash commands. See [commands](references/commands.md) and [CLI](references/cli.md).

## Example session flow

An activity in a synthetic project loads its own scope and, if authorized, project shared memory. The host captures new evidence, routes private facts to the activity and approved shared decisions to the project, applies the selected profile, validates a session proposal against a pinned revision and commits via an authorized adapter. Readback is required before reporting persistence. A handoff contains selected task context, not unrestricted sibling access. Recover a single activity or an explicitly authorized complete project as Markdown. External archives require separate retrieval.

## Documentation

- [Skill entrypoint](SKILL.md), [architecture](references/architecture.md), [hierarchy](references/hierarchy.md), [profiles](references/memory-profiles.md), [storage contract](references/storage.md)
- [Initialize](references/initialize.md), [load](references/load.md), [save](references/save.md), [handoffs](references/handoffs.md), [recovery](references/recovery.md), [audit](references/audit.md)
- [GitHub adapter](references/github-adapter.md), [archive adapter](references/archive-adapter.md), [compatibility](references/compatibility.md), [CLI](references/cli.md)
- [Security](SECURITY.md), [acceptance gates](references/acceptance.md), [development rules](AGENTS.md), [changelog](CHANGELOG.md), [research notes](references/research-notes.md)

## Troubleshooting

- Missing write access: return an unsaved proposal; do not report success.
- Missing parent or wrong path: fix entity metadata and location through an approved migration; do not bypass validation.
- Stale revision: reread current head and replan; no force push.
- Missing archive or history: report partial coverage and missing dependencies.
- Unsupported schema: stop; do not silently overwrite or migrate old workspaces.
- Backup hash mismatch: reject the snapshot. Hashes verify integrity, not authenticity or encryption.

## Development and packaging

Run unit tests on Python 3.10+ and review CI results for the exact commit. Build the raw skill with `python scripts/package_skill.py --out /tmp/data-tree-gpt.zip`. The package uses an explicit allowlist. Never add real user data to tests or packaging. Schema 3 replaces the earlier experimental schema 2; no automatic migration is included. Review release gates before deploying. Live GitHub/Drive session integration and cross-account behavioral recovery still require separate synthetic end-to-end tests. No license selected; no license grant implied.
