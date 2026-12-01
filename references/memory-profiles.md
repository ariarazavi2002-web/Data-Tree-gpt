# Preservation profiles

Defaults: chat=full, work=outcome, codex=technical. Override with memory_profile on an activity entity. These are qualitative priorities, not fixed storage ratios or deletion policies. The CLI returns profile policy; the host applies it when capturing and extracting. The CLI does not extract conversation content or decide semantic importance.

Full: preserve accessible raw conversation history through a separate authorized archive; retain identity, personality, instructions, training, corrections, reasoning expressed in visible messages, context, knowledge, decisions, examples and state. Do not confuse visible rationale with hidden reasoning. Report missing messages and attachments.

Outcome: preserve research questions, findings, sources, deliverables, decisions and state. Raw logs selective unless requested or important.

Technical: preserve architecture, constraints, technical decisions, repository/branch/commit references, file paths, implementation state, blockers and test evidence. Raw logs selective. Actual source code remains in its own repository.

All profiles preserve critical decisions, user corrections, constraints, pending work, provenance and missing-data honesty. Never automatically delete records or discard important facts because of profile. A full override is supported for any activity. The raw archive depends on accessible exports and host permissions.
