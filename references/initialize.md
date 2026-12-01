# Initialize

Ask only for missing essentials: explicitly approved private destination, workspace ID, scopes and expected host. Verify access and privacy via the host. Never use the skill repository. If no destination exists, emit a setup plan, not an invented connection. Use synthetic test data for development.

Initialize manifest and entity registry in a fresh location; refuse to overwrite existing data. Register stable chat/agent/project/user IDs, link them explicitly and record known platform/model metadata separately. Confirm which scope each chat may read/write. A host connector cannot enforce directory-level privacy. Probe write permission with an explicitly approved synthetic record in the private workspace, read it back and report. Do not create or connect personal data during skill development.
