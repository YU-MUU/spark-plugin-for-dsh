# Copyright (C) 2026 YU-MUU
# SPDX-License-Identifier: AGPL-3.0-or-later
import json, subprocess, sys, tempfile, unittest, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import sparkmemory as sm


class StorageTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.m = sm.Memory(pathlib.Path(self.tmp.name) / "m.sqlite3")

    def tearDown(self):
        self.m.close(); self.tmp.cleanup()

    def test_remember_is_exact(self):
        a = self.m.remember("天空是蓝的")
        b = self.m.remember("天空是蓝的")
        self.assertEqual(a["id"], b["id"])
        self.assertTrue(b["exact"])

    def test_recall_miss_is_gap(self):
        r = self.m.recall("没有这条")
        self.assertEqual(r["status"], "gap")
        self.assertEqual(len(self.m.gaps()), 1)

    def test_contradiction_needs_reason_record(self):
        a = self.m.remember("A 是真的")
        out = self.m.contradict(a["id"], "no-such-id")
        self.assertEqual(out["status"], "error")

    def test_gap_cannot_be_reason(self):
        self.m.recall("missing thing")
        gap = self.m.gaps()[0]["id"]
        a = self.m.remember("A 是真的")
        out = self.m.contradict(a["id"], gap)
        self.assertEqual(out["status"], "refused")

    def test_contradict_and_reaffirm(self):
        a = self.m.remember("A 是真的")
        b = self.m.remember("A 是假的")
        out = self.m.contradict(a["id"], b["id"])
        self.assertEqual(out["status"], "N")
        self.assertEqual(self.m.recall("A 是真的")["status"], "N")
        self.m.reaffirm(a["id"])
        self.assertEqual(self.m.recall("A 是真的")["status"], "A")

    def test_relations(self):
        a = self.m.remember("红球 1")
        b = self.m.remember("红球 2")
        ok = self.m.declare("same_kind", a["id"], b["id"])
        self.assertEqual(ok["status"], "A")
        bad = self.m.declare("same_individual", a["id"], "nope")
        self.assertEqual(bad["status"], "error")

    def test_mcp_handshake(self):
        script = pathlib.Path(sm.__file__)
        p = subprocess.Popen([sys.executable, str(script), "--db", str(pathlib.Path(self.tmp.name) / "mc.sqlite3")],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        reqs = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
             "params": {"name": "remember", "arguments": {"content": "mcp record"}}},
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
             "params": {"name": "recall", "arguments": {"query": "mcp record"}}},
        ]
        out, _ = p.communicate("\n".join(json.dumps(r) for r in reqs) + "\n", timeout=20)
        lines = [json.loads(l) for l in out.splitlines() if l.strip()]
        self.assertEqual(lines[0]["result"]["serverInfo"]["name"], "sparkmemory")
        self.assertTrue(any(t["name"] == "remember" for t in lines[1]["result"]["tools"]))
        self.assertEqual(json.loads(lines[3]["result"]["content"][0]["text"])["status"], "A")


if __name__ == "__main__":
    unittest.main()


class TopicConflictTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.m = sm.Memory(pathlib.Path(self.tmp.name) / "c.sqlite3")

    def tearDown(self):
        self.m.close(); self.tmp.cleanup()

    def test_same_topic_different_content_is_conflict(self):
        a = self.m.remember("天空是蓝的", topic="sky")
        b = self.m.remember("天空是绿的", topic="sky")
        self.assertIn("conflicts", b)
        cs = self.m.conflicts()
        self.assertEqual(len(cs), 1)
        self.assertEqual(self.m.recall_topic("sky")["records"][0]["status"], "A")

    def test_conflict_is_not_auto_negated(self):
        self.m.remember("天空是蓝的", topic="sky")
        self.m.remember("天空是绿的", topic="sky")
        self.assertEqual(self.m.recall("天空是蓝的")["status"], "A")
        self.assertEqual(self.m.recall("天空是绿的")["status"], "A")

    def test_resolve_conflict_needs_reason_record(self):
        a = self.m.remember("天空是蓝的", topic="sky")
        b = self.m.remember("天空是绿的", topic="sky")
        cid = b["conflicts"][0]
        bad = self.m.resolve_conflict(cid, a["id"], "nope")
        self.assertEqual(bad["status"], "error")
        why = self.m.remember("观测记录：晴天正午")
        out = self.m.resolve_conflict(cid, a["id"], why["id"])
        self.assertEqual(out["status"], "N")
        self.assertEqual(self.m.conflicts(), [])

    def test_same_topic_same_content_no_conflict(self):
        self.m.remember("天空是蓝的", topic="sky")
        self.m.remember("天空是蓝的", topic="sky")
        self.assertEqual(self.m.conflicts(), [])


class TopicSchemaTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.m = sm.Memory(pathlib.Path(self.tmp.name) / "t.sqlite3")

    def tearDown(self):
        self.m.close(); self.tmp.cleanup()

    def test_topic_attached_when_missing(self):
        a = self.m.remember("same bytes")
        b = self.m.remember("same bytes", topic="sky")
        self.assertEqual(b.get("topic_attached"), "sky")

    def test_topic_ignored_when_different(self):
        self.m.remember("same bytes", topic="sky")
        out = self.m.remember("same bytes", topic="sea")
        self.assertEqual(out.get("topic_ignored"), "sea")
        self.assertEqual(out.get("existing_topic"), "sky")

    def test_mcp_remember_schema_has_topic(self):
        tools = {t["name"]: t for t in sm.TOOLS}
        self.assertIn("topic", tools["remember"]["inputSchema"]["properties"])

    def test_mcp_refused_is_error(self):
        script = pathlib.Path(sm.__file__)
        db = str(pathlib.Path(self.tmp.name) / "r.sqlite3")
        p = subprocess.Popen([sys.executable, str(script), "--db", db],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        rec = sm.h("A", "a record")
        gap = sm.h("GAP", "missing")
        reqs = [
            {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
             "params": {"name": "remember", "arguments": {"content": "a record"}}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
             "params": {"name": "recall", "arguments": {"query": "missing"}}},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
             "params": {"name": "contradict",
                        "arguments": {"target_id": rec, "reason_id": gap}}},
        ]
        out, _ = p.communicate("\n".join(json.dumps(r) for r in reqs) + "\n", timeout=20)
        lines = [json.loads(l) for l in out.splitlines() if l.strip()]
        self.assertTrue(lines[2]["result"]["isError"])
        self.assertEqual(json.loads(lines[2]["result"]["content"][0]["text"])["status"],
                         "refused")


class GapResolutionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.m = sm.Memory(pathlib.Path(self.tmp.name) / "g.sqlite3")

    def tearDown(self):
        self.m.close(); self.tmp.cleanup()

    def test_remember_resolves_matching_gap(self):
        self.m.recall("Nobody said this.")
        self.assertEqual(len(self.m.gaps()), 1)
        self.m.remember("Nobody said this.")
        self.assertEqual(self.m.gaps(), [])
        self.assertEqual(self.m.status()["gaps"], 0)

    def test_unrelated_gap_stays(self):
        self.m.recall("missing A")
        self.m.remember("something else")
        self.assertEqual(len(self.m.gaps()), 1)

    def test_version_in_readme(self):
        readme = (pathlib.Path(__file__).resolve().parents[1] / "README.md").read_text(
            encoding="utf-8")
        self.assertIn(sm.__version__, readme)
