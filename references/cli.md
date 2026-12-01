# Reference CLI (Python 3.10+)

Run from skill root with synthetic data only. New workspace and output paths required.
```sh
python scripts/memory.py init /tmp/demo-memory --id demo
python scripts/memory.py entity /tmp/demo-memory assets/templates/project.json
python scripts/memory.py entity /tmp/demo-memory assets/templates/activity.json
python scripts/memory.py entity /tmp/demo-memory examples/chat.json
python scripts/memory.py save /tmp/demo-memory examples/record.json
python scripts/memory.py tree /tmp/demo-memory
python scripts/memory.py profile /tmp/demo-memory --activity chat:demo-activity
python scripts/memory.py audit /tmp/demo-memory
python scripts/memory.py load /tmp/demo-memory --scope chat:demo-chat
python scripts/memory.py recall /tmp/demo-memory --scope chat:demo-chat --query design --budget-chars 16000
python scripts/memory.py recover-activity /tmp/demo-memory --activity chat:demo-activity --scope chat:demo-activity --scope project:demo-project --out /tmp/activity.md
python scripts/memory.py recover-project /tmp/demo-memory --project demo-project --scope project:demo-project --scope chat:demo-activity --out /tmp/project.md
python scripts/memory.py backup /tmp/demo-memory --out /tmp/demo-backup.zip
python scripts/memory.py verify /tmp/demo-backup.zip
python scripts/memory.py restore-snapshot /tmp/demo-backup.zip --out /tmp/demo-restored
python -m unittest discover -s tests -v
```
Use plan-session WORKSPACE PACKAGE.json --scope SCOPE --revision BASE --out PLAN.json for authorized multi-record proposals. Use plan-handoff WORKSPACE HANDOFF.json --scope SOURCE --scope TARGET --scope PROJECT --out PLAN.json. Neither writes the workspace. Host must pin and verify actual revision, approval and commit. Recover exports Markdown; restore-snapshot restores a local copy into a fresh directory. Explicit scopes are required. Character budget is approximate record text, not a token count. CLI does not connect to GitHub/Drive, extract messages, enforce remote ACLs or schedule. Local exclusive single-writer control required. See storage and security.
