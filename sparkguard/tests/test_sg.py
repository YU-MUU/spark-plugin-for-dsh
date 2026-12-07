# Copyright (C) 2026 YU-MUU
# SPDX-License-Identifier: AGPL-3.0-or-later
"""End-to-end tests for the sparkguard CLI. Stdlib only, no network needed
except a local loopback HTTP server for the fetch tests."""
from __future__ import annotations

import ast
import gzip
import http.server
import importlib.util
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import threading
import unittest

REPO = pathlib.Path(__file__).resolve().parents[1]
SG = REPO / "sg.py"


def load_module():
    spec = importlib.util.spec_from_file_location("sg_under_test", SG)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["sg_under_test"] = mod
    spec.loader.exec_module(mod)
    return mod


def run(args, cwd, stdin=None):
    p = subprocess.run([sys.executable, str(SG)] + args, cwd=cwd,
                       input=stdin, capture_output=True, text=True)
    return p.returncode, p.stdout, p.stderr


class GateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cwd = pathlib.Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, name, text):
        p = self.cwd / name
        p.write_text(text, encoding="utf-8")
        return p

    def test_version_consistency(self):
        mod = load_module()
        version = (REPO / "VERSION").read_text(encoding="utf-8").strip()
        self.assertEqual(mod.__version__, version)
        self.assertIn(version, (REPO / "README.md").read_text(encoding="utf-8"))

    def test_extractive_line_passes(self):
        self.write("ev.md", "Alpha beta is the default.\n")
        self.assertEqual(run(["index", "ev.md"], self.cwd)[0], 0)
        self.write("d.md", "Alpha beta is the default. [E1]\n")
        rc, out, _ = run(["gate", "d.md"], self.cwd)
        self.assertEqual(rc, 0, out)
        self.assertIn("passed=1", out)

    def test_hallucination_is_blocked(self):
        self.write("ev.md", "Alpha beta is the default.\n")
        run(["index", "ev.md"], self.cwd)
        self.write("d.md", "Gamma is the default. [E1]\n")
        rc, out, _ = run(["gate", "d.md"], self.cwd)
        self.assertEqual(rc, 1)
        self.assertIn("blocked=1", out)

    def test_cross_source_stitching_is_blocked(self):
        self.write("a.md", "Alpha beta is the default.\n")
        self.write("b.md", "Deleting old files is automatic.\n")
        run(["index", "a.md", "b.md"], self.cwd)
        self.write("d.md",
                   "Alpha beta is the default. Deleting old files is automatic. "
                   "[E1,E2]\n")
        rc, out, _ = run(["gate", "d.md"], self.cwd)
        self.assertEqual(rc, 1)
        self.assertIn("fragment not supported", out)

    def test_quote_plus_invented_clause_is_blocked(self):
        self.write("ev.md", "Alpha beta is the default in v2.\n")
        run(["index", "ev.md"], self.cwd)
        self.write("d.md",
                   'The setting "Alpha beta is the default in v2." also deletes '
                   'everything. [E1]\n')
        rc, _, _ = run(["gate", "d.md"], self.cwd)
        self.assertEqual(rc, 1)

    def test_single_letter_quote_does_not_count(self):
        self.write("ev.md", "Alpha beta is the default.\n")
        run(["index", "ev.md"], self.cwd)
        self.write("d.md", 'The "A" thing. [E1]\n')
        rc, _, _ = run(["gate", "d.md"], self.cwd)
        self.assertEqual(rc, 1)

    def test_quote_only_line_passes(self):
        self.write("ev.md", "删除，旧文件。\n")
        run(["index", "ev.md"], self.cwd)
        self.write("d.md", "「删除，旧文件。」[E1]\n")
        rc, out, _ = run(["gate", "d.md"], self.cwd)
        self.assertEqual(rc, 0, out)

    def test_quote_only_line_rejects_wrong_text(self):
        self.write("ev.md", "删除，旧文件。\n")
        run(["index", "ev.md"], self.cwd)
        self.write("d.md", "「删除所有文件。」[E1]\n")
        self.assertEqual(run(["gate", "d.md"], self.cwd)[0], 1)

    def test_chinese_punctuation_breaks_contiguity(self):
        self.write("ev.md", "删除，旧文件。\n")
        run(["index", "ev.md"], self.cwd)
        self.write("a.md", "删除旧文件。[E1]\n")
        self.write("b.md", "删除，旧文件。[E1]\n")
        self.assertEqual(run(["gate", "a.md"], self.cwd)[0], 1)
        self.assertEqual(run(["gate", "b.md"], self.cwd)[0], 0)

    def test_tampered_snapshot_is_blocked(self):
        self.write("ev.md", "Alpha beta is the default.\n")
        run(["index", "ev.md"], self.cwd)
        snap = self.cwd / ".sparkguard" / "snapshots" / "E1.txt"
        snap.write_text("Alpha beta is changed.\n", encoding="utf-8")
        self.write("d.md", "Alpha beta is the default. [E1]\n")
        rc, out, _ = run(["gate", "d.md"], self.cwd)
        self.assertEqual(rc, 1)
        self.assertIn("sha256 mismatch", out)

    def test_json_still_exits_nonzero(self):
        self.write("ev.md", "Alpha beta is the default.\n")
        run(["index", "ev.md"], self.cwd)
        self.write("d.md", "Gamma. [E1]\n")
        rc, out, _ = run(["gate", "d.md", "--json"], self.cwd)
        self.assertEqual(rc, 1)
        report = json.loads(out)
        self.assertEqual(report["blocked"], 1)

    def test_index_is_stable_and_deduped(self):
        self.write("ev.md", "Alpha beta is the default.\n")
        run(["index", "ev.md"], self.cwd)
        run(["index", "ev.md"], self.cwd)
        idx = json.loads((self.cwd / ".sparkguard" / "index.json")
                         .read_text(encoding="utf-8"))
        self.assertEqual(len(idx["entries"]), 1)
        self.assertEqual(idx["entries"][0]["id"], "E1")

    def test_code_fence_is_scanned_by_default(self):
        self.write("ev.md", "Alpha beta is the default.\n")
        run(["index", "ev.md"], self.cwd)
        self.write("d.md", "```\nGamma is the default. [E1]\n```\n")
        self.assertEqual(run(["gate", "d.md"], self.cwd)[0], 1)

    def test_allow_code_skips_fenced_content(self):
        self.write("ev.md", "Alpha beta is the default.\n")
        run(["index", "ev.md"], self.cwd)
        self.write("d.md", "```\nGamma is the default. [E1]\n```\n")
        self.assertEqual(run(["gate", "d.md", "--allow-code"], self.cwd)[0], 0)

    def test_fence_delimiters_are_not_claims(self):
        self.write("ev.md", "Alpha beta is the default.\n")
        run(["index", "ev.md"], self.cwd)
        self.write("d.md", "```\n```\n")
        rc, out, _ = run(["gate", "d.md"], self.cwd)
        self.assertEqual(rc, 0)
        self.assertIn("claims=0", out)

    def test_strict_alias_is_accepted(self):
        self.write("ev.md", "Alpha beta is the default.\n")
        run(["index", "ev.md"], self.cwd)
        self.write("d.md", "Gamma. [E1]\n")
        self.assertEqual(run(["gate", "d.md", "--strict"], self.cwd)[0], 1)

    def test_version_flag(self):
        rc, out, _ = run(["--version"], self.cwd)
        self.assertEqual(rc, 0)
        self.assertIn("sparkguard 0.6.2", out)


class HelperTest(unittest.TestCase):
    def test_html_to_text(self):
        mod = load_module()
        html = b"<html><head><style>x{}</style></head><body><p>Hello</p><p>World</p></body></html>"
        text = mod.html_to_text(html, "utf-8")
        self.assertIn("Hello", text)
        self.assertIn("World", text)
        self.assertNotIn("x{}", text)

    def test_meta_charset(self):
        mod = load_module()
        raw = '<html><head><meta charset="gb18030"></head></html>'.encode()
        self.assertEqual(mod.meta_charset(raw), "gb18030")

    def test_stdlib_only(self):
        tree = ast.parse(SG.read_text(encoding="utf-8"))
        stdlib = set(sys.stdlib_module_names)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    self.assertIn(a.name.split(".")[0], stdlib)
            elif isinstance(node, ast.ImportFrom) and node.module:
                self.assertIn(node.module.split(".")[0], stdlib)


class _Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = b"<html><head><meta charset='utf-8'></head><body><p>Spark page text.</p></body></html>"
        if self.path == "/gzip":
            body = gzip.compress(body)
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Encoding", "gzip")
        else:
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


class FetchTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = http.server.HTTPServer(("127.0.0.1", 0), _Handler)
        cls.port = cls.srv.server_address[1]
        cls.thread = threading.Thread(target=cls.srv.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def test_fetch_plain_and_gzip(self):
        tmp = tempfile.TemporaryDirectory()
        cwd = pathlib.Path(tmp.name)
        url = f"http://127.0.0.1:{self.port}/page"
        rc, out, err = run(["fetch", url], cwd)
        self.assertEqual(rc, 0, err)
        gz = f"http://127.0.0.1:{self.port}/gzip"
        rc, out, err = run(["fetch", gz], cwd)
        self.assertEqual(rc, 0, err)
        idx = json.loads((cwd / ".sparkguard" / "index.json")
                         .read_text(encoding="utf-8"))
        self.assertEqual(len(idx["entries"]), 2)
        for e in idx["entries"]:
            self.assertIn("+00:00", e["fetched_at"])
        snap = (cwd / ".sparkguard" / "snapshots" / "E1.txt").read_text(
            encoding="utf-8")
        self.assertIn("Spark page text.", snap)
        tmp.cleanup()


if __name__ == "__main__":
    unittest.main()
