#!/usr/bin/env python3
# Copyright (C) 2026 YU-MUU
# SPDX-License-Identifier: AGPL-3.0-or-later
"""sparkguard — a V4-flavoured gate for DeepSeek Harness output. Version in VERSION.

Evidence comes from two recorded sources only:
    files the user provides, and pages recorded with `fetch`.
Every citation is checked against the stored snapshot AND its sha256.
"""
from __future__ import annotations

import argparse
import datetime as dt
import gzip
import hashlib
import json
import re
import sys
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

__version__ = "0.6.2"
ROOT = Path(".sparkguard")
INDEX = ROOT / "index.json"
SNAPS = ROOT / "snapshots"

TEXT_SUFFIX = {".txt", ".md", ".markdown", ".py", ".json", ".yaml", ".yml",
               ".toml", ".c", ".h", ".S", ".s", ".sh", ".csv", ".log", ".tex"}
CITE = re.compile(r"\[(E\d+(?:\s*,\s*E\d+)*)\]")
QUOTED = re.compile(r"[「『\"“]([^」』\"”]{1,})[」』\"”]")
TOKEN = re.compile(r"[A-Za-z0-9_]+|[\u4e00-\u9fff]|[^\sA-Za-z0-9_\u4e00-\u9fff]")


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def now_utc() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def tokens(s: str) -> list[str]:
    return [t.lower() for t in TOKEN.findall(s)]


def contains_tokens(needle: list[str], hay: list[str]) -> bool:
    if not needle:
        return True
    n = len(needle)
    for i in range(len(hay) - n + 1):
        if hay[i:i + n] == needle:
            return True
    return False


def load_index(required: bool = True) -> dict:
    if INDEX.exists():
        try:
            return json.loads(INDEX.read_text(encoding="utf-8"))
        except Exception:
            print("index is not readable JSON", file=sys.stderr)
            if required:
                raise SystemExit(2)
    if required:
        print("no index; run: sg.py index <paths> | sg.py fetch <urls>",
              file=sys.stderr)
        raise SystemExit(2)
    return {"root": str(Path.cwd()), "entries": []}


def save_index(idx: dict) -> None:
    ROOT.mkdir(parents=True, exist_ok=True)
    INDEX.write_text(json.dumps(idx, ensure_ascii=False, indent=1),
                     encoding="utf-8")


def read_document(path: Path) -> str | None:
    if path.suffix.lower() in TEXT_SUFFIX:
        try:
            return path.read_text(encoding="utf-8", errors="replace")
        except Exception:
            return None
    if path.suffix.lower() == ".pdf":
        try:
            import subprocess
            out = subprocess.run(["pdftotext", str(path), "-"],
                                 capture_output=True, timeout=30)
            if out.returncode == 0:
                return out.stdout.decode("utf-8", "replace")
        except Exception:
            return None
    return None


def add_entry(idx: dict, entry: dict, dedupe_key: str) -> tuple[str, bool]:
    for e in idx["entries"]:
        if e.get("key") == dedupe_key:
            return e["id"], False
    eid = f"E{len(idx['entries']) + 1}"
    entry["id"] = eid
    entry["key"] = dedupe_key
    idx["entries"].append(entry)
    return eid, True


def cmd_index(args) -> int:
    ROOT.mkdir(parents=True, exist_ok=True)
    SNAPS.mkdir(parents=True, exist_ok=True)
    idx = {"root": str(Path.cwd()), "entries": []} if args.reset else load_index(False)
    added, reused = [], []
    seen = set()
    for raw in args.paths:
        p = Path(raw).resolve()
        targets = sorted(p.rglob("*")) if p.is_dir() else [p]
        for q in targets:
            if not q.is_file() or q in seen:
                continue
            seen.add(q)
            text = read_document(q)
            if text is None:
                continue
            data = text.encode("utf-8")
            key = f"file:{q}:{sha(data)}"
            eid, new = add_entry(idx, {"kind": "file", "path": str(q),
                                       "sha256": sha(data), "chars": len(text),
                                       "bytes": len(data),
                                       "recorded_at": now_utc()}, key)
            if new:
                (SNAPS / f"{eid}.txt").write_bytes(data)
                added.append(eid)
            else:
                reused.append(eid)
            e = next(x for x in idx["entries"] if x["id"] == eid)
            e["snapshot"] = f"snapshots/{eid}.txt"
    if not added and not reused:
        print("no readable text evidence found", file=sys.stderr)
        return 2
    save_index(idx)
    if args.json:
        print(json.dumps({"index": str(INDEX), "added": added,
                          "reused": reused, "entries": idx["entries"]},
                         ensure_ascii=False, indent=1))
        return 0
    print(f"index: +{len(added)} new, {len(reused)} reused -> {INDEX}")
    for e in idx["entries"]:
        head = snapshot_text(e)[:90].replace("\n", " ")
        print(f"  {e['id']}  {e.get('path') or e.get('url')}  {head}")
    return 0


class _Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts, self.skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript"):
            self.skip += 1
        elif tag in ("p", "br", "div", "li", "tr", "h1", "h2", "h3", "h4"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript") and self.skip:
            self.skip -= 1
        elif tag in ("p", "div", "li", "tr"):
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def html_to_text(raw: bytes, charset: str) -> str:
    try:
        h = raw.decode(charset or "utf-8", "replace")
    except LookupError:
        h = raw.decode("utf-8", "replace")
    p = _Text()
    p.feed(h)
    text = "".join(p.parts)
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text)
    return text.strip() + "\n"


def meta_charset(raw: bytes) -> str | None:
    head = raw[:4096].decode("ascii", "ignore")
    m = re.search(r"<meta[^>]+charset=[\"']?([A-Za-z0-9_-]+)", head, re.I)
    return m.group(1) if m else None


def fetch_one(url: str, timeout: int, max_bytes: int):
    req = urllib.request.Request(url, headers={
        "User-Agent": f"Mozilla/5.0 (compatible; sparkguard/{__version__})",
        "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read(max_bytes + 1)
        if r.headers.get("Content-Encoding", "").lower() == "gzip":
            raw = gzip.decompress(raw)
        ctype = r.headers.get("Content-Type", "")
        charset = r.headers.get_content_charset() or meta_charset(raw) or "utf-8"
        final = r.geturl()
    if len(raw) > max_bytes:
        raw = raw[:max_bytes]
        print(f"note: {url} truncated to {max_bytes} bytes", file=sys.stderr)
    text = html_to_text(raw, charset) if "html" in ctype.lower() \
        else raw.decode(charset, "replace")
    return raw, text, ctype, final


def cmd_fetch(args) -> int:
    ROOT.mkdir(parents=True, exist_ok=True)
    SNAPS.mkdir(parents=True, exist_ok=True)
    idx = load_index(False)
    added, reused = [], []
    for url in args.urls:
        try:
            raw, text, ctype, final = fetch_one(url, args.timeout, args.max_bytes)
        except Exception as e:
            print(f"skip {url}: {e}", file=sys.stderr)
            continue
        data = text.encode("utf-8")
        key = f"web:{final}:{sha(data)}"
        eid, new = add_entry(idx, {"kind": "web", "path": final, "url": final,
                                   "fetched_at": now_utc(),
                                   "content_type": ctype,
                                   "sha256": sha(data),
                                   "raw_sha256": sha(raw),
                                   "chars": len(text), "bytes": len(data)},
                             key)
        e = next(x for x in idx["entries"] if x["id"] == eid)
        e["snapshot"] = f"snapshots/{eid}.txt"
        if new:
            (SNAPS / f"{eid}.txt").write_bytes(data)
            (SNAPS / f"{eid}.raw").write_bytes(raw)
            added.append(eid)
        else:
            reused.append(eid)
    if not added and not reused:
        print("nothing fetched", file=sys.stderr)
        return 2
    save_index(idx)
    if args.json:
        print(json.dumps({"added": added, "reused": reused}, ensure_ascii=False))
        return 0
    print(f"fetch: +{len(added)} new, {len(reused)} reused -> {INDEX}")
    for e in idx["entries"]:
        if e["id"] in added or e["id"] in reused:
            print(f"  {e['id']}  {e.get('url')}  {e['chars']} chars  "
                  f"{e['fetched_at']}")
    return 0


def snapshot_path(e: dict) -> Path:
    return INDEX.parent / e["snapshot"]


def snapshot_text(e: dict) -> str:
    return snapshot_path(e).read_text(encoding="utf-8", errors="replace")


def check_snapshot(e: dict) -> str | None:
    try:
        data = snapshot_path(e).read_bytes()
    except Exception as ex:
        return f"snapshot missing: {ex}"
    if sha(data) != e.get("sha256"):
        return "snapshot sha256 mismatch (file edited after recording)"
    return None


def meaningful_quote(q: str) -> bool:
    """A quote must carry at least two tokens or two Han characters."""
    return len(tokens(q)) >= 2 or len(re.findall(r"[\u4e00-\u9fff]", q)) >= 2


def split_claims(draft: str, allow_code: bool = False):
    """Delimiter lines are not claims. Fenced content is checked unless the
    caller explicitly allows code (--allow-code)."""
    out, in_code = [], False
    for line in draft.splitlines():
        t = line.strip()
        if t.startswith("```"):
            in_code = not in_code
            continue
        if not t or t.startswith("#") or t.startswith("---"):
            continue
        if in_code and allow_code:
            continue
        out.append(t)
    return out


def check_claim(text: str, by_id: dict) -> tuple[bool, str]:
    ids = []
    for m in CITE.finditer(text):
        ids += [x.strip() for x in m.group(1).split(",")]
    if not ids:
        return False, "no citation"
    unknown = [i for i in ids if i not in by_id]
    if unknown:
        return False, "unknown citation " + ",".join(unknown)

    snaps, raw_texts = [], []
    for i in ids:
        e = by_id[i]
        err = check_snapshot(e)
        if err:
            return False, f"{i}: {err}"
        t = snapshot_text(e)
        raw_texts.append(t)
        snaps.append(tokens(t))

    body = CITE.sub("", text)
    quotes = [(m.start(), m.end(), m.group(1))
              for m in QUOTED.finditer(body) if meaningful_quote(m.group(1))]
    # a claim passes only if ONE cited snapshot supports all of it
    reasons = []
    for i in ids:
        e = by_id[i]
        snap_text = snapshot_text(e)
        snap = tokens(snap_text)
        ok = True
        for _s, _t, q in quotes:
            if q not in snap_text:
                ok = False
                reasons.append(f"{i}: quote not found: {q[:40]}")
                break
        if not ok:
            continue
        pos, frags = 0, []
        for s0, t0, _q in quotes:
            frags.append(body[pos:s0])
            pos = t0
        frags.append(body[pos:])
        for frag in frags:
            toks = tokens(frag)
            if not toks:
                continue
            if not contains_tokens(toks, snap):
                ok = False
                reasons.append(f"{i}: fragment not supported: {frag.strip()[:50]}")
                break
        if ok:
            return True, "supported by " + i
    return False, (reasons[0] if reasons else "not supported by any cited snapshot")


def cmd_gate(args) -> int:
    idx = load_index(True)
    by_id = {e["id"]: e for e in idx["entries"]}
    draft = Path(args.draft).read_text(encoding="utf-8", errors="replace") \
        if args.draft and args.draft != "-" else sys.stdin.read()
    claims = split_claims(draft, allow_code=args.allow_code)
    results, ok = [], 0
    for text in claims:
        good, why = check_claim(text, by_id)
        ok += 1 if good else 0
        results.append({"text": text, "ok": good, "reason": why})
    out = {"claims": len(claims), "passed": ok,
           "blocked": len(claims) - ok, "results": results}
    if args.json:
        print(json.dumps(out, ensure_ascii=False, indent=1))
    else:
        print(f"claims={out['claims']}  passed={ok}  blocked={out['blocked']}")
        if out["blocked"]:
            print("\nBLOCKED:")
            for r in results:
                if not r["ok"]:
                    print(f"  - [{r['reason']}] {r['text']}")
    if args.soft:
        return 0
    return 1 if out["blocked"] else 0


def cmd_show(args) -> int:
    idx = load_index(True)
    by_id = {e["id"]: e for e in idx["entries"]}
    e = by_id.get(args.id)
    if not e:
        print("unknown id", file=sys.stderr)
        return 2
    err = check_snapshot(e)
    if err:
        print(f"warning: {err}", file=sys.stderr)
    sys.stdout.write(snapshot_text(e))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(
        description=f"V4-style evidence gate (sparkguard {__version__})")
    ap.add_argument("--version", action="version",
                    version=f"sparkguard {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)

    pi = sub.add_parser("index", help="append files as evidence (stable ids)")
    pi.add_argument("paths", nargs="+")
    pi.add_argument("--reset", action="store_true", help="discard the old index")
    pi.add_argument("--json", action="store_true")
    pi.set_defaults(fn=cmd_index)

    pf = sub.add_parser("fetch", help="append web pages as evidence")
    pf.add_argument("urls", nargs="+")
    pf.add_argument("--timeout", type=int, default=20)
    pf.add_argument("--max-bytes", type=int, default=3_000_000)
    pf.add_argument("--json", action="store_true")
    pf.set_defaults(fn=cmd_fetch)

    pg = sub.add_parser("gate", help="check a draft; every claim needs [E#]")
    pg.add_argument("draft", nargs="?", default="-")
    pg.add_argument("--soft", action="store_true",
                    help="exit 0 even when something is blocked (not recommended)")
    pg.add_argument("--strict", action="store_true",
                    help="deprecated alias; strict is the default")
    pg.add_argument("--allow-code", action="store_true",
                    help="skip fenced code blocks instead of checking them")
    pg.add_argument("--json", action="store_true")
    pg.set_defaults(fn=cmd_gate)

    ps = sub.add_parser("show", help="print one evidence snapshot")
    ps.add_argument("id")
    ps.set_defaults(fn=cmd_show)

    args = ap.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
