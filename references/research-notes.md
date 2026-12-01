# Design patterns and provenance

The following are design inspirations from preliminary research, not bundled dependencies or claims of completed source audits. Reverify upstream availability, licenses and technical claims before borrowing code. No upstream implementation code is intentionally copied.

- Git-backed memory and small indexes: https://github.com/AgentMemoryRepo/agentmemoryrepo
- Operational continuity: https://github.com/referencefield/operational-memory
- Identity/project/archive separation: https://github.com/ericblue/memspan
- Handoff packages: https://github.com/hemzaz/chatgpt-handoff
- Portable schemas and integrity: https://github.com/MacPaw/portable-memory
- Layered context: https://github.com/letta-ai/letta-docs-md
- Durable memory and review: https://github.com/openclaw/openclaw
- Shared memory and provenance: https://github.com/dogankoc/SecondBrain

Adopted decisions: separate raw skill and personal workspace; explicit stable scope IDs; evidence-backed records; progressive loading; no silent overwrite; append-only correction; separate archive; verifiable portable recovery. Deferred: vector search, automatic capture, MCP service, encryption implementation, native migration and dashboard.
