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

VERSION = "3.0"
ACTIVITIES = {"chat": "chats", "work": "work", "codex": "codex"}
PROFILES = {"chat": "full", "work": "outcome", "codex": "technical"}
PROFILE_RULES = {
    "full": {"history": "all-accessible", "focus": ["identity", "personality", "training", "corrections", "context", "knowledge", "decisions", "state"]},
    "outcome": {"history": "selective", "focus": ["research", "sources", "findings", "deliverables", "decisions", "state"]},
    "technical": {"history": "selective", "focus": ["architecture", "technical-decisions", "code-references", "tests", "blockers", "state"]},
}
KINDS = {"user", "agent", "project", "shared", "environment"} | set(ACTIVITIES)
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

def entity_base(e):
    kind, owner = scope(e["kind"] + ":" + e["id"])
    if kind == "project":
        return f"projects/{owner}"
    if kind in ACTIVITIES:
        parent = e.get("project_id")
        base = f"projects/{ident(parent)}" if parent is not None else "standalone"
        return f"{base}/{ACTIVITIES[kind]}/{owner}"
    return f"entities/{kind}/{owner}"

def entity_path(e):
    return entity_base(e) + "/entity.json"

def record_path(record, entities):
    require(record["scope"] in entities, "Unknown record owner")
    rid = ident(record["id"])
    entity = entities[record["scope"]]
    if rid.startswith("skill--"):
        require(entity["kind"] == "agent" and record["type"] == "knowledge",
                "Skill paths are reserved for agent knowledge")
        parts = rid.split("--")[1:]
        require(len(parts) >= 2, "Skill ID requires a skill and leaf")
        for part in parts:
            ident(part)
            require("--" not in part, "Invalid skill path segment")
        return entity_base(entity) + "/skills/" + "/".join(parts) + ".md"
    return f"{entity_base(entity)}/memory/{record['type']}/{rid}.md"

def profile(e):
    require(e["kind"] in ACTIVITIES, "Not an activity")
    return e.get("memory_profile", PROFILES[e["kind"]])

def related_scopes(key, entities):
    require(key in entities, "Unknown entity")
    e = entities[key]
    result = {key}
    if e["kind"] in ACTIVITIES and e.get("project_id") is not None:
        result.add("project:" + e["project_id"])
    # A linked entity is a candidate, never an authorization. No sibling inheritance.
    result.update(link for link in e["links"] if scope(link)[0] in {"user", "agent", "shared", "environment"})
    return result

def activity_scopes(key, entities, allowed):
    require(key in entities and entities[key]["kind"] in ACTIVITIES, "Unknown activity")
    require(key in allowed and all(s in entities for s in allowed), "Missing authorized activity")
    permitted = related_scopes(key, entities)
    # The project is inherited when explicitly authorized, but never its other members.
    return [key] + sorted((permitted & set(allowed)) - {key})

def project_scopes(pid, entities, allowed):
    key = "project:" + ident(pid)
    require(key in entities and key in allowed, "Project not authorized")
    members = sorted(k for k,e in entities.items() if e["kind"] in ACTIVITIES and e.get("project_id") == pid)
    required = {key, *members}
    require(required <= set(allowed), "Full project recovery requires authorization for every member")
    require(all(s in entities for s in allowed), "Unknown authorized scope")
    related = set(required)
    for k in required:
        related.update(related_scopes(k, entities))
    return [key] + members + sorted((related & set(allowed)) - required)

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
                (rel.parts[0] in {"entities", "projects", "standalone"} and
                 p.suffix in {".json", ".md"}) or
                (rel.parts[0] in {"proposals", "archive-index"} and p.suffix == ".json")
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
                                             "skill_version": "0.4.0-alpha", "purpose": "memory-workspace"}))
    for name in ("entities", "projects", "standalone", "proposals", "archive-index"):
        (root / name).mkdir()

def validate_entity(e):
    require(isinstance(e, dict), "Entity must be object")
    required = {"id", "kind", "name", "links"}
    require(required <= set(e) <= required | {"project_id", "memory_profile"}, "Invalid entity fields")
    if e["kind"] in ACTIVITIES:
        if e.get("project_id") is not None:
            ident(e["project_id"])
        require(profile(e) in PROFILE_RULES, "Invalid memory profile")
    else:
        require(not ({"project_id", "memory_profile"} & set(e)), "Only activities have project/profile")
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
        if e["kind"] in ACTIVITIES:
            parent = e.get("project_id")
            if parent is not None:
                require("project:" + parent in entities, "Missing parent project")
            for link in e["links"]:
                kind, name = scope(link)
                require(kind not in ACTIVITIES, "Use a handoff instead of linking peer activities")
                if kind == "project":
                    require(name == parent, "Cross-project link")
        else:
            require(all(scope(x)[0] not in set(ACTIVITIES) | {"project"} for x in e["links"]),
                    "Global/project entity links may only reference global entities")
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
    domain = {rel: path for rel, path in paths.items()
              if rel.split("/")[0] in {"entities", "projects", "standalone"}}
    consumed = set()
    for rel, path in domain.items():
        if path.name == "entity.json":
            e = read(path)
            key = validate_entity(e)
            require(rel == entity_path(e) and key not in entities, "Entity path mismatch or duplicate ID")
            entities[key] = e
            consumed.add(rel)
    for rel, path in domain.items():
        if path.suffix == ".md":
            r = read_record(path)
            validate_record(r)
            require(rel == record_path(r, entities) and r["id"] not in records, "Record path mismatch")
            records[r["id"]] = r
            consumed.add(rel)
    validate_graph(entities, records)
    for rel, path in domain.items():
        if rel not in consumed and "/sessions/" in rel:
            session = read(path)
            validate_session(session, entities, records)
            require(rel == session_path(session, entities), "Session path mismatch")
            consumed.add(rel)
        elif rel not in consumed and "/handoffs/" in rel:
            handoff = read(path)
            validate_handoff(handoff, entities, records)
            require(rel == handoff_path(handoff), "Handoff path mismatch")
            consumed.add(rel)
    require(set(domain) == consumed, "Unrecognized hierarchy file")
    # Validate v0.4 continuity metadata as part of audit, backup and restore.
    try:
        from .continuity import load_index
    except ImportError:
        from continuity import load_index
    load_index(root, entities, records)
    return meta, entities, records

def session_path(session, entities):
    key = session["activity_scope"]
    require(key in entities, "Unknown session activity")
    return f"{entity_base(entities[key])}/sessions/{ident(session['id'])}.json"

def handoff_path(h):
    return f"projects/{ident(h['project_id'])}/handoffs/{ident(h['id'])}.json"

def validate_handoff(h, entities, records):
    fields = {"id", "project_id", "from_scope", "to_scope", "task", "record_ids", "source_refs", "created_at"}
    require(isinstance(h, dict) and set(h) == fields, "Invalid handoff fields")
    ident(h["id"])
    pid = ident(h["project_id"])
    require("project:" + pid in entities, "Unknown handoff project")
    source, target = h["from_scope"], h["to_scope"]
    require(source != target, "Self handoff")
    for key in (source,target):
        require(key in entities and entities[key]["kind"] in ACTIVITIES and
                entities[key].get("project_id") == pid, "Handoff must stay within project")
    require(isinstance(h["task"], str) and h["task"].strip(), "Empty handoff task")
    require(isinstance(h["record_ids"], list) and len(set(h["record_ids"])) == len(h["record_ids"]),
            "Invalid handoff records")
    for rid in h["record_ids"]:
        require(rid in records and records[rid]["scope"] in {source, "project:" + pid}, "Unrelated handoff record")
    require(isinstance(h["source_refs"],list) and h["source_refs"] and
            all(isinstance(s,str) and s.strip() for s in h["source_refs"]), "Missing handoff evidence")
    require(datetime.fromisoformat(h["created_at"].replace("Z","+00:00")).tzinfo is not None, "Missing timezone")

def plan_handoff(root, h, allowed, out):
    _, entities, records = inspect(root)
    validate_handoff(h, entities, records)
    require({h["from_scope"],h["to_scope"],"project:"+h["project_id"]} <= set(allowed),
            "Handoff authorization missing")
    visible = {r["id"] for r in load(root, [h["from_scope"], "project:"+h["project_id"]])["records"]}
    require(set(h["record_ids"]) <= visible, "Handoff includes inactive or deleted records")
    rel = handoff_path(h)
    require(rel not in safe_tree(root), "Handoff exists")
    body = encode(h).decode()
    new_file(outside(root,out),encode({"status":"unsaved-proposal","files":{rel:body},"sha256":{rel:digest(body.encode())}}))
    return {"status":"unsaved-proposal","path":rel}

def validate_session(session, entities, records):
    fields = {"id", "activity_scope", "platform", "model", "coverage", "source_refs", "record_ids",
              "omissions", "created_at", "base_revision", "conversation_id"}
    require(isinstance(session, dict) and set(session) == fields, "Invalid session fields")
    ident(session["id"])
    key = session["activity_scope"]
    require(key in entities and entities[key]["kind"] in ACTIVITIES, "Unknown activity")
    require(session["coverage"] in {"partial", "complete-export", "unknown"}, "Invalid coverage")
    for field in ("platform", "model", "base_revision"):
        require(isinstance(session[field], str) and bool(session[field].strip()), "Missing session metadata")
    require(session["conversation_id"] is None or isinstance(session["conversation_id"], str),
            "Invalid platform conversation ID")
    require(datetime.fromisoformat(session["created_at"].replace("Z", "+00:00")).tzinfo is not None,
            "Session timestamp needs timezone")
    for field in ("source_refs", "record_ids", "omissions"):
        require(isinstance(session[field], list) and all(isinstance(x, str) and x.strip() for x in session[field]),
                "Invalid session list")
    require(len(set(session["record_ids"])) == len(session["record_ids"]), "Duplicate session records")
    require(all(x in records for x in session["record_ids"]), "Missing session record")
    require(all(records[x]["scope"] in related_scopes(key,entities) for x in session["record_ids"]),
            "Session references unrelated records")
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
    key = session["activity_scope"]
    permitted = set(activity_scopes(key, entities, allowed_scopes))
    require(set(allowed_scopes) <= related_scopes(key, entities), "Unrelated write scope")
    files, ids = {}, []
    for record in package["records"]:
        validate_record(record)
        require(record["scope"] in permitted, "Scope not authorized")
        require(record["id"] not in records, "Duplicate record ID")
        require(not any(r["scope"] == record["scope"] and r["type"] == record["type"] and
                        r["content"] == record["content"] and r["status"] == record["status"]
                        for r in records.values()), "Duplicate content")
        records[record["id"]] = record
        ids.append(record["id"])
        files[record_path(record, entities)] = encode_record(record).decode()
    require(set(session["record_ids"]) == set(ids), "Session record IDs do not match batch")
    validate_graph(entities, records)
    validate_session(session, entities, records)
    files[session_path(session, entities)] = encode(session).decode()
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
    new_file(Path(root) / entity_path(entity), encode(entity))

def save(root, record):
    _, entities, records = inspect(root)
    validate_record(record)
    require(record["id"] not in records, "Duplicate record ID")
    require(not any(r["scope"] == record["scope"] and r["type"] == record["type"] and
                    r["content"] == record["content"] and r["status"] == record["status"] for r in records.values()),
            "Duplicate content")
    records[record["id"]] = record
    validate_graph(entities, records)
    target = Path(root) / record_path(record, entities)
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

def hierarchy(root):
    meta, entities, _ = inspect(root)
    projects = {}
    standalone = []
    for k,e in sorted(entities.items()):
        if e["kind"] == "project":
            projects[e["id"]] = {"scope":k, "name":e["name"], "path":entity_base(e), "members":[]}
    for k,e in sorted(entities.items()):
        if e["kind"] in ACTIVITIES:
            entry = {"scope":k,"name":e["name"],"path":entity_base(e),"memory_profile":profile(e)}
            parent = e.get("project_id")
            if parent is None:
                standalone.append(entry)
            else:
                projects[parent]["members"].append(entry)
    return {"workspace_id":meta["workspace_id"],"projects":projects,"standalone":standalone,
            "global_entities":[k for k,e in sorted(entities.items()) if e["kind"] not in set(ACTIVITIES)|{"project"}]}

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
    for cmd in ("init", "entity", "save", "audit", "load", "recover", "backup", "verify", "plan-session", "restore-snapshot", "recall", "tree", "recover-project", "recover-activity", "plan-handoff", "profile"):
        p = sub.add_parser(cmd)
        p.add_argument("root")
        if cmd == "init":
            p.add_argument("--id", required=True)
        if cmd in {"entity", "save", "plan-session", "plan-handoff"}:
            p.add_argument("input")
        if cmd in {"load", "recover", "plan-session", "recall", "recover-project", "recover-activity", "plan-handoff"}:
            p.add_argument("--scope", action="append", required=True)
        if cmd in {"recover", "backup", "plan-session", "restore-snapshot", "recover-project", "recover-activity", "plan-handoff"}:
            p.add_argument("--out", required=True)
        if cmd == "plan-session":
            p.add_argument("--revision", required=True)
        if cmd == "recover-project":
            p.add_argument("--project", required=True)
        if cmd in {"recover-activity", "profile"}:
            p.add_argument("--activity", required=True)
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
        elif args.cmd == "tree":
            result = hierarchy(args.root)
        elif args.cmd == "profile":
            _, entities, _ = inspect(args.root)
            p = profile(entities[args.activity])
            result = {"profile":p, **PROFILE_RULES[p]}
        elif args.cmd == "recover-project":
            _, entities, _ = inspect(args.root)
            scopes = project_scopes(args.project, entities, args.scope)
            recover(args.root, scopes, args.out)
            result = {"generated":args.out,"scopes":scopes}
        elif args.cmd == "recover-activity":
            _, entities, _ = inspect(args.root)
            scopes = activity_scopes(args.activity, entities, args.scope)
            recover(args.root, scopes, args.out)
            result = {"generated":args.out,"scopes":scopes}
        elif args.cmd == "plan-handoff":
            result = plan_handoff(args.root, read(Path(args.input)), args.scope, args.out)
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
