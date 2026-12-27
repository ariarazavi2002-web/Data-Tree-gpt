"""Build a generic distributable skill; explicit code-only allowlist."""
import argparse
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parent.parent
FILES = ("SKILL.md","README.md","SECURITY.md","CHANGELOG.md",
         "references/architecture.md","references/storage.md","references/initialize.md",
         "references/load.md","references/save.md","references/recovery.md","references/audit.md",
         "references/cli.md","references/acceptance.md","references/research-notes.md",
         "references/github-adapter.md","references/archive-adapter.md","references/compatibility.md","references/commands.md","references/hierarchy.md","references/memory-profiles.md","references/handoffs.md","references/continuity.md",
         "assets/schemas/record.schema.json","assets/templates/session.json","assets/templates/entity.json","assets/templates/recovery-test.json","assets/templates/project.json","assets/templates/activity.json","assets/templates/handoff.json","assets/schemas/entity.schema.json",
         "examples/chat.json","examples/record.json","scripts/memory.py","scripts/continuity.py","scripts/github_sync.py","scripts/drive_archive.py","assets/schemas/sync-batch.schema.json","scripts/package_skill.py")

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",required=True)
    args = p.parse_args()
    out = Path(args.out)
    if out.exists() or out.is_symlink() or any(p.is_symlink() for p in out.parents):
        raise ValueError("Output exists or is unsafe")
    with zipfile.ZipFile(out,"x",zipfile.ZIP_DEFLATED) as z:
        for name in FILES:
            path = ROOT / name
            if not path.is_file() or path.is_symlink() or any(p.is_symlink() for p in path.parents):
                raise ValueError("Missing or unsafe package file: "+name)
            z.write(path,"data-tree-gpt/"+name)
    print(out)

if __name__ == "__main__":
    main()
