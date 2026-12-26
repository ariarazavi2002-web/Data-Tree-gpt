import copy
import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from scripts import memory as m
from scripts import continuity as c
from scripts.github_sync import GitHubSync, git_blob_sha
from scripts.drive_archive import DriveArchive

class ContinuityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.root = self.base / "memory"
        m.init(self.root, "synthetic")
        for kind, id_, parent in [("agent","agent-one",None), ("project","project-one",None),
                                   ("chat","chat-a","project-one"), ("chat","chat-b","project-one")]:
            entity = {"kind":kind,"id":id_,"name":"Synthetic " + id_,"links":[]}
            if parent:
                entity["project_id"] = parent
            m.add_entity(self.root, entity)
        self.allowed = ["chat:chat-a","project:project-one","agent:agent-one"]
        self.rev = "a"*40

    def event(self, **kw):
        e = {"message_id":"synthetic-message","version":"1","role":"user","created_at":"2026-01-01T00:00:00Z",
             "text":"Synthetic instruction, reference is absent","asset_ids":["fixture-pdf"]}
        e.update(kw)
        return e

    def record(self, e, **kw):
        r = {"id":"button-one","scope":"project:project-one","type":"decision","content":"Amber button",
             "created_at":"2026-01-01T00:00:00Z","verification":"source_verified","status":"active",
             "sources":["event:"+c.event_id("stream-a",e)],"supersedes":[]}
        r.update(kw)
        return r

    def batch(self, event=None, **kw):
        event = event or self.event()
        b = {"stream_id":"stream-a","activity_scope":"chat:chat-a","mode":"manual","base_revision":self.rev,
             "previous_cursor":None,"next_cursor":"one","coverage":"partial","omissions":["missing fixture PDF"],
             "events":[event],"records":[self.record(event)],"assets":[]}
        b.update(kw)
        return b

    def plan(self, b, root=None, allowed=None, approvals=()):
        return c.plan_sync(root or self.root,b,allowed or self.allowed,approvals,self.rev,True)

    def commit(self, b, dest="new", root=None, allowed=None, approvals=()):
        plan = self.plan(b, root, allowed, approvals)
        target = self.base / dest
        c.apply_to_fresh_copy(root or self.root, plan, target)
        return target

    def asset(self, event, **kw):
        raw = b"fictional binary"
        a = {"id":"fixture-pdf","provider":"google-drive","resource_id":"synthetic-file-id","name":"fixture.pdf",
             "mime_type":"application/pdf","size_bytes":len(raw),"sha256":hashlib.sha256(raw).hexdigest(),
             "scopes":["chat:chat-a","project:project-one"],"event_refs":[c.event_id("stream-a",event)],"verification":"pending"}
        a.update(kw)
        return a

    def test_roundtrip_scope_and_correction(self):
        a = self.event()
        r = self.record(a)
        label = self.record(a,id="label-one",scope="chat:chat-a",type="knowledge",content="نشان انار")
        task = self.record(a,id="task-one",type="task",content="Check narrow layout")
        identity = self.record(a,id="identity-one",scope="agent:agent-one",type="instruction",
                               content="Flag missing evidence",verification="user_confirmed")
        first = self.commit(self.batch(a,records=[r,label,task,identity]),approvals=["identity-one"])
        b = self.event(message_id="synthetic-message-two",text="Correction: blue",created_at="2026-01-02T00:00:00Z",asset_ids=[])
        correction = self.record(b,id="button-two",content="Blue button",supersedes=["button-one"],created_at="2026-01-02T00:00:00Z")
        final = self.commit(self.batch(b,previous_cursor="one",next_cursor="two",mode="live",records=[correction]),"final",first)
        archive = self.base/"backup.zip"
        m.backup(final,archive)
        restored = self.base/"restored"
        m.restore_snapshot(archive,restored)
        ap,bp = self.base/"a.md",self.base/"b.md"
        c.restore_context(restored,self.allowed,ap)
        c.restore_context(restored,["chat:chat-b","project:project-one","agent:agent-one"],bp)
        for out in (ap,bp):
            self.assertIn("Blue button",out.read_text())
            self.assertNotIn("Amber button",out.read_text())
            self.assertIn("Check narrow layout",out.read_text())
            self.assertIn("Flag missing evidence",out.read_text())
        self.assertIn("نشان انار",ap.read_text())
        self.assertNotIn("نشان انار",bp.read_text())
        self.assertIn("fixture-pdf",ap.read_text())
        history = self.base/"history.jsonl"
        c.export_history(restored,["chat:chat-b"],history)
        self.assertEqual(history.read_bytes(),b"")

    def test_modes_replay_exactly_once(self):
        b = self.batch()
        first = self.commit(b)
        for mode in c.MODES:
            p = self.plan({**b,"mode":mode},first)
            self.assertEqual(p["status"],"already-synced")
            self.assertEqual(p["files"],{})

    def test_stale_cursor_rejected(self):
        first = self.commit(self.batch())
        b = self.batch(self.event(message_id="different"),next_cursor="new")
        with self.assertRaisesRegex(ValueError,"Stale cursor"): self.plan(b,first)

    def test_no_write_to_peer_activity(self):
        e = self.event()
        b = self.batch(e,records=[self.record(e,scope="chat:chat-b")])
        with self.assertRaisesRegex(ValueError,"another activity"):
            self.plan(b,allowed=self.allowed+["chat:chat-b"])
        with self.assertRaisesRegex(ValueError,"not authorized"):
            self.plan(b)

    def test_protected_requires_record_approval(self):
        e = self.event()
        r = self.record(e,type="identity",scope="agent:agent-one",verification="user_confirmed")
        with self.assertRaisesRegex(ValueError,"explicit approval"):
            self.plan(self.batch(e,records=[r]))
        self.plan(self.batch(e,records=[r]),approvals=[r["id"]])

    def test_raw_history_requires_approval(self):
        with self.assertRaisesRegex(ValueError,"raw-history"):
            c.plan_sync(self.root,self.batch(),self.allowed,[],self.rev)

    def test_event_edit_and_immutable_version(self):
        first = self.commit(self.batch())
        bad = self.batch(self.event(text="changed"),previous_cursor="one",next_cursor="two",records=[])
        with self.assertRaisesRegex(ValueError,"version changed"):
            self.plan(bad,first)
        good = self.batch(self.event(version="2",text="changed"),previous_cursor="one",next_cursor="two",records=[])
        final = self.commit(good,"edited",first)
        e,_,_,_ = c.load_index(final,m.inspect(final)[1])
        self.assertEqual(len(e),2)

    def test_unrelated_source_rejected(self):
        e=self.event()
        with self.assertRaisesRegex(ValueError,"observed events"):
            self.plan(self.batch(e,records=[self.record(e,sources=["event:fake"])]))

    def test_asset_link_and_scoped_restore(self):
        e=self.event()
        a=self.asset(e)
        final=self.commit(self.batch(e,assets=[a]))
        result=c.restore_context(final,["project:project-one"],self.base/"project.md")
        self.assertEqual(result["assets"],1)
        self.assertNotIn("chat:chat-a",(self.base/"project.md").read_text())
        self.assertEqual(c.restore_context(final,["chat:chat-b"],self.base/"peer.md")["assets"],0)
        f=self.base/"actual.pdf"
        f.write_bytes(b"fictional binary")
        self.assertTrue(c.verify_asset_bytes(a,f)["verified"])
        f.write_bytes(b"altered")
        with self.assertRaisesRegex(ValueError,"do not match"): c.verify_asset_bytes(a,f)

    def test_asset_wrong_event_not_persisted(self):
        e=self.event(asset_ids=[])
        with self.assertRaisesRegex(ValueError,"associated"):
            self.plan(self.batch(e,assets=[self.asset(e)]))

    def test_tampered_plan_rejected(self):
        p=self.plan(self.batch())
        p["files"][next(iter(p["files"]))]+="!"
        with self.assertRaisesRegex(ValueError,"Corrupt plan"): c.apply_to_fresh_copy(self.root,p,self.base/"result")
        self.assertFalse((self.base/"result").exists())

    def test_local_copy_cannot_replace(self):
        p=self.plan(self.batch())
        with self.assertRaises(ValueError): c.apply_to_fresh_copy(self.root,p,self.root)
        self.assertFalse(m.inspect(self.root)[2])

    def test_corrupt_archive_index_fails_audit(self):
        final=self.commit(self.batch())
        cp=final/"archive-index"/"sync"/"stream-a.json"
        cp.write_text("{}")
        with self.assertRaises(ValueError): m.inspect(final)

    def test_public_and_stale_remote_blocked(self):
        p=self.plan(self.batch())
        calls=[]
        def remote(method,path,body=None):
            calls.append(method)
            return {"private":False,"full_name":"fictional/memory"}
        with self.assertRaisesRegex(ValueError,"private"):
            GitHubSync("fictional/memory","main",remote).publish(self.root,p)
        self.assertEqual(calls,["GET"])
        def stale(method,path,body=None):
            self.assertEqual(method,"GET")
            if path=="/repos/fictional/memory": return {"private":True,"full_name":"fictional/memory"}
            return {"object":{"sha":"b"*40}}
        with self.assertRaisesRegex(ValueError,"HEAD changed"):
            GitHubSync("fictional/memory","main",stale).publish(self.root,p)

    def test_atomic_remote_readback_mock(self):
        p=self.plan(self.batch())
        old={rel:git_blob_sha(x.read_bytes()) for rel,x in m.safe_tree(self.root).items()}
        current=self.rev
        fresh="b"*40
        changed=dict(old)
        patch_count=0
        def remote(method,path,body=None):
            nonlocal current,patch_count
            if path=="/repos/fictional/memory":
                return {"private":True,"full_name":"fictional/memory"}
            if method=="GET" and "/git/ref/" in path: return {"object":{"sha":current}}
            if method=="GET" and "/git/commits/" in path:
                return {"tree":{"sha":"old-tree" if path.endswith(self.rev) else "new-tree"}}
            if method=="GET" and "/git/trees/" in path:
                data=old if "old-tree" in path else changed
                return {"tree":[{"path":k,"sha":v,"type":"blob","mode":"100644"} for k,v in data.items()],"truncated":False}
            if path.endswith("/git/blobs"):
                import base64
                return {"sha":git_blob_sha(base64.b64decode(body["content"]))}
            if path.endswith("/git/trees"):
                changed.update({x["path"]:x["sha"] for x in body["tree"]})
                return {"sha":"new-tree"}
            if path.endswith("/git/commits"): return {"sha":fresh}
            if method=="PATCH":
                self.assertFalse(body["force"])
                current=fresh
                patch_count+=1
                return {}
            raise AssertionError(path)
        result=GitHubSync("fictional/memory","main",remote).publish(self.root,p)
        self.assertEqual(result["status"],"remote-verified")
        self.assertEqual(patch_count,1)

    def test_private_pull_pinned_and_hash_verified(self):
        import base64
        items = {rel: (git_blob_sha(x.read_bytes()), x.read_bytes()) for rel,x in m.safe_tree(self.root).items()}
        def remote(method,path,body=None):
            self.assertEqual(method,"GET")
            if path=="/repos/fictional/memory": return {"private":True,"full_name":"fictional/memory"}
            if "/git/ref/" in path: return {"object":{"sha":self.rev}}
            if "/git/commits/" in path: return {"tree":{"sha":"tree"}}
            if "/git/trees/" in path: return {"tree":[{"path":k,"sha":v[0],"type":"blob","mode":"100644"} for k,v in items.items()],"truncated":False}
            if "/git/blobs/" in path:
                match=next(v[1] for v in items.values() if path.endswith(v[0]))
                return {"encoding":"base64","content":base64.b64encode(match).decode()}
            raise AssertionError(path)
        target=self.base/"remote-snapshot"
        result=GitHubSync("fictional/memory","main",remote).pull(target,"synthetic")
        self.assertEqual(result,self.rev)
        self.assertEqual(m.inspect(target)[0],m.inspect(self.root)[0])

    def test_duplicate_archive_id_rejected(self):
        e=self.event(asset_ids=["fixture-pdf","fixture-copy"])
        a=self.asset(e)
        b={**a,"id":"fixture-copy"}
        with self.assertRaisesRegex(ValueError,"Reuse existing"):
            self.plan(self.batch(e,assets=[a,b]))

    def test_cli_local_proof(self):
        import subprocess
        batch_file=self.base/"batch.json"
        batch_file.write_bytes(m.encode(self.batch()))
        dest=self.base/"cli-copy"
        command=[__import__("sys").executable,"scripts/continuity.py","sync-copy",str(self.root),str(batch_file),
                 "--scope","chat:chat-a","--scope","project:project-one","--revision",self.rev,
                 "--allow-raw","--out",str(dest)]
        result=subprocess.run(command,capture_output=True,text=True,check=True)
        self.assertEqual(json.loads(result.stdout)["status"],"local-copy-verified")
        bootstrap=self.base/"cli-bootstrap.md"
        subprocess.run([__import__("sys").executable,"scripts/continuity.py","restore-context",str(dest),
                        "--scope","project:project-one","--out",str(bootstrap)],capture_output=True,check=True)
        self.assertIn("Amber button",bootstrap.read_text())

    def test_drive_upload_and_idempotent_readback(self):
        from scripts.drive_archive import DriveError
        asset=self.asset(self.event())
        payload=b"fictional binary"
        path=self.base/"input.pdf"
        path.write_bytes(payload)
        uploaded=False
        post_count=0
        class Response(io.BytesIO):
            def __init__(self,data=b"",status=200,headers=None):
                super().__init__(data)
                self.status=status
                self.headers=headers or {}
        def request(method,url,data=None,headers=None):
            nonlocal uploaded,post_count
            if "permissions?" in url:
                return Response(json.dumps({"permissions":[{"type":"user","role":"owner","id":"owner"}]}).encode())
            if method=="POST":
                post_count+=1
                return Response(headers={"Location":"https://www.googleapis.com/upload/drive/v3/files?upload_id=synthetic"})
            if method=="PUT":
                self.assertEqual(data,payload)
                uploaded=True
                return Response(json.dumps({"id":"synthetic-file-id"}).encode(),201)
            if "/files/folder?" in url:
                return Response(json.dumps({"id":"folder","mimeType":"application/vnd.google-apps.folder","ownedByMe":True}).encode())
            if not uploaded: raise DriveError(404)
            if "alt=media" in url: return Response(payload)
            return Response(json.dumps({"id":"synthetic-file-id","parents":["folder"],"ownedByMe":True}).encode())
        adapter=DriveArchive("folder",request)
        self.assertEqual(adapter.upload(asset,path)["verification"],"verified-bytes")
        self.assertEqual(adapter.upload(asset,path)["verification"],"verified-bytes")
        self.assertEqual(post_count,1)

    def test_drive_permissions_fail_closed(self):
        def request(method,url,data=None,headers=None):
            return io.BytesIO(json.dumps({"permissions":[{"type":"anyone","role":"reader","id":"public"}]}).encode())
        adapter=DriveArchive("folder",request)
        with self.assertRaisesRegex(ValueError,"public"):
            adapter.private("folder")

    def test_drive_download_verifies_bytes(self):
        asset=self.asset(self.event())
        payload=b"fictional binary"
        def request(method,url,data=None,headers=None):
            if "permissions?" in url:
                return io.BytesIO(json.dumps({"permissions":[{"type":"user","role":"owner","id":"owner"}]}).encode())
            if "alt=media" in url:
                return io.BytesIO(payload)
            if "/files/folder?" in url:
                return io.BytesIO(json.dumps({"id":"folder","mimeType":"application/vnd.google-apps.folder","ownedByMe":True}).encode())
            return io.BytesIO(json.dumps({"id":"synthetic-file-id","parents":["folder"],"ownedByMe":True}).encode())
        adapter=DriveArchive("folder",request)
        out=self.base/"downloaded.pdf"
        result=adapter.download(asset,out)
        self.assertEqual(result["status"],"bytes-verified")
        self.assertEqual(out.read_bytes(),payload)
        asset["sha256"]="0"*64
        with self.assertRaisesRegex(ValueError,"checksum"):
            adapter.download(asset,self.base/"bad.pdf")
        self.assertFalse((self.base/"bad.pdf").exists())

if __name__=="__main__":
    unittest.main()
