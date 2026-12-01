# Architecture

Two repositories: reusable skill (this repository) and independently managed private workspace (not created by development). Optional Google Drive archive stores raw exports, original attachments, recovery bundles and independent Git backups. Active structured memory is authoritative in the workspace; archive is evidence, not a second editable memory store.

The logical layers are host adapters, authorization and routing, versioned structured data, recovery/validation, archive. The reference implementation is a local Python CLI; GitHub connector execution is a documented host protocol, not a bundled network client. Drive transfer is a host operation, not a claimed integration. Use a manual proposal when a capability is missing.

Separate stable user, agent, project, chat and environment IDs. A chat can move between platform conversation IDs; retain historical bindings. Agent identity is independent of chat. Project facts are shared only where authorized. Load only relevant scopes. Records have immutable IDs, sources, lifecycle and verification. Corrections supersede older records; unresolved conflicts are not automatically active. Raw transcript preservation is best effort using supported exports, including branches and attachments where available.

MVP: initialize synthetic workspace, save explicit changes, validate, load, backup, verify and build recovery. Future: automatic extraction adapters, encrypted archives, true per-scope permissions, scheduling, migrations and evaluation harness. No native account migration guarantee.
