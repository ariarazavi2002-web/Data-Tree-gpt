# Save a session

On explicit /save or /checkpoint, identify destination and stable chat ID; pin current revision. Capture accessible messages since last checkpoint only when available; mark partial coverage, never invent transcript completeness. Extract explicit user decisions, corrected assumptions, durable facts, instructions, unresolved questions and current tasks. Distinguish raw quotes from inference. Route to owner scope: global user, agent identity/training, project shared knowledge/state, chat-specific context, shared knowledge, or environment.

For each candidate include source, verification, timestamp, unique ID, lifecycle, supersedes. Compare with prior active records for semantic duplication and contradiction. Do not promote uncertain model-generated facts. Put unverified/conflicted entries into proposals. Require explicit approval for protected instructions, identity changes, deletions and cross-scope writes. Never change user-confirmed facts merely to match a newer model suggestion.

Commit authorized updates atomically through GitHub protocol if supported; otherwise create a proposal for review/manual import. Keep raw export/attachments in authorized external archive; report missing archive access independently. Verify exact committed content, revision and coverage; only then say saved. Report paths, counts, commit SHA, unresolved items and partial archive failures. Never report background execution or full context capture unless actually supported.

Local CLI save accepts one record, is single-writer and does not perform LLM extraction or approval itself; caller must enforce those steps. For a multi-record local change use a clean Git branch, validate all records, commit only after review.
