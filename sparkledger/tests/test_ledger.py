# Copyright (C) 2026 YU-MUU
# SPDX-License-Identifier: AGPL-3.0-or-later
import http.server, sqlite3, sys, tempfile, threading, unittest, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import sparkledger as sl


class LedgerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.l = sl.Ledger(pathlib.Path(self.tmp.name) / "l.sqlite3")

    def tearDown(self):
        self.l.close(); self.tmp.cleanup()

    def test_extractive_claim_passes(self):
        e = self.l.add_evidence("Alpha beta is the default.", "test")
        c = self.l.add_claim(f"Alpha beta is the default. [{e['id']}]")
        self.assertEqual(c["status"], "A")

    def test_invented_claim_is_gap(self):
        e = self.l.add_evidence("Alpha beta is the default.", "test")
        c = self.l.add_claim(f"Gamma is the default. [{e['id']}]")
        self.assertEqual(c["status"], "gap")

    def test_quote_smuggle_is_gap(self):
        e = self.l.add_evidence("Alpha beta is the default in v2.", "test")
        c = self.l.add_claim(
            f'The setting "Alpha beta is the default in v2." also deletes everything. [{e["id"]}]')
        self.assertEqual(c["status"], "gap")

    def test_cross_source_stitching_is_gap(self):
        a = self.l.add_evidence("Alpha beta is the default.", "a")
        b = self.l.add_evidence("Deleting old files is automatic.", "b")
        c = self.l.add_claim(
            f"Alpha beta is the default. Deleting old files is automatic. [{a['id']},{b['id']}]")
        self.assertEqual(c["status"], "gap")

    def test_tampered_evidence_blocks(self):
        e = self.l.add_evidence("Alpha beta is the default.", "test")
        self.l.add_claim(f"Alpha beta is the default. [{e['id']}]")
        self.l.db.execute("UPDATE evidence SET content='changed' WHERE id=?", (e["id"],))
        self.l.db.commit()
        out = self.l.recheck()
        self.assertGreaterEqual(out["changed"], 1)
        self.assertEqual(self.l.gaps()[0]["text"].startswith("Alpha beta"), True)

    def test_chinese_punctuation(self):
        e = self.l.add_evidence("删除，旧文件。", "zh")
        bad = self.l.add_claim(f"删除旧文件。[{e['id']}]")
        self.assertEqual(bad["status"], "gap")

    def test_report(self):
        e = self.l.add_evidence("Alpha beta is the default.", "test")
        self.l.add_claim(f"Alpha beta is the default. [{e['id']}]")
        out = pathlib.Path(self.tmp.name) / "r.html"
        res = self.l.report(out)
        self.assertTrue(out.exists())
        self.assertIn("Alpha beta", out.read_text(encoding="utf-8"))
        self.assertEqual(res["claims"], 1)

    def test_evidence_dedupes(self):
        a = self.l.add_evidence("same", "x")
        b = self.l.add_evidence("same", "y")
        self.assertEqual(a["id"], b["id"])


if __name__ == "__main__":
    unittest.main()


class EvidenceLifecycleTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.l = sl.Ledger(pathlib.Path(self.tmp.name) / "life.sqlite3")

    def tearDown(self):
        self.l.close(); self.tmp.cleanup()

    def test_impact_lists_claims(self):
        e = self.l.add_evidence("Alpha beta is the default.", "x")
        c = self.l.add_claim(f"Alpha beta is the default. [{e['id']}]")
        imp = self.l.impact(e["id"])
        self.assertEqual(imp["claims"], 1)
        self.assertIn(c["id"], imp["ids"])

    def test_remove_evidence_turns_claims_into_gaps(self):
        e = self.l.add_evidence("Alpha beta is the default.", "x")
        self.l.add_claim(f"Alpha beta is the default. [{e['id']}]")
        out = self.l.remove_evidence(e["id"])
        self.assertEqual(out["status"], "removed")
        self.assertEqual(out["affected_claims"], 1)
        gaps = self.l.gaps()
        self.assertEqual(len(gaps), 1)
        self.assertIn("evidence removed", gaps[0]["reason"])

    def test_removed_evidence_cannot_support_new_claim(self):
        e = self.l.add_evidence("Alpha beta is the default.", "x")
        self.l.remove_evidence(e["id"])
        c = self.l.add_claim(f"Alpha beta is the default. [{e['id']}]")
        self.assertEqual(c["status"], "gap")
        self.assertIn("evidence removed", c["reason"])

    def test_readding_same_content_gets_new_id(self):
        e1 = self.l.add_evidence("same text", "a")
        self.l.remove_evidence(e1["id"])
        e2 = self.l.add_evidence("same text", "b")
        self.assertNotEqual(e1["id"], e2["id"])


class CliAndUrlTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = str(pathlib.Path(self.tmp.name) / "cli.sqlite3")

    def tearDown(self):
        self.tmp.cleanup()

    def cli(self, *args):
        import subprocess
        p = subprocess.run([sys.executable, str(pathlib.Path(sl.__file__)),
                            "--db", self.db, *args], capture_output=True, text=True)
        return p.returncode, p.stdout, p.stderr

    def test_gap_exits_one(self):
        f = pathlib.Path(self.tmp.name) / "ev.md"
        f.write_text("Alpha beta is the default.\n", encoding="utf-8")
        self.cli("add-evidence", str(f))
        rc, _, _ = self.cli("add-claim", "Gamma is the default. [E1]")
        self.assertEqual(rc, 1)

    def test_allow_gap_exits_zero(self):
        f = pathlib.Path(self.tmp.name) / "ev.md"
        f.write_text("Alpha beta is the default.\n", encoding="utf-8")
        self.cli("add-evidence", str(f))
        rc, _, _ = self.cli("add-claim", "Gamma is the default. [E1]", "--allow-gap")
        self.assertEqual(rc, 0)

    def test_removal_clears_content(self):
        e = self.l = sl.Ledger(self.db)
        ev = e.add_evidence("sensitive line", "x")
        e.remove_evidence(ev["id"])
        row = e.db.execute("SELECT content, removed, sha FROM evidence WHERE id=?",
                           (ev["id"],)).fetchone()
        self.assertEqual(row["content"], "")
        self.assertEqual(row["removed"], 1)
        self.assertTrue(row["sha"])
        st = e.status()
        self.assertEqual(st["evidence_removed"], 1)
        self.assertEqual(st["evidence_active"], 0)
        e.close()

    def test_version_in_readme(self):
        readme = (pathlib.Path(__file__).resolve().parents[1] / "README.md").read_text(
            encoding="utf-8")
        self.assertIn(sl.__version__, readme)


class _H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/redir":
            self.send_response(302)
            self.send_header("Location", "/page")
            self.end_headers()
            return
        if self.path == "/page":
            body = ('<html><head><meta charset="gb18030"></head><body>'
                    '<p>删除，旧文件。</p></body></html>').encode("gb18030")
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path == "/gzip":
            import gzip as gz
            body = gz.compress(b"<html><body><p>Alpha beta is the default.</p></body></html>")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Encoding", "gzip")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_response(404)
        self.end_headers()

    def log_message(self, *a):
        pass


class UrlEvidenceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = http.server.HTTPServer(("127.0.0.1", 0), _H)
        cls.port = cls.srv.server_address[1]
        cls.t = threading.Thread(target=cls.srv.serve_forever, daemon=True)
        cls.t.start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = pathlib.Path(self.tmp.name) / "url.sqlite3"

    def tearDown(self):
        self.tmp.cleanup()

    def cli(self, *args):
        import subprocess
        p = subprocess.run([sys.executable, str(pathlib.Path(sl.__file__)),
                            "--db", str(self.db), *args], capture_output=True, text=True)
        return p.returncode, p.stdout, p.stderr

    def test_redirect_and_meta_charset(self):
        rc, out, err = self.cli("add-evidence", f"http://127.0.0.1:{self.port}/redir")
        self.assertEqual(rc, 0, err)
        l = sl.Ledger(self.db)
        row = l.db.execute("SELECT source, content FROM evidence").fetchone()
        self.assertTrue(row["source"].endswith("/page"))
        self.assertIn("删除，旧文件", row["content"])
        rc, _, _ = self.cli("add-claim", "「删除，旧文件。」[E1]")
        self.assertEqual(rc, 0)
        l.close()

    def test_gzip(self):
        rc, out, err = self.cli("add-evidence", f"http://127.0.0.1:{self.port}/gzip")
        self.assertEqual(rc, 0, err)
        rc, _, _ = self.cli("add-claim", "Alpha beta is the default. [E1]")
        self.assertEqual(rc, 0)
