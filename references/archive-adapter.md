# Archive adapter — optional Google Drive or user-owned storage

Archive is separate from active memory. Store only authorized exports, attachments, backup snapshots and recovery packages in a private folder. Do not copy unrelated conversations or claim to export inaccessible messages. Maintain stable resource IDs and hashes in the private workspace archive index. For every transfer record provider, opaque resource ID, SHA-256 if bytes are available, capture time, scope, coverage and missing files. Confirm permissions before upload; do not use public sharing links.

Use supported host Drive upload/reading tools if available. If upload or readback is missing, output the archive package for manual transfer and report it as pending. A successful workspace commit does not imply archive success. Git snapshot ZIP is not complete Git history; use git bundle separately. Encrypt sensitive archives outside the CLI. Do not delete archives automatically.
