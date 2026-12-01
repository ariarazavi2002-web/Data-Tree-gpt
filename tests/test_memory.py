import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from scripts import memory as m

class MemoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.root = self.base / "workspace"
        m.init(self.root, "demo")
        m.add_entity(self.root, {"id":"chat-a","kind":"chat","name":"Synthetic","links":[]})
        m.add_entity(self.root, {"id":"chat-b","kind":"chat","name":"Other","links":[]})

    def record(self, **kw):
        r = {"id":"record-a","scope":"chat:chat-a","type":"state","content":"Synthetic task",
             "created_at":"2026-01-01T00:00:00Z","verification":"user_confirmed",
             "status":"active","sources":["synthetic"],"supersedes":[]}
        r.update(kw)
        return r

    def test_roundtrip(self):
        m.save(self.root, self.record())
        self.assertEqual(m.load(self.root, ["chat:chat-a"])["records"], [self.record()])
        out = self.base / "recover.md"
        m.recover(self.root, ["chat:chat-a"], out)
        self.assertIn("Synthetic task", out.read_text())
        z = self.base / "backup.zip"
        self.assertTrue(m.backup(self.root, z)["verified"])
        self.assertTrue(m.verify(z)["verified"])

    def test_isolation(self):
        m.save(self.root, self.record())
        self.assertEqual(m.load(self.root, ["chat:chat-b"])["records"], [])

    def test_no_overwrite(self):
        m.save(self.root, self.record())
        with self.assertRaises(ValueError):
            m.save(self.root, self.record(content="Different"))
        with self.assertRaises(ValueError):
            m.init(self.root, "other")

    def test_unverified(self):
        with self.assertRaises(ValueError):
            m.save(self.root, self.record(verification="unverified"))
        m.save(self.root, self.record(verification="unverified", status="proposed"))
        self.assertEqual(m.load(self.root, ["chat:chat-a"])["records"], [])

    def test_protected(self):
        with self.assertRaises(ValueError):
            m.save(self.root, self.record(type="instruction", verification="source_verified"))

    def test_supersession(self):
        m.save(self.root, self.record())
        newer = self.record(id="record-b",content="Changed",supersedes=["record-a"])
        m.save(self.root, newer)
        self.assertEqual(m.load(self.root, ["chat:chat-a"])["records"], [newer])

    def test_conflict(self):
        m.save(self.root, self.record())
        m.save(self.root, self.record(id="record-b",content="Changed",supersedes=["record-a"]))
        with self.assertRaises(ValueError):
            m.save(self.root, self.record(id="record-c",content="Alternative",supersedes=["record-a"]))

    def test_cross_scope(self):
        m.save(self.root, self.record())
        with self.assertRaises(ValueError):
            m.save(self.root, self.record(id="record-b",scope="chat:chat-b",supersedes=["record-a"]))

    def test_deletion(self):
        m.save(self.root, self.record())
        m.save(self.root, self.record(id="record-b",content="Correction",supersedes=["record-a"]))
        m.save(self.root, self.record(id="record-c",content="Deletion marker",status="deleted",supersedes=["record-a"]))
        self.assertEqual(m.load(self.root, ["chat:chat-a"])["records"], [])

    def test_invalid_path(self):
        with self.assertRaises(ValueError):
            m.save(self.root, self.record(id="../bad"))
        with self.assertRaises(ValueError):
            m.recover(self.root, ["chat:chat-a"], self.root / "output.md")

    def test_zip_traversal(self):
        z = self.base / "unsafe.zip"
        with zipfile.ZipFile(z, "w") as f:
            f.writestr("../outside", "bad")
        with self.assertRaises(ValueError):
            m.verify(z)

    def test_tampered_zip(self):
        z = self.base / "tampered.zip"
        with zipfile.ZipFile(z, "w") as f:
            f.writestr("workspace.json", "{}")
            f.writestr("manifest.json", json.dumps({"schema_version":"2.0","files":{"workspace.json":"wrong"}}))
        with self.assertRaises(ValueError):
            m.verify(z)

    def test_markdown_tree(self):
        record = self.record(content="Line one\n\n# Markdown\nPersian: آزمون")
        m.save(self.root, record)
        path = self.root / "memory/chat/chat-a/record-a.md"
        self.assertEqual(m.read_record(path), record)
        self.assertIn("# Markdown", path.read_text())

    def test_protected_supersession(self):
        m.save(self.root, self.record(type="identity"))
        with self.assertRaises(ValueError):
            m.save(self.root, self.record(id="record-b",content="Change",supersedes=["record-a"],
                                          verification="source_verified"))

    def test_session_plan(self):
        record = self.record()
        session = {"id":"session-a","chat_id":"chat-a","platform":"synthetic","model":"unknown",
                   "coverage":"partial","source_refs":["fixture"],"record_ids":["record-a"],
                   "omissions":["unavailable history"],"created_at":"2026-01-01T00:00:00Z",
                   "base_revision":"abc","conversation_id":None}
        package = {"session":session,"records":[record]}
        out = self.base / "plan.json"
        with self.assertRaises(ValueError):
            m.plan_session(self.root,package,["chat:chat-b"],"abc",out)
        with self.assertRaises(ValueError):
            m.plan_session(self.root,package,["chat:chat-a"],"stale",out)
        result = m.plan_session(self.root,package,["chat:chat-a"],"abc",out)
        self.assertEqual(result["planned"],2)
        self.assertEqual(m.inspect(self.root)[2],{})
        plan = json.loads(out.read_text())
        for rel, body in plan["files"].items():
            self.assertEqual(m.digest(body.encode()),plan["sha256"][rel])
            m.new_file(self.root / rel,body.encode())
        self.assertEqual(m.load(self.root,["chat:chat-a"])["records"],[record])

    def test_snapshot_restore(self):
        m.save(self.root,self.record())
        z = self.base / "backup.zip"
        m.backup(self.root,z)
        dest = self.base / "restored"
        m.restore_snapshot(z,dest)
        self.assertEqual(m.load(dest,["chat:chat-a"])["records"],[self.record()])
        with self.assertRaises(ValueError):
            m.restore_snapshot(z,dest)

    def test_progressive_recall(self):
        self.save_fixture_for_recall()
        result = m.recall(self.root,["chat:chat-a"],"design",10000)
        self.assertEqual({r["id"] for r in result["records"]},{"record-a","record-b"})
        self.assertIn("record-c",result["retrieval"]["omitted_ids"])
        tiny = m.recall(self.root,["chat:chat-a"],"design",1)
        self.assertTrue(tiny["retrieval"]["core_over_budget"])
        self.assertEqual([r["id"] for r in tiny["records"]],["record-a"])

    def save_fixture_for_recall(self):
        m.save(self.root,self.record())
        m.save(self.root,self.record(id="record-b",type="knowledge",content="Design reference"))
        m.save(self.root,self.record(id="record-c",type="knowledge",content="Unrelated recipe"))

    def test_unexpected_file_rejected(self):
        (self.root / ".env").write_text("synthetic-not-a-secret")
        with self.assertRaises(ValueError):
            m.backup(self.root,self.base / "unsafe-backup.zip")

if __name__ == "__main__":
    unittest.main()
