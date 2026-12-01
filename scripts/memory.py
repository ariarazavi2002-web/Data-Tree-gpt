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

VERSION = "2.0"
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

def record_path(record):
    kind, owner = scope(record["scope"])
    return f"memory/{kind}/{owner}/{ident(record['id'])}.md"

def encode_record(record):
    meta = {k: v for k, v in record.items() if k != "content"}
    return ("---\n" + json.dumps(meta, ensure_ascii=False, sort_keys=True, allow_nan=False) +
            "\n---\n" + record["content"]).encode("utf-8")

def read_record(path):
    require(path.is_file() and not path.is_symlink(), "Unsafe record")
    raw = path.read_bytes().decode("utf-8")
    require(raw.startswith("---\n"), "Missing frontmatter")
    header, sep, body = raw[4:].partition("\n---\n")
    require(bool(sep), "Invalid frontmatter")
    def pairs(items):
        obj = {}
        for key, value in items:
            require(key not in obj, "Duplicate frontmatter key")
            obj[key] = value
        return obj
    meta = json.loads(header, object_pairs_hook=pairs)
    require(isinstance(meta, dict) and "content" not in meta, "Invalid frontmatter")
    return {**meta, "content": body}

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
            name = rel.as_posix()
            allowed = (
                name in {"workspace.json", "README.md", ".gitignore"} or
                (rel.parts[0] in {"entities", "sessions", "proposals", "archive-index"} and
                 p.suffix == ".json") or
                (rel.parts[0] == "memory" and p.suffix == ".md")
            )
            require(allowed, "Unexpected workspace file; review before capture: " + name)
            require(not any(part.startswith(".") for part in rel.parts) or name == ".gitignore",
                    "Hidden workspace data is forbidden")
            result[name] = p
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
                                             "skill_version": "0.2.0-alpha", "purpose": "memory-workspace"}))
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
            if records[old]["type"] in {"identity", "instruction"} and r["status"] in {"active", "deleted"}:
                require(r["verification"] == "user_confirmed", "Protected target needs user approval")
                require(r["status"] == "deleted" or r["type"] == records[old]["type"], "Protected target type mismatch")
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
            r = read_record(path)
            validate_record(r)
            require(rel == record_path(r) and r["id"] not in records, "Record path mismatch")
            records[r["id"]] = r
    validate_graph(entities, records)
    for rel, path in paths.items():
        if rel.startswith("sessions/"):
            session = read(path)
            validate_session(session, entities, records)
            require(rel == session_path(session), "Session path mismatch")
    return meta, entities, records

def session_path(session):
    return f"sessions/{ident(session['chat_id'])}/{ident(session['id'])}.json"

def validate_session(session, entities, records):
    fields = {"id", "chat_id", "platform", "model", "coverage", "source_refs", "record_ids",
              "omissions", "created_at", "base_revision", "conversation_id"}
    require(isinstance(session, dict) and set(session) == fields, "Invalid session fields")
    ident(session["id"])
    require("chat:" + ident(session["chat_id"]) in entities, "Unknown chat")
    require(session["coverage"] in {"partial", "complete-export", "unknown"}, "Invalid coverage")
    for key in ("platform", "model", "base_revision"):
        require(isinstance(session[key], str) and bool(session[key].strip()), "Missing session metadata")
    require(session["conversation_id"] is None or isinstance(session["conversation_id"], str),
            "Invalid platform conversation ID")
    require(datetime.fromisoformat(session["created_at"].replace("Z", "+00:00")).tzinfo is not None,
            "Session timestamp needs timezone")
    for key in ("source_refs", "record_ids", "omissions"):
        require(isinstance(session[key], list) and all(isinstance(x, str) and x.strip() for x in session[key]),
                "Invalid session list")
    require(len(set(session["record_ids"])) == len(session["record_ids"]), "Duplicate session records")
    require(all(x in records for x in session["record_ids"]), "Missing session record")
    if session["coverage"] == "complete-export":
        require(bool(session["source_refs"]) and not session["omissions"], "Complete export requires evidence")

def plan_session(root, package, allowed_scopes, revision, out):
    """Validate an entire session and emit an immutable proposed file set; do not write workspace."""
    meta, entities, records = inspect(root)
    require(isinstance(package, dict) and set(package) == {"session", "records"}, "Invalid package")
    require(isinstance(package["records"], list), "Records must be a list")
    session = package["session"]
    require(isinstance(session, dict) and session.get("base_revision") == revision, "Base revision mismatch")
    require(bool(allowed_scopes) and all(s in entities for s in allowed_scopes), "Unknown allowed scope")
    require("chat:" + ident(session["chat_id"]) in allowed_scopes, "Chat scope not authorized")
    files, ids = {}, []
    for record in package["records"]:
        validate_record(record)
        require(record["scope"] in allowed_scopes, "Scope not authorized")
        require(record["id"] not in records, "Duplicate record ID")
        require(not any(r["scope"] == record["scope"] and r["type"] == record["type"] and
                        r["content"] == record["content"] and r["status"] == record["status"]
                        for r in records.values()), "Duplicate content")
        records[record["id"]] = record
        ids.append(record["id"])
        files[record_path(record)] = encode_record(record).decode()
    require(set(session["record_ids"]) == set(ids), "Session record IDs do not match batch")
    validate_graph(entities, records)
    validate_session(session, entities, records)
    files[session_path(session)] = encode(session).decode()
    existing = safe_tree(root)
    require(not set(files) & set(existing), "Plan would overwrite existing file")
    plan = {"schema_version": VERSION, "workspace_id": meta["workspace_id"],
            "base_revision": revision, "allowed_scopes": sorted(set(allowed_scopes)),
            "files": files, "sha256": {p: digest(t.encode()) for p, t in files.items()},
            "status": "unsaved-proposal"}
    new_file(outside(root, out), encode(plan))
    return {"planned": len(files), "status": "unsaved-proposal", "output": str(out)}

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
    target = Path(root) / record_path(record)
    new_file(target, encode_record(record))
    require(read_record(target) == record, "Readback failed")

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

def recall(root, scopes, query, budget):
    """Bounded task retrieval. Core records are never silently truncated."""
    require(isinstance(budget, int) and budget > 0, "Budget must be positive")
    data = load(root, scopes)
    terms = {t.casefold() for t in re.findall(r"\w+", query) if len(t) > 1}
    core_types = {"identity", "instruction", "correction", "state", "task"}
    core = [r for r in data["records"] if r["type"] in core_types]
    optional = [r for r in data["records"] if r["type"] not in core_types]
    def score(record):
        words = set(re.findall(r"\w+", record["content"].casefold()))
        return len(terms & words)
    optional.sort(key=lambda r: (-score(r), r["id"]))
    result = {**data, "records": core[:]}
    result["retrieval"] = {"method": "keyword", "budget_chars": budget, "omitted_ids": [],
                           "core_over_budget": False}
    used = len(json.dumps(core,ensure_ascii=False))
    if used > budget:
        result["retrieval"]["core_over_budget"] = True
    for r in optional:
        cost = len(json.dumps(r,ensure_ascii=False)) + 2
        if (not terms or score(r)) and used + cost <= budget:
            result["records"].append(r)
            used += cost
        else:
            result["retrieval"]["omitted_ids"].append(r["id"])
    result["retrieval"]["record_chars"] = used
    return result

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

def restore_snapshot(archive, destination):
    """Restore only to a new directory, verifying hash and structural integrity before publication."""
    dest = Path(destination)
    require(not dest.exists() and not dest.is_symlink(), "Restore destination already exists")
    require(dest.parent.is_dir() and not any(p.is_symlink() for p in dest.parents), "Unsafe destination parent")
    verify(archive)
    import shutil
    stage = Path(tempfile.mkdtemp(prefix=".data-tree-restore-", dir=dest.parent))
    try:
        with zipfile.ZipFile(archive) as z:
            # Revalidate the same open archive before writing, including paths and hashes.
            manifest = json.loads(z.read("manifest.json"))["files"]
            names = [i.filename for i in z.infolist()]
            require(len(names) == len(set(names)) and set(names) == set(manifest) | {"manifest.json"}, "Archive changed")
            require(sum(i.file_size for i in z.infolist()) <= MAX_BYTES + 1024 * 1024, "Archive too large")
            for rel, expected in manifest.items():
                require(rel != "manifest.json" and not PurePosixPath(rel).is_absolute() and
                        "\\" not in rel and ":" not in rel and
                        all(p not in {"", ".", "..", ".git"} for p in rel.split("/")), "Unsafe restore path")
                info = z.getinfo(rel)
                require(not info.is_dir() and ((info.external_attr >> 16) & 0o170000) != 0o120000, "Unsafe entry")
                data = z.read(rel)
                require(digest(data) == expected, "Hash mismatch")
                new_file(stage / rel, data)
        inspect(stage)
        require(not dest.exists() and not dest.is_symlink(), "Destination appeared during restore")
        # Single-writer contract: caller must exclusively control destination parent.
        stage.rename(dest)
        return {"restored": str(dest), "structural_validation": True}
    finally:
        if stage.exists():
            shutil.rmtree(stage)

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    for cmd in ("init", "entity", "save", "audit", "load", "recover", "backup", "verify", "plan-session", "restore-snapshot", "recall"):
        p = sub.add_parser(cmd)
        p.add_argument("root")
        if cmd == "init":
            p.add_argument("--id", required=True)
        if cmd in {"entity", "save", "plan-session"}:
            p.add_argument("input")
        if cmd in {"load", "recover", "plan-session", "recall"}:
            p.add_argument("--scope", action="append", required=True)
        if cmd in {"recover", "backup", "plan-session", "restore-snapshot"}:
            p.add_argument("--out", required=True)
        if cmd == "plan-session":
            p.add_argument("--revision", required=True)
        if cmd == "recall":
            p.add_argument("--query", required=True)
            p.add_argument("--budget-chars", type=int, default=16000)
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
        elif args.cmd == "recall":
            result = recall(args.root, args.scope, args.query, args.budget_chars)
        elif args.cmd == "recover":
            recover(args.root, args.scope, args.out)
            result = {"generated": args.out}
        elif args.cmd == "backup":
            result = backup(args.root, args.out)
        elif args.cmd == "plan-session":
            result = plan_session(args.root, read(Path(args.input)), args.scope, args.revision, args.out)
        elif args.cmd == "restore-snapshot":
            result = restore_snapshot(args.root, args.out)
        else:
            result = verify(args.root)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (ValueError, OSError, KeyError, TypeError, AttributeError, RecursionError, zipfile.BadZipFile) as exc:
        print("FAILED: " + str(exc), file=sys.stderr)
        return 1

if __name__ == "__main__":
    sys.exit(main())
