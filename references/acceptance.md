# Acceptance and release gates

1. Run local unit tests using Python 3.10+. Review failure output, not just green status.
2. Inspect every changed file for secrets, user data, unsafe instructions, path issues and schema mismatch.
3. In a disposable private test repository, test GitHub read/write, stale-head rejection, multi-file commit and exact readback.
4. Use a synthetic chat with protected role, correction, project constraint, pending task and missing attachment. Save, restore to independent chat, test factual and behavioral continuity.
5. Test archive upload/readback and partial failures separately; never claim Drive support until tested.
6. Test loss of tool access: return unsaved proposal, never claim write.
7. Verify backup corruption rejection and deletion behavior. Git history and encrypted backup are separate tests.
8. Do not deploy to personal workspace until user approves and critical failures resolved.

Current implementation is alpha. Local tests and live integration tests are distinct. Record actual outcomes and revisions.
