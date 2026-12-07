#!/usr/bin/env python3
# Copyright (C) 2026 YU-MUU
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Spark Ledger — long-lived claims, each one attached to evidence.

A claim is admitted only if one recorded evidence item supports the whole line.
Unsupported claims stay in the ledger as gaps, with the reason. Evidence is
hashed and re-checked; a changed evidence item blocks every claim that cites it.
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import sqlite3
import sys
import time
import urllib.request
from pathlib import Path

__version__ = "0.2.3"
DEFAULT_DB = Path.home() / ".spark" / "ledger.sqlite3"

SCHEMA = """
CREATE TABLE IF NOT EXISTS evidence (
  id TEXT PRIMARY KEY,
  content TEXT NOT NULL,
  source TEXT NOT NULL,
  sha TEXT NOT NULL,
  t REAL NOT NULL,
  removed INTEGER NOT NULL DEFAULT 0,
  removed_at REAL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS claims (
  id TEXT PRIMARY KEY,
  text TEXT NOT NULL,
  cites TEXT NOT NULL,
  status TEXT NOT NULL,
  reason TEXT DEFAULT '',
  t REAL NOT NULL
);
"""

TOKEN = re.compile(r"[A-Za-z0-9_]+|[\u4e00-\u9fff]|[^\sA-Za-z0-9_\u4e00-\u9fff]")
QUOTED = re.compile(r"[「『\"“]([^」』\"”]{1,})[」』\"”]")
CITE = re.compile(r"\[(E\d+(?:\s*,\s*E\d+)*)\]")


def sha(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def tokens(s: str) -> list[str]:
    return [t.lower() for t in TOKEN.findall(s)]


def contains_tokens(needle: list[str], hay: list[str]) -> bool:
    if not needle:
        return True
    n = len(needle)
    return any(hay[i:i + n] == needle for i in range(len(hay) - n + 1))


def meaningful_quote(q: str) -> bool:
    return len(tokens(q)) >= 2 or len(re.findall(r"[\u4e00-\u9fff]", q)) >= 2


class Ledger:
    def __init__(self, path: Path | str = DEFAULT_DB):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(self.path))
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        cols = {r[1] for r in self.db.execute("PRAGMA table_info(evidence)")}
        if "removed" not in cols:
            self.db.execute("ALTER TABLE evidence ADD COLUMN removed INTEGER DEFAULT 0")
            self.db.execute("ALTER TABLE evidence ADD COLUMN removed_at REAL DEFAULT 0")
            self.db.commit()

    def close(self):
        self.db.close()

    # -- evidence ------------------------------------------------------
    def add_evidence(self, content: str, source: str) -> dict:
        content = content.strip()
        if not content:
            return {"status": "error", "reason": "empty evidence"}
        digest = sha(content)
        row = self.db.execute(
            "SELECT id FROM evidence WHERE sha=? AND removed=0", (digest,)).fetchone()
        if row:
            return {"status": "A", "id": row["id"], "exact": True}
        eid = f"E{self.db.execute('SELECT COUNT(*) FROM evidence').fetchone()[0] + 1}"
        self.db.execute(
            "INSERT INTO evidence(id,content,source,sha,t) VALUES(?,?,?,?,?)",
            (eid, content, source, digest, time.time()))
        self.db.commit()
        return {"status": "A", "id": eid, "chars": len(content),
                "source": source}

    # -- claims --------------------------------------------------------
    def support(self, text: str) -> tuple[bool, str, list[str]]:
        ids = []
        for m in CITE.finditer(text):
            ids += [x.strip() for x in m.group(1).split(",")]
        if not ids:
            return False, "no citation", []
        rows = []
        for eid in ids:
            row = self.db.execute("SELECT * FROM evidence WHERE id=?", (eid,)).fetchone()
            if not row:
                return False, f"unknown evidence {eid}", ids
            if row["removed"]:
                return False, f"{eid}: evidence removed", ids
            if sha(row["content"]) != row["sha"]:
                return False, f"{eid}: content sha256 mismatch (edited after recording)", ids
            rows.append(row)
        body = CITE.sub("", text)
        quotes = [(m.start(), m.end(), m.group(1))
                  for m in QUOTED.finditer(body) if meaningful_quote(m.group(1))]
        reasons = []
        for row in rows:
            content, snap = row["content"], tokens(row["content"])
            eid = row["id"]
            ok = True
            for _s, _e, q in quotes:
                if q not in content:
                    ok = False; reasons.append(f"{eid}: quote not found: {q[:40]}"); break
            if not ok:
                continue
            pos, frags = 0, []
            for s0, e0, _q in quotes:
                frags.append(body[pos:s0]); pos = e0
            frags.append(body[pos:])
            for frag in frags:
                tk = tokens(frag)
                if tk and not contains_tokens(tk, snap):
                    ok = False; reasons.append(f"{eid}: fragment not supported: {frag.strip()[:50]}"); break
            if ok:
                return True, f"supported by {eid}", ids
        return False, (reasons[0] if reasons else "not supported by any single evidence item"), ids

    def add_claim(self, text: str) -> dict:
        text = text.strip()
        if not text:
            return {"status": "error", "reason": "empty claim"}
        good, why, ids = self.support(text)
        cid = "C" + sha("|".join(sorted(ids)) + "|" + text)[:16]
        self.db.execute(
            "INSERT OR REPLACE INTO claims(id,text,cites,status,reason,t) "
            "VALUES(?,?,?,?,?,?)",
            (cid, text, ",".join(ids), "A" if good else "gap", why, time.time()))
        self.db.commit()
        return {"status": "A" if good else "gap", "id": cid, "reason": why,
                "cites": ids}

    def recheck(self) -> dict:
        rows = list(self.db.execute("SELECT * FROM claims"))
        changed = 0
        for row in rows:
            good, why, ids = self.support(row["text"])
            status = "A" if good else "gap"
            if status != row["status"] or why != row["reason"]:
                changed += 1
                self.db.execute("UPDATE claims SET status=?,reason=? WHERE id=?",
                                (status, why, row["id"]))
        self.db.commit()
        return {"checked": len(rows), "changed": changed}

    def impact(self, eid: str) -> dict:
        rows = [dict(r) for r in self.db.execute("SELECT * FROM claims")]
        hit = [r for r in rows if eid in [x for x in r["cites"].split(",") if x]]
        return {"evidence": eid, "claims": len(hit),
                "ids": [r["id"] for r in hit],
                "texts": [r["text"] for r in hit]}

    def remove_evidence(self, eid: str) -> dict:
        row = self.db.execute("SELECT * FROM evidence WHERE id=?", (eid,)).fetchone()
        if not row:
            return {"status": "error", "reason": "unknown evidence"}
        before = self.impact(eid)
        self.db.execute(
            "UPDATE evidence SET removed=1, removed_at=?, content='' WHERE id=?",
            (time.time(), eid))
        self.db.commit()
        out = self.recheck()
        return {"status": "removed", "evidence": eid,
                "affected_claims": before["claims"],
                "rechecked": out["checked"], "changed": out["changed"]}

    def gaps(self) -> list[dict]:
        return [dict(r) for r in self.db.execute(
            "SELECT id,text,reason FROM claims WHERE status='gap' ORDER BY t")]

    def status(self) -> dict:
        c = lambda q: self.db.execute(q).fetchone()[0]
        return {"version": __version__,
                "evidence": c("SELECT COUNT(*) FROM evidence"),
                "evidence_active": c("SELECT COUNT(*) FROM evidence WHERE removed=0"),
                "evidence_removed": c("SELECT COUNT(*) FROM evidence WHERE removed=1"),
                "claims": c("SELECT COUNT(*) FROM claims"),
                "supported": c("SELECT COUNT(*) FROM claims WHERE status='A'"),
                "gaps": c("SELECT COUNT(*) FROM claims WHERE status='gap'")}

    # -- report --------------------------------------------------------
    def report(self, out: Path) -> dict:
        ev = list(self.db.execute("SELECT * FROM evidence ORDER BY id"))
        cl = list(self.db.execute("SELECT * FROM claims ORDER BY t"))
        parts = ["""<!doctype html><meta charset="utf-8">
<title>Spark Ledger</title>
<style>
body{font:14px/1.6 system-ui,sans-serif;max-width:960px;margin:40px auto;padding:0 16px;color:#111}
h1{font-size:22px} .ok{color:#0a7a32} .gap{color:#a33}
table{border-collapse:collapse;width:100%;margin:12px 0}
td,th{border-bottom:1px solid #ddd;padding:6px;text-align:left;vertical-align:top}
code{background:#f4f4f4;padding:1px 4px}
</style>""",
                 f"<h1>Spark Ledger</h1>",
                 f"<p>evidence {len(ev)} · claims {len(cl)} · "
                 f"gaps {sum(1 for c in cl if c['status'] != 'A')}</p>"]
        parts.append("<h2>Claims</h2><table><tr><th>status</th><th>claim</th><th>reason</th></tr>")
        for c in cl:
            klass = "ok" if c["status"] == "A" else "gap"
            parts.append(f"<tr><td class='{klass}'>{c['status']}</td>"
                         f"<td>{html.escape(c['text'])}</td>"
                         f"<td>{html.escape(c['reason'])}</td></tr>")
        parts.append("</table><h2>Evidence</h2><table><tr><th>id</th><th>source</th><th>chars</th><th>removed</th><th>sha256</th></tr>")
        for e in ev:
            parts.append(f"<tr><td>{e['id']}</td><td>{html.escape(e['source'])}</td>"
                         f"<td>{len(e['content'])}</td>"
                         f"<td>{'yes' if e['removed'] else ''}</td>"
                         f"<td><code>{e['sha'][:16]}…</code></td></tr>")
        parts.append("</table>")
        out.write_text("".join(parts), encoding="utf-8")
        return {"report": str(out), "evidence": len(ev), "claims": len(cl)}


def meta_charset(raw: bytes) -> str:
    head = raw[:4096].decode("ascii", "ignore")
    m = re.search(r"<meta[^>]+charset=[\"']?([A-Za-z0-9_-]+)", head, re.I)
    return m.group(1) if m else "utf-8"


def decode_body(raw: bytes, charset: str) -> str:
    try:
        return raw.decode(charset or "utf-8", "replace")
    except LookupError:
        return raw.decode("utf-8", "replace")


def read_html(raw: bytes, charset: str = "utf-8") -> str:
    try:
        text = raw.decode(charset, "replace")
    except LookupError:
        text = raw.decode("utf-8", "replace")
    text = re.sub(r"(?is)<(script|style).*?</\1>", " ", text)
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    text = html.unescape(text)
    return re.sub(r"[ \t\r\f\v]+", " ", text).strip()


def main() -> int:
    ap = argparse.ArgumentParser(prog="sparkledger")
    ap.add_argument("--db", default=str(DEFAULT_DB))
    ap.add_argument("--version", action="version", version=f"sparkledger {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)

    pe = sub.add_parser("add-evidence")
    pe.add_argument("path")

    pc = sub.add_parser("add-claim")
    pc.add_argument("text")
    pc.add_argument("--allow-gap", action="store_true",
                    help="exit 0 even when the claim is a gap")

    sub.add_parser("check")
    sub.add_parser("gaps")
    sub.add_parser("status")

    prm = sub.add_parser("remove-evidence")
    prm.add_argument("id")

    pim = sub.add_parser("impact")
    pim.add_argument("id")

    pr = sub.add_parser("report")
    pr.add_argument("out", nargs="?", default="ledger.html")

    args = ap.parse_args()
    led = Ledger(args.db)
    if args.cmd == "add-evidence":
        if args.path.startswith(("http://", "https://")):
            import zlib
            req = urllib.request.Request(args.path, headers={
                "User-Agent": f"Mozilla/5.0 (compatible; sparkledger/{__version__})",
                "Accept-Encoding": "gzip"})
            with urllib.request.urlopen(req, timeout=20) as r:
                raw = r.read(5_000_001)
                if r.headers.get("Content-Encoding", "").lower() == "gzip":
                    d = zlib.decompressobj(16 + zlib.MAX_WBITS)
                    raw = d.decompress(raw, 5_000_000)
                ctype = r.headers.get("Content-Type", "")
                charset = r.headers.get_content_charset() or meta_charset(raw)
                source = r.geturl()
            if len(raw) > 5_000_000:
                raw = raw[:5_000_000]
            content = read_html(raw, charset) if "html" in ctype.lower() \
                else decode_body(raw, charset)
        else:
            p = Path(args.path)
            content = p.read_text(encoding="utf-8", errors="replace")
            source = str(p)
        out = led.add_evidence(content, source)
    elif args.cmd == "add-claim":
        out = led.add_claim(args.text)
    elif args.cmd == "check":
        out = led.recheck()
    elif args.cmd == "gaps":
        out = {"gaps": led.gaps()}
    elif args.cmd == "remove-evidence":
        out = led.remove_evidence(args.id)
    elif args.cmd == "impact":
        out = led.impact(args.id)
    elif args.cmd == "report":
        out = led.report(Path(args.out))
    else:
        out = led.status()
    print(json.dumps(out, ensure_ascii=False, indent=1))
    if out.get("status") == "error":
        return 2
    if out.get("status") == "gap" and not getattr(args, "allow_gap", False):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
