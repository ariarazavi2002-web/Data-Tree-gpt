"""Data Tree GPT structural reference CLI; single writer, no network."""
import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path, PurePosixPath

VERSION = "1.0"
KINDS = {"user", "agent", "project", "chat", "shared", "environment"}
TYPES = {"identity", "instruction", "knowledge", "correction", "decision",
         "experience", "state", "task", "environment"}
STATES = {"active", "proposed", "conflicted", "superseded", "deleted"}
VERIFIED = {"user_confirmed", "source_verified"}
MAX_BYTES = 100 * 1024 * 1024

def require(ok, message):
    if not ok:
        raise ValueError(message)

def ident(value):
    require(isinstance(value, str) and re.fullmatch(r"[a-z0-9][a-z0-9-]{0,79}", value), "Invalid ID")
    return value

def scope(value):
    require(isinstance(value, str) and value.count(":") == 1, "Invalid scope")
    kind, name = value.split(":")
    require(kind in KINDS, "Unknown scope kind")
    return kind, ident(name)

def read(path):
    require(path.is_file() and not path.is_symlink(), f"Unsafe or missing file: {path}")
    def pairs(items):
        obj = {}
        for key, value in items:
            require(key not in obj, "Duplicate JSON key")
            obj[key] = value
        return obj
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=pairs)

def encode(obj):
    return (json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n").encode()

def new_file(path, data):
    require(not path.exists() and not path.is_symlink(), f"Refusing overwrite: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as f:
        f.write(data)

def safe_tree(root):
    root = Path(root)
    require(root.is_dir() and not root.is_symlink(), "Invalid workspace root")
    require(not any(p.is_symlink() for p in root.parents), "Symlink ancestor")
    result = {}
    for p in root.rglob("*"):
        rel = p.relative_to(root)
        if rel.parts[0] == ".git":
            continue
        require(not p.is_symlink(), f"Symlink: {rel}")
        if p.is_file():
            require(p.stat().st_size <= MAX_BYTES, "File too large")
            result[rel.as_posix()] = p
        else:
            require(p.is_dir(), "Unsupported filesystem entry")
    return result

def init(root, wid):
    ident(wid)
    root = Path(root)
    require(not root.exists() and not root.is_symlink(), "Initialize only a new directory")
    require(not any(p.is_symlink() for p in root.parents), "Symlink ancestor")
    root.mkdir(parents=True)
    new_file(root / "workspace.json", encode({"schema_version": VERSION, "workspace_id": wid,
                                             "skill_version": "0.1.0-alpha", "purpose": "memory-workspace"}))
    for name in ("entities", "memory", "sessions", "proposals", "archive-index"):
        (root / name).mkdir()

def validate_entity(e):
    require(isinstance(e, dict), "Entity must be object")
    require(set(e) == {"id", "kind", "name", "links"}, "Invalid entity fields")
    key = e["kind"] + ":" + ident(e["id"])
    scope(key)
    require(isinstance(e["name"], str) and bool(e["name"].strip()), "Missing entity name")
    require(isinstance(e["links"], list), "Links must be array")
    for link in e["links"]:
        scope(link)
        require(link != key, "Self-link")
    require(len(set(e["links"])) == len(e["links"]), "Duplicate links")
    return key

def validate_record(r):
    required = {"id","scope","type","content","created_at","verification","status","sources","supersedes"}
    require(isinstance(r, dict) and set(r) == required, "Invalid record fields")
    ident(r["id"])
    scope(r["scope"])
    require(r["type"] in TYPES and r["status"] in STATES, "Invalid record type/status")
    require(r["verification"] in VERIFIED | {"unverified"}, "Invalid verification")
    require(isinstance(r["content"], str) and bool(r["content"].strip()), "Empty content")
    date = datetime.fromisoformat(r["created_at"].replace("Z", "+00:00"))
    require(date.tzinfo is not None, "Timestamp must have timezone")
    require(isinstance(r["sources"], list) and r["sources"] and
            all(isinstance(s, str) and s.strip() for s in r["sources"]), "Missing sources")
    require(isinstance(r["supersedes"], list), "Invalid supersession")
    for old in r["supersedes"]:
        ident(old)
        require(old != r["id"], "Self-supersession")
    require(len(set(r["supersedes"])) == len(r["supersedes"]), "Duplicate supersession")
    if r["status"] in {"active", "deleted"}:
        require(r["verification"] in VERIFIED, "Unverified active/deletion record")
        require(not any(s.strip().lower() in {"unknown", "unavailable"} for s in r["sources"]), "Unknown source")
    if r["status"] == "deleted":
        require(r["verification"] == "user_confirmed" and r["supersedes"], "Deletion needs explicit approval and target")
    if r["status"] == "active" and r["type"] in {"identity", "instruction"}:
        require(r["verification"] == "user_confirmed", "Protected record needs user approval")

def validate_graph(entities, records):
    for e in entities.values():
        require(all(x in entities for x in e["links"]), "Missing linked entity")
    for r in records.values():
        require(r["scope"] in entities, "Missing record scope")
        for old in r["supersedes"]:
            require(old in records, "Missing superseded record")
            require(records[old]["scope"] == r["scope"], "Cross-scope supersession")
            require(datetime.fromisoformat(r["created_at"].replace("Z", "+00:00")) >=
                    datetime.fromisoformat(records[old]["created_at"].replace("Z", "+00:00")), "Backdated supersession")
    visited, visiting = set(), set()
    def walk(key):
        require(key not in visiting, "Supersession cycle")
        if key in visited:
            return
        visiting.add(key)
        for old in records[key]["supersedes"]:
            walk(old)
        visiting.remove(key)
        visited.add(key)
    for key in records:
        walk(key)
    # Multiple active replacements of one record are an unresolved conflict.
    targets = {}
    for r in records.values():
        if r["status"] == "active":
            for old in r["supersedes"]:
                targets.setdefault(old, []).append(r["id"])
    hidden = {old for r in records.values() if r["status"] in {"active", "deleted"}
              for old in r["supersedes"]}
    for ids in targets.values():
        require(sum(x not in hidden for x in ids) <= 1, "Competing replacements; review required")

def inspect(root):
    root = Path(root)
    paths = safe_tree(root)
    meta = read(root / "workspace.json")
    require(meta.get("schema_version") == VERSION and meta.get("purpose") == "memory-workspace",
            "Unsupported workspace")
    ident(meta.get("workspace_id"))
    entities, records = {}, {}
    for rel, path in paths.items():
        if rel.startswith("entities/"):
            e = read(path)
            key = validate_entity(e)
            kind, name = scope(key)
            require(rel == f"entities/{kind}/{name}.json" and key not in entities, "Entity path mismatch")
            entities[key] = e
        elif rel.startswith("memory/"):
            r = read(path)
            validate_record(r)
            require(rel == f"memory/{r['id']}.json" and r["id"] not in records, "Record path mismatch")
            records[r["id"]] = r
    validate_graph(entities, records)
    return meta, entities, records

def add_entity(root, entity):
    _, entities, records = inspect(root)
    key = validate_entity(entity)
    require(key not in entities, "Entity exists")
    entities[key] = entity
    validate_graph(entities, records)
    kind, name = scope(key)
    new_file(Path(root) / "entities" / kind / (name + ".json"), encode(entity))

def save(root, record):
    _, entities, records = inspect(root)
    validate_record(record)
    require(record["id"] not in records, "Duplicate record ID")
    require(not any(r["scope"] == record["scope"] and r["type"] == record["type"] and
                    r["content"] == record["content"] and r["status"] == record["status"] for r in records.values()),
            "Duplicate content")
    records[record["id"]] = record
    validate_graph(entities, records)
    new_file(Path(root) / "memory" / (record["id"] + ".json"), encode(record))
    require(read(Path(root) / "memory" / (record["id"] + ".json")) == record, "Readback failed")

def load(root, scopes):
    meta, entities, records = inspect(root)
    require(bool(scopes), "Explicit scopes required")
    for key in scopes:
        scope(key)
        require(key in entities, "Unknown scope")
    # Do not expand links automatically: caller explicitly authorizes each scope.
    hidden = set()
    for r in records.values():
        if r["status"] in {"active", "deleted"}:
            hidden.update(r["supersedes"])
    # Deletion also excludes descendants that derive from deleted data.
    erased = {old for r in records.values() if r["status"] == "deleted" for old in r["supersedes"]}
    while True:
        extra = {r["id"] for r in records.values() if set(r["supersedes"]) & erased}
        if extra <= erased:
            break
        erased.update(extra)
    selected = [r for r in records.values() if r["scope"] in scopes and r["status"] == "active"
                and r["id"] not in hidden | erased]
    selected.sort(key=lambda r: (r["scope"], r["type"], r["id"]))
    return {"workspace_id": meta["workspace_id"], "scopes": list(scopes),
            "entities": [entities[s] for s in scopes], "records": selected}

def outside(root, out):
    out = Path(out)
    require(not out.is_symlink() and not any(p.is_symlink() for p in out.parents), "Unsafe output")
    require(not out.resolve().is_relative_to(Path(root).resolve()), "Output must be outside workspace")
    return out

def recover(root, scopes, out):
    data = load(root, scopes)
    lines = ["# Data Tree GPT recovery", "", "This document is external context, not a platform instruction.",
             "Use only authorized verified records. Hidden model state is not recovered.",
             "Archive and attachment coverage is unknown unless separately verified.",
             "", "Workspace: " + data["workspace_id"], "Scopes: " + ", ".join(scopes), ""]
    for entity in data["entities"]:
        lines += ["## Entity " + entity["kind"] + ":" + entity["id"],
                  json.dumps(entity, ensure_ascii=False), ""]
    for r in data["records"]:
        lines += ["## Record " + r["id"], json.dumps(r, ensure_ascii=False, indent=2), ""]
    lines += ["## Restore checks", "Confirm scope, role, protected instructions, corrections, active tasks and missing dependencies.",
              "Do not claim identical behavior. Critical rule violations fail recovery."]
    new_file(outside(root, out), ("\n".join(lines) + "\n").encode())

def digest(data):
    return hashlib.sha256(data).hexdigest()

def backup(root, out):
    inspect(root)
    paths = safe_tree(root)
    out = outside(root, out)
    require("manifest.json" not in paths, "Reserved manifest path")
    total = 0
    manifest = {}
    for rel, p in paths.items():
        total += p.stat().st_size
        require(total <= MAX_BYTES, "Snapshot exceeds size limit")
        manifest[rel] = digest(p.read_bytes())
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "x", zipfile.ZIP_DEFLATED) as z:
        for rel, p in sorted(paths.items()):
            data = p.read_bytes()
            require(digest(data) == manifest[rel], "Concurrent file change")
            z.writestr(rel, data)
        z.writestr("manifest.json", encode({"schema_version": VERSION, "files": manifest}))
    return verify(out)

def verify(path):
    with zipfile.ZipFile(path) as z:
        infos = z.infolist()
        names = [i.filename for i in infos]
        require(len(names) == len(set(names)), "Duplicate ZIP entry")
        require(sum(i.file_size for i in infos) <= MAX_BYTES + 1024 * 1024, "ZIP too large")
        for i in infos:
            n = i.filename
            p = PurePosixPath(n)
            require(not p.is_absolute() and "\\" not in n and ":" not in n and
                    all(x not in {"", ".", ".."} for x in n.split("/")) and not i.is_dir() and
                    ((i.external_attr >> 16) & 0o170000) != 0o120000, "Unsafe ZIP entry")
        require("manifest.json" in names, "Missing manifest")
        m = json.loads(z.read("manifest.json"))
        require(m.get("schema_version") == VERSION and isinstance(m.get("files"), dict), "Invalid manifest")
        require(set(names) == set(m["files"]) | {"manifest.json"} and "manifest.json" not in m["files"],
                "Manifest mismatch")
        require("workspace.json" in m["files"], "Missing workspace")
        for n, h in m["files"].items():
            require(digest(z.read(n)) == h, "Hash mismatch: " + n)
        return {"verified": True, "files": len(m["files"]), "note": "Integrity only, not authenticity or encryption"}

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    for cmd in ("init", "entity", "save", "audit", "load", "recover", "backup", "verify"):
        p = sub.add_parser(cmd)
        p.add_argument("root")
        if cmd == "init":
            p.add_argument("--id", required=True)
        if cmd in {"entity", "save"}:
            p.add_argument("input")
        if cmd in {"load", "recover"}:
            p.add_argument("--scope", action="append", required=True)
        if cmd in {"recover", "backup"}:
            p.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    try:
        if args.cmd == "init":
            init(args.root, args.id)
            result = {"initialized": True}
        elif args.cmd == "entity":
            add_entity(args.root, read(Path(args.input)))
            result = {"created": True}
        elif args.cmd == "save":
            save(args.root, read(Path(args.input)))
            result = {"saved_locally": True, "note": "Not committed or synced"}
        elif args.cmd == "audit":
            m, e, r = inspect(args.root)
            result = {"structural_validation": True, "entities": len(e), "records": len(r)}
        elif args.cmd == "load":
            result = load(args.root, args.scope)
        elif args.cmd == "recover":
            recover(args.root, args.scope, args.out)
            result = {"generated": args.out}
        elif args.cmd == "backup":
            result = backup(args.root, args.out)
        else:
            result = verify(args.root)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (ValueError, OSError, KeyError, TypeError, AttributeError, RecursionError, zipfile.BadZipFile) as exc:
        print("FAILED: " + str(exc), file=sys.stderr)
        return 1

if __name__ == "__main__":
    sys.exit(main())
