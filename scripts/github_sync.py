"""GitHub private-workspace adapter for an explicitly authorized sync plan.

Uses the Git object API and a non-forced branch advance. Auth is supplied by the
operator outside chat; no credentials or workspace payloads are logged.
"""
import base64
import hashlib
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from urllib.parse import quote

try:
    from . import memory as m
    from .continuity import validate_plan
except ImportError:
    import memory as m
    from continuity import validate_plan


def git_blob_sha(data):
    return hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("Unexpected GitHub redirect; recheck repository identity")


class GitHubSync:
    def __init__(self, repo, branch, request):
        m.require(re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo), "Invalid repository name")
        m.require(repo.lower().split("/")[1] != "data-tree-gpt", "Skill repository is not a memory target")
        m.require(re.fullmatch(r"[A-Za-z0-9._/-]+", branch) and not any(
            x in {"", ".", ".."} for x in branch.split("/")) and ".." not in branch, "Invalid branch")
        self.repo = repo
        self.branch = branch
        self.request = request
        self.base = "/repos/" + repo

    @classmethod
    def from_env(cls, repo, branch):
        token = os.environ.get("DATA_TREE_GITHUB_TOKEN")
        m.require(bool(token), "DATA_TREE_GITHUB_TOKEN missing; use a least-privilege private repo credential")
        opener = urllib.request.build_opener(NoRedirect())
        def request(method, path, body=None):
            data = json.dumps(body).encode() if body is not None else None
            req = urllib.request.Request("https://api.github.com" + path, data=data, method=method,
                                         headers={"Authorization": "Bearer " + token,
                                                  "Accept": "application/vnd.github+json",
                                                  "Content-Type": "application/json",
                                                  "User-Agent": "data-tree-gpt"})
            try:
                with opener.open(req, timeout=30) as response:
                    return json.loads(response.read())
            except urllib.error.HTTPError as exc:
                # The response may echo private data; do not print it.
                raise ValueError(f"GitHub {method} returned HTTP {exc.code}; inspect authorized destination and permissions") from None
        return cls(repo, branch, request)

    def private(self):
        repo = self.request("GET", self.base)
        m.require(repo.get("private") is True and repo.get("full_name", "").lower() == self.repo.lower()
                  and repo.get("archived") is not True, "Destination must be the exact writable private repository")

    def head(self):
        return self.request("GET", self.base + "/git/ref/heads/" + quote(self.branch, safe="/"))["object"]["sha"]

    def tree(self, commit):
        tree_sha = self.request("GET", self.base + "/git/commits/" + commit)["tree"]["sha"]
        tree = self.request("GET", self.base + "/git/trees/" + tree_sha + "?recursive=1")
        m.require(not tree.get("truncated"), "Remote tree is truncated")
        result = {}
        for e in tree["tree"]:
            if e["type"] == "tree":
                continue
            m.require(e["type"] == "blob" and e["mode"] in {"100644", "100755"}, "Unexpected remote entry type")
            result[e["path"]] = e["sha"]
        return tree_sha, result

    def pull(self, destination, workspace_id):
        """Read a private workspace at one immutable revision into a new directory."""
        from pathlib import Path
        import tempfile
        import shutil
        m.ident(workspace_id)
        destination = Path(destination)
        m.require(not destination.exists() and not destination.is_symlink() and destination.parent.is_dir()
                  and not any(p.is_symlink() for p in destination.parents), "Unsafe snapshot destination")
        self.private()
        commit = self.head()
        m.require(re.fullmatch(r"[0-9a-f]{40}", commit), "Invalid remote commit")
        _, tree = self.tree(commit)
        stage = Path(tempfile.mkdtemp(prefix=".data-tree-pull-", dir=destination.parent))
        try:
            total = 0
            for rel, sha in sorted(tree.items()):
                parts = rel.split("/")
                m.require(all(p not in {"", ".", "..", ".git"} for p in parts)
                          and "\\" not in rel and ":" not in rel, "Unsafe remote path")
                m.require(rel in {"workspace.json","README.md",".gitignore"} or
                          (parts[0] in {"entities","projects","standalone"} and parts[-1].endswith((".json",".md"))) or
                          (parts[0] in {"archive-index","proposals"} and parts[-1].endswith(".json")),
                          "Unknown remote file")
                data = self.request("GET", self.base + "/git/blobs/" + sha)
                m.require(data.get("encoding") == "base64", "Unsupported GitHub encoding")
                raw = base64.b64decode(data["content"])
                total += len(raw)
                m.require(total <= m.MAX_BYTES and git_blob_sha(raw) == sha, "Remote snapshot size or checksum mismatch")
                m.new_file(stage / rel, raw)
            meta, _, _ = m.inspect(stage)
            m.require(meta["workspace_id"] == workspace_id, "Workspace ID does not match approved destination")
            self.private()
            m.require(not destination.exists(), "Snapshot destination appeared")
            stage.rename(destination)
            return commit
        finally:
            if stage.exists():
                shutil.rmtree(stage)

    def publish(self, root, plan):
        validate_plan(root, plan)
        self.private()
        expected = plan["base_revision"]
        m.require(isinstance(expected, str) and re.fullmatch(r"[0-9a-f]{40}", expected), "Expected exact Git commit SHA")
        m.require(self.head() == expected, "Remote HEAD changed; re-read and replan")
        tree_sha, remote = self.tree(expected)
        local = {rel: git_blob_sha(path.read_bytes()) for rel, path in m.safe_tree(root).items()}
        m.require(remote == local, "Local snapshot does not match pinned remote tree")
        if not plan["files"]:
            return {"status": "already-synced", "revision": expected, "files": 0}
        # Verify the full resulting workspace before any remote write.
        import tempfile
        from pathlib import Path
        try:
            from .continuity import apply_to_fresh_copy
        except ImportError:
            from continuity import apply_to_fresh_copy
        with tempfile.TemporaryDirectory(prefix="data-tree-verify-") as tmp:
            apply_to_fresh_copy(root, plan, Path(tmp) / "candidate")
        self.private()
        m.require(self.head() == expected, "Remote HEAD changed; re-read and replan")
        entries = []
        wanted = dict(remote)
        for rel, content in sorted(plan["files"].items()):
            payload = content.encode()
            sha = git_blob_sha(payload)
            blob = self.request("POST", self.base + "/git/blobs",
                                {"content": base64.b64encode(payload).decode("ascii"), "encoding": "base64"})
            m.require(blob["sha"] == sha, "GitHub blob readback mismatch")
            entries.append({"path": rel, "mode": "100644", "type": "blob", "sha": sha})
            wanted[rel] = sha
        new_tree = self.request("POST", self.base + "/git/trees", {"base_tree": tree_sha, "tree": entries})["sha"]
        commit = self.request("POST", self.base + "/git/commits", {"message": "Data Tree: verified incremental sync",
                             "tree": new_tree, "parents": [expected]})["sha"]
        self.private()
        m.require(self.head() == expected, "Remote HEAD changed before branch update; proposal not saved")
        # No force update. GitHub rejects non-fast-forward races; the final ref
        # and complete commit tree are re-read before declaring success.
        self.request("PATCH", self.base + "/git/refs/heads/" + quote(self.branch, safe="/"), {"sha": commit, "force": False})
        m.require(self.head() == commit, "Branch advanced but readback differs; persistence uncertain")
        _, actual = self.tree(commit)
        m.require(actual == wanted, "Committed tree differs; persistence uncertain")
        return {"status": "remote-verified", "workspace_id": plan["workspace_id"], "repo": self.repo,
                "branch": self.branch, "prior_revision": expected, "revision": commit,
                "files": sorted(plan["files"])}
