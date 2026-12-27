"""Private Drive archive adapter. Binary bytes never enter the memory Git tree."""
import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

try:
    from . import memory as m
    from .continuity import verify_asset_bytes
except ImportError:
    import memory as m
    from continuity import verify_asset_bytes

API = "https://www.googleapis.com/drive/v3"
UPLOAD = "https://www.googleapis.com/upload/drive/v3"
CHUNK = 8 * 1024 * 1024
ID = re.compile(r"^[A-Za-z0-9_-]{1,256}$")


class DriveError(ValueError):
    def __init__(self, status):
        self.status = status
        super().__init__(f"Drive returned HTTP {status}; no verified completion")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class DriveArchive:
    def __init__(self, folder, request, allowed_permissions=()):
        m.require(ID.fullmatch(folder), "Use exact private folder ID")
        self.folder = folder
        self.request = request
        self.allowed_permissions = set(allowed_permissions)

    @classmethod
    def from_env(cls, folder, allowed_permissions=()):
        token = os.environ.get("DATA_TREE_DRIVE_TOKEN")
        m.require(bool(token), "DATA_TREE_DRIVE_TOKEN missing; authorize the private folder outside chat")
        opener = urllib.request.build_opener(NoRedirect())
        def request(method, url, data=None, headers=None):
            parsed = urllib.parse.urlsplit(url)
            m.require(parsed.scheme == "https" and parsed.netloc == "www.googleapis.com",
                      "Unexpected Drive endpoint")
            req = urllib.request.Request(url, data=data, method=method, headers={
                "Authorization": "Bearer " + token, **(headers or {})})
            try:
                return opener.open(req, timeout=90)
            except urllib.error.HTTPError as exc:
                if exc.code == 308:
                    return exc
                exc.close()
                raise DriveError(exc.code) from None
        return cls(folder, request, allowed_permissions)

    def json(self, method, url, obj=None):
        data = m.encode(obj) if obj is not None else None
        with self.request(method, url, data, {"Content-Type": "application/json"}) as response:
            return json.loads(response.read())

    def metadata(self, fid):
        m.require(ID.fullmatch(fid), "Invalid Drive file ID")
        return self.json("GET", API + "/files/" + fid + "?fields=id,name,mimeType,parents,trashed,size,driveId,ownedByMe")

    def private(self, fid):
        m.require(ID.fullmatch(fid), "Invalid Drive file ID")
        page = None
        seen = set()
        owners = 0
        while True:
            query = {"fields": "nextPageToken,permissions(id,type,role,deleted)", "pageSize": 100}
            if page:
                query["pageToken"] = page
            result = self.json("GET", API + "/files/" + fid + "/permissions?" + urllib.parse.urlencode(query))
            for perm in result.get("permissions", []):
                if perm.get("deleted"):
                    continue
                m.require(perm.get("type") == "user", "Archive must not have public, domain or group permissions")
                if perm.get("role") == "owner":
                    owners += 1
                else:
                    m.require(perm.get("id") in self.allowed_permissions, "Unapproved archive collaborator")
            page = result.get("nextPageToken")
            if not page:
                break
            m.require(page not in seen, "Repeated permission page")
            seen.add(page)
        m.require(owners == 1, "Cannot verify a single private owner")

    def check_folder(self):
        meta = self.metadata(self.folder)
        m.require(meta.get("id") == self.folder and meta.get("mimeType") == "application/vnd.google-apps.folder"
                  and not meta.get("trashed") and not meta.get("driveId") and meta.get("ownedByMe") is True,
                  "Archive must be an owned, non-shared Drive folder")
        self.private(self.folder)

    def check_file(self, fid):
        self.check_folder()
        file = self.metadata(fid)
        m.require(file.get("id") == fid and file.get("parents") == [self.folder] and not file.get("trashed")
                  and not file.get("driveId") and file.get("ownedByMe") is True,
                  "File is not an owned child of the approved folder")
        self.private(fid)
        return file

    def allocate_id(self):
        self.check_folder()
        result = self.json("GET", API + "/files/generateIds?count=1&space=drive&type=files")
        fid = result["ids"][0]
        m.require(ID.fullmatch(fid), "Invalid generated ID")
        return fid

    def download(self, asset, destination):
        fid = asset["resource_id"]
        m.require(asset["provider"] == "google-drive", "Wrong archive provider")
        self.check_file(fid)
        dest = Path(destination)
        m.require(not dest.exists() and not dest.is_symlink() and dest.parent.is_dir()
                  and not any(x.is_symlink() for x in dest.parents), "Unsafe output or file already exists")
        sha = hashlib.sha256()
        size = 0
        with tempfile.TemporaryDirectory(prefix=".data-tree-download-", dir=dest.parent) as tmp:
            candidate = Path(tmp) / "asset"
            with self.request("GET", API + "/files/" + fid + "?alt=media") as response, candidate.open("xb") as f:
                for chunk in iter(lambda: response.read(CHUNK), b""):
                    size += len(chunk)
                    m.require(size <= asset["size_bytes"], "Archive size mismatch")
                    sha.update(chunk)
                    f.write(chunk)
            m.require(size == asset["size_bytes"] and sha.hexdigest() == asset["sha256"], "Archive checksum mismatch")
            self.check_file(fid)
            os.link(candidate, dest)  # Atomic, refuses an existing destination.
        return {"status": "bytes-verified", "resource_id": fid, "size_bytes": size}

    def upload(self, asset, path):
        """Use an allocated stable file ID. Replays verify existing bytes instead of duplicating."""
        m.require(asset["provider"] == "google-drive", "Wrong archive provider")
        fid = asset["resource_id"]
        m.require(ID.fullmatch(fid), "Invalid Drive file ID")
        verify_asset_bytes(asset, path)
        self.check_folder()
        try:
            self.check_file(fid)
        except DriveError as exc:
            if exc.status != 404:
                raise
            metadata = {"id": fid, "name": asset["name"], "parents": [self.folder]}
            size = asset["size_bytes"]
            m.require(size > 0, "Empty assets require a separate host upload")
            with self.request("POST", UPLOAD + "/files?uploadType=resumable&fields=id",
                              m.encode(metadata), {"Content-Type": "application/json",
                              "X-Upload-Content-Type": asset["mime_type"], "X-Upload-Content-Length": str(size)}) as response:
                location = response.headers.get("Location")
            parsed = urllib.parse.urlsplit(location or "")
            m.require(parsed.scheme == "https" and parsed.netloc == "www.googleapis.com"
                      and parsed.path.startswith("/upload/drive/"), "Unexpected upload session")
            sent = 0
            with Path(path).open("rb") as f:
                while sent < size:
                    chunk = f.read(min(CHUNK, size - sent))
                    m.require(bool(chunk), "Source file changed during upload")
                    end = sent + len(chunk) - 1
                    with self.request("PUT", location, chunk, {"Content-Type": asset["mime_type"],
                            "Content-Length": str(len(chunk)), "Content-Range": f"bytes {sent}-{end}/{size}"}) as response:
                        if end + 1 < size:
                            m.require(response.status == 308 and response.headers.get("Range") == f"bytes=0-{end}",
                                      "Upload interrupted; do not mark as verified")
                        else:
                            m.require(response.status in {200, 201} and json.loads(response.read())["id"] == fid,
                                      "Upload completion unverified")
                    sent = end + 1
        # Always download and hash original bytes; metadata alone is not evidence.
        with tempfile.TemporaryDirectory(prefix="data-tree-drive-readback-") as tmp:
            self.download(asset, Path(tmp) / "verified")
        return {**asset, "verification": "verified-bytes"}


def cli(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--folder", required=True)
    p.add_argument("--allow-permission", action="append", default=[])
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("allocate-id")
    for cmd in ("upload", "download"):
        c = sub.add_parser(cmd)
        c.add_argument("metadata")
        c.add_argument("file")
        if cmd == "upload":
            c.add_argument("--confirm-private-upload", action="store_true")
    args = p.parse_args(argv)
    try:
        adapter = DriveArchive.from_env(args.folder, args.allow_permission)
        if args.cmd == "allocate-id":
            result = {"resource_id": adapter.allocate_id(), "status": "allocated-not-uploaded"}
        elif args.cmd == "download":
            result = adapter.download(m.read(Path(args.metadata)), args.file)
        else:
            m.require(args.confirm_private_upload, "Explicit private upload confirmation required")
            result = adapter.upload(m.read(Path(args.metadata)), args.file)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (ValueError, KeyError, TypeError, OSError) as exc:
        print("FAILED: " + str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(cli())
