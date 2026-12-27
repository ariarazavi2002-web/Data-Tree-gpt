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

    def test_skill_tree_roundtrip(self):
        m.add_entity(self.root, {"id":"agent-a","kind":"agent","name":"Synthetic agent","links":[]})
        r = self.record(id="skill--design--ui--typography", scope="agent:agent-a",
                        type="knowledge", content="Typography practice", verification="source_verified")
        m.save(self.root, r)
        path = self.root / "entities/agent/agent-a/skills/design/ui/typography.md"
        self.assertEqual(m.read_record(path), r)
        self.assertEqual(m.load(self.root, ["agent:agent-a"])["records"], [r])
        self.assertEqual(m.load(self.root, ["chat:chat-b"])["records"], [])
        out = self.base / "skill-recover.md"
        m.recover(self.root, ["agent:agent-a"], out)
        self.assertIn("Typography practice", out.read_text())
        z = self.base / "skill.zip"
        m.backup(self.root, z)
        restored = self.base / "restored-skill"
        m.restore_snapshot(z, restored)
        self.assertEqual(m.load(restored, ["agent:agent-a"])["records"], [r])

    def test_skill_path_rejected_for_wrong_owner_or_type(self):
        m.add_entity(self.root, {"id":"agent-a","kind":"agent","name":"Synthetic agent","links":[]})
        for args in [
            {"scope":"chat:chat-a","type":"knowledge","id":"skill--design--rules"},
            {"scope":"agent:agent-a","type":"instruction","id":"skill--design--rules"},
            {"scope":"agent:agent-a","type":"knowledge","id":"skill--design"},
            {"scope":"agent:agent-a","type":"knowledge","id":"skill--design----rules"},
        ]:
            with self.assertRaises(ValueError):
                m.save(self.root, self.record(**args))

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
            f.writestr("manifest.json", json.dumps({"schema_version":"3.0","files":{"workspace.json":"wrong"}}))
        with self.assertRaises(ValueError):
            m.verify(z)

    def test_markdown_tree(self):
        record = self.record(content="Line one\n\n# Markdown\nPersian: آزمون")
        m.save(self.root, record)
        path = self.root / "standalone/chats/chat-a/memory/state/record-a.md"
        self.assertEqual(m.read_record(path), record)
        self.assertIn("# Markdown", path.read_text())

    def test_protected_supersession(self):
        m.save(self.root, self.record(type="identity"))
        with self.assertRaises(ValueError):
            m.save(self.root, self.record(id="record-b",content="Change",supersedes=["record-a"],
                                          verification="source_verified"))

    def test_session_plan(self):
        record = self.record()
        session = {"id":"session-a","activity_scope":"chat:chat-a","platform":"synthetic","model":"unknown",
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

    def setup_projects(self):
        for pid in ("p-one","p-two"):
            m.add_entity(self.root,{"id":pid,"kind":"project","name":pid,"links":[]})
        for kind, name, pid in (("chat","design","p-one"),("work","research","p-one"),
                                 ("codex","build","p-one"),("chat","other","p-two")):
            m.add_entity(self.root,{"id":name,"kind":kind,"name":name,"links":[],"project_id":pid})

    def test_project_tree(self):
        self.setup_projects()
        tree=m.hierarchy(self.root)
        self.assertEqual(len(tree["projects"]["p-one"]["members"]),3)
        self.assertEqual(len(tree["standalone"]),2)
        self.assertTrue((self.root/"projects/p-one/work/research/entity.json").exists())
        self.assertTrue((self.root/"projects/p-one/codex/build/entity.json").exists())
        m.save(self.root,self.record(scope="project:p-one"))
        self.assertTrue((self.root/"projects/p-one/memory/state/record-a.md").exists())

    def test_profiles(self):
        self.setup_projects()
        _,entities,_=m.inspect(self.root)
        self.assertEqual(m.profile(entities["chat:design"]),"full")
        self.assertEqual(m.profile(entities["work:research"]),"outcome")
        self.assertEqual(m.profile(entities["codex:build"]),"technical")
        m.add_entity(self.root,{"id":"full-work","kind":"work","name":"Synthetic","links":[],
                               "project_id":"p-one","memory_profile":"full"})
        self.assertEqual(m.profile(m.inspect(self.root)[1]["work:full-work"]),"full")

    def test_missing_parent(self):
        with self.assertRaises(ValueError):
            m.add_entity(self.root,{"id":"orphan","kind":"work","name":"Orphan","links":[],"project_id":"absent"})

    def test_project_isolation(self):
        self.setup_projects()
        _,e,_=m.inspect(self.root)
        permitted=m.activity_scopes("chat:design",e,list(e))
        self.assertEqual(set(permitted),{"chat:design","project:p-one"})
        with self.assertRaises(ValueError):
            m.add_entity(self.root,{"id":"bad","kind":"chat","name":"Bad","links":["project:p-two"],"project_id":"p-one"})

    def test_recovery_scope(self):
        self.setup_projects()
        _,e,_=m.inspect(self.root)
        with self.assertRaises(ValueError):
            m.project_scopes("p-one",e,["project:p-one","chat:design"])
        scopes=m.project_scopes("p-one",e,list(e))
        self.assertEqual(set(scopes),{"project:p-one","chat:design","work:research","codex:build"})
        m.save(self.root,self.record(scope="chat:other",content="Other project secret"))
        m.save(self.root,self.record(id="project-fact",scope="project:p-one",content="Shared constraint"))
        out=self.base/"one-project.md"
        m.recover(self.root,scopes,out)
        self.assertIn("Shared constraint",out.read_text())
        self.assertNotIn("Other project secret",out.read_text())

    def test_activity_session_routing(self):
        self.setup_projects()
        r=self.record(scope="work:research")
        s={"id":"work-session","activity_scope":"work:research","platform":"synthetic","model":"unknown",
           "coverage":"partial","source_refs":["fixture"],"record_ids":["record-a"],"omissions":[],
           "created_at":"2026-01-01T00:00:00Z","base_revision":"abc","conversation_id":None}
        p={"session":s,"records":[r]}
        out=self.base/"plan.json"
        with self.assertRaises(ValueError):
            m.plan_session(self.root,p,["work:research","chat:other"],"abc",out)
        m.plan_session(self.root,p,["work:research","project:p-one"],"abc",out)
        plan=json.loads(out.read_text())
        self.assertIn("projects/p-one/work/research/sessions/work-session.json",plan["files"])
        for rel, body in plan["files"].items():
            m.new_file(self.root/rel,body.encode())
        m.inspect(self.root)

    def test_handoff(self):
        self.setup_projects()
        m.save(self.root,self.record(scope="chat:design"))
        h={"id":"handoff-one","project_id":"p-one","from_scope":"chat:design","to_scope":"codex:build",
           "task":"Implement synthetic requirement","record_ids":["record-a"],"source_refs":["fixture"],
           "created_at":"2026-01-01T00:00:00Z"}
        out=self.base/"handoff.json"
        with self.assertRaises(ValueError):
            m.plan_handoff(self.root,{**h,"to_scope":"chat:other"},["chat:design","chat:other","project:p-one"],out)
        m.plan_handoff(self.root,h,["chat:design","codex:build","project:p-one"],out)
        plan=json.loads(out.read_text())
        for rel, body in plan["files"].items():
            m.new_file(self.root/rel,body.encode())
        m.inspect(self.root)
        self.assertEqual(m.load(self.root,["codex:build"])["records"],[])

    def test_wrong_hierarchy_path(self):
        self.setup_projects()
        source=self.root/"projects/p-one/work/research/entity.json"
        target=self.root/"projects/p-two/work/research/entity.json"
        target.parent.mkdir(parents=True)
        source.rename(target)
        with self.assertRaises(ValueError):
            m.inspect(self.root)

if __name__ == "__main__":
    unittest.main()
