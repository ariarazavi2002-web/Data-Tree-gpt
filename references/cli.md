# Reference CLI

Python 3.10+, standard library. Run from skill root. Use synthetic data only.
```sh
python scripts/memory.py init /tmp/demo-memory --id demo
python scripts/memory.py entity /tmp/demo-memory examples/chat.json
python scripts/memory.py save /tmp/demo-memory examples/record.json
python scripts/memory.py audit /tmp/demo-memory
python scripts/memory.py load /tmp/demo-memory --scope chat:demo-chat
python scripts/memory.py recover /tmp/demo-memory --scope chat:demo-chat --out /tmp/demo-recovery.md
python scripts/memory.py backup /tmp/demo-memory --out /tmp/demo-backup.zip
python scripts/memory.py verify /tmp/demo-backup.zip
python scripts/memory.py restore-snapshot /tmp/demo-backup.zip --out /tmp/demo-restored
python -m unittest discover -s tests -v
```
The CLI never connects to GitHub or Drive, extracts conversations, auto-schedules or grants authorization. It is a deterministic structural reference. Do not use a concurrent writer. Keep outputs outside workspace. The host must perform permission checks and semantic review. A verified snapshot is not an authenticated or encrypted backup.

For session batches, run `python scripts/memory.py plan-session WORKSPACE PACKAGE.json --scope chat:demo-chat --revision BASE --out PLAN.json`. The result is a proposed append-only file set, not a save. Host verifies BASE against actual branch head and applies atomically. Snapshot restoration validates into a new directory; never point it at an existing workspace. CLI requires exclusive local control of workspace and destination parent.
