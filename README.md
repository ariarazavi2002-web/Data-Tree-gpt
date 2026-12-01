# Data Tree GPT

Portable AI identity, memory, context and continuity skill.

**Status: experimental, not ready for personal data.** This repository contains only the reusable skill, generic protocols, code, synthetic fixtures and tests. It is never a memory workspace.

## What it does

- Maintains separate user, agent, project, chat, shared-knowledge and environment contexts.
- Captures evidence-backed session changes rather than blindly summarizing or overwriting history.
- Loads relevant memory progressively; builds a portable Markdown recovery file and verified backup.
- Supports GitHub connector, local filesystem and manual handoff workflows, depending on host capabilities.
- Keeps raw transcripts, attachments and independent backups outside the skill repository.

## Getting started (synthetic test only)

Read [SKILL.md](SKILL.md), [architecture](references/architecture.md), [storage contract](references/storage.md) and [security](SECURITY.md).
Canonical memory records are Markdown with JSON frontmatter; metadata and session batches use JSON. Python 3.10+ standard library only for the reference CLI. See [usage](references/cli.md) and run `python -m unittest discover -s tests -v`.
Use an entirely separate, explicitly approved private repository or local directory for any future real workspace. Never commit personal data here.

A skill cannot grant itself tool permissions, observe every chat, automatically execute on window close, recover hidden state, or guarantee identical model behavior. Direct GitHub writes and Drive archiving depend on host authorization and successful verification.

Version: 0.2.0-alpha. License: not selected; no license grant is implied.

## Packaging
Run `python scripts/package_skill.py --out /tmp/data-tree-gpt.zip` to create the standalone skill package containing only reviewed generic files. Never package a private workspace. See [host compatibility](references/compatibility.md).
