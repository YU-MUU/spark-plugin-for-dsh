#!/usr/bin/env python3
# Copyright (C) 2026 YU-MUU
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Spark Memory — exact-record memory for agents, MCP over stdio.

No embeddings, no similarity, no confidence. A record is remembered if its
bytes are identical; anything else is a gap. Contradictions need a grounded
reason; they are reversible.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import sys
import time
from pathlib import Path

__version__ = "0.2.3"
DB_DEFAULT = Path.home() / ".spark" / "memory.sqlite3"

SCHEMA = """
CREATE TABLE IF NOT EXISTS records (
  id TEXT PRIMARY KEY,
  content TEXT NOT NULL,
  source TEXT DEFAULT '',
  t REAL NOT NULL,
  status TEXT NOT NULL DEFAULT 'A',
  gap INTEGER NOT NULL DEFAULT 0,
  query TEXT DEFAULT '',
  claim TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS claims (
  id TEXT PRIMARY KEY,
  target TEXT NOT NULL,
  reason TEXT NOT NULL,
  t REAL NOT NULL,
  active INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS conflicts (
  id TEXT PRIMARY KEY,
  topic TEXT NOT NULL,
  a TEXT NOT NULL,
  b TEXT NOT NULL,
  t REAL NOT NULL,
  resolved INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS relations (
  id TEXT PRIMARY KEY,
  kind TEXT NOT NULL,
  a TEXT NOT NULL,
  b TEXT NOT NULL,
  t REAL NOT NULL
);
"""


def h(*parts: str) -> str:
    return hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()[:20]


class Memory:
    def __init__(self, path: Path | str = DB_DEFAULT):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(self.path))
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        cols = {r[1] for r in self.db.execute("PRAGMA table_info(records)")}
        if "topic" not in cols:
            self.db.execute("ALTER TABLE records ADD COLUMN topic TEXT DEFAULT ''")
        if "resolved" not in cols:
            self.db.execute("ALTER TABLE records ADD COLUMN resolved INTEGER DEFAULT 0")
        self.db.commit()

    def close(self):
        self.db.close()

    # -- records -------------------------------------------------------
    def remember(self, content: str, source: str = "", topic: str = "") -> dict:
        content = content.strip()
        if not content:
            return {"status": "error", "reason": "empty content"}
        rid = h("A", content)
        row = self.db.execute("SELECT * FROM records WHERE id=?", (rid,)).fetchone()
        if row:
            topic = topic.strip()
            if topic and not (row["topic"] or ""):
                self.db.execute("UPDATE records SET topic=? WHERE id=?", (topic, rid))
                self.db.commit()
                return {"status": row["status"], "id": row["id"], "exact": True,
                        "topic_attached": topic}
            if topic and row["topic"] and row["topic"] != topic:
                return {"status": row["status"], "id": row["id"], "exact": True,
                        "topic_ignored": topic, "existing_topic": row["topic"],
                        "note": "identical content already recorded under another topic"}
            return {"status": row["status"], "id": row["id"], "exact": True}
        self.db.execute(
            "INSERT INTO records(id,content,source,t,topic) VALUES(?,?,?,?,?)",
            (rid, content, source, time.time(), topic.strip()))
        self.db.execute(
            "UPDATE records SET resolved=1 WHERE gap=1 AND resolved=0 AND query=?",
            (content,))
        fresh = []
        if topic.strip():
            for other in self.db.execute(
                    "SELECT id FROM records WHERE topic=? AND id<>? AND gap=0 AND status='A'",
                    (topic.strip(), rid)):
                cid = h("CONFLICT", topic.strip(), *sorted((other["id"], rid)))
                if not self.db.execute("SELECT 1 FROM conflicts WHERE id=?", (cid,)).fetchone():
                    self.db.execute(
                        "INSERT INTO conflicts(id,topic,a,b,t) VALUES(?,?,?,?,?)",
                        (cid, topic.strip(), other["id"], rid, time.time()))
                    fresh.append(cid)
        self.db.commit()
        out = {"status": "A", "id": rid, "exact": True}
        if fresh:
            out["conflicts"] = fresh
            out["note"] = ("same topic now has different records; "
                           "nothing was negated automatically")
        return out

    def recall(self, query: str) -> dict:
        query = query.strip()
        rid = h("A", query)
        row = self.db.execute("SELECT * FROM records WHERE id=?", (rid,)).fetchone()
        if row:
            if row["status"] == "N":
                reasons = [dict(r) for r in self.db.execute(
                    "SELECT target,reason FROM claims WHERE target=? AND active=1",
                    (row["id"],))]
                return {"status": "N", "id": row["id"],
                        "content": row["content"], "reasons": reasons}
            return {"status": "A", "id": row["id"], "content": row["content"],
                    "source": row["source"]}
        # no exact record: an affirmative gap, one per query
        gid = h("GAP", query)
        self.db.execute(
            "INSERT OR IGNORE INTO records(id,content,t,gap,query) "
            "VALUES(?,?,?,1,?)", (gid, query, time.time(), query))
        self.db.commit()
        return {"status": "gap", "query": query,
                "message": "no identical record; gap recorded"}

    def contradict(self, target_id: str, reason_id: str) -> dict:
        trow = self.db.execute("SELECT * FROM records WHERE id=?", (target_id,)).fetchone()
        rrow = self.db.execute("SELECT * FROM records WHERE id=?", (reason_id,)).fetchone()
        if not trow or not rrow:
            return {"status": "error", "reason": "target or reason not recorded"}
        if rrow["gap"]:
            return {"status": "refused", "reason": "a gap cannot be a reason"}
        if target_id == reason_id:
            return {"status": "refused", "reason": "self-negation"}
        cid = h("CLAIM", target_id, reason_id)
        self.db.execute(
            "INSERT OR IGNORE INTO claims(id,target,reason,t) VALUES(?,?,?,?)",
            (cid, target_id, reason_id, time.time()))
        self.db.execute("UPDATE records SET status='N', claim=? WHERE id=?",
                        (cid, target_id))
        self.db.commit()
        return {"status": "N", "claim": cid, "id": target_id,
                "reason": reason_id}

    def reaffirm(self, target_id: str) -> dict:
        row = self.db.execute("SELECT * FROM records WHERE id=?", (target_id,)).fetchone()
        if not row:
            return {"status": "error", "reason": "not recorded"}
        self.db.execute("UPDATE claims SET active=0 WHERE target=?", (target_id,))
        self.db.execute("UPDATE records SET status='A', claim='' WHERE id=?",
                        (target_id,))
        self.db.commit()
        return {"status": "A", "id": target_id}

    def declare(self, kind: str, a_id: str, b_id: str) -> dict:
        if kind not in ("same_kind", "same_individual"):
            return {"status": "error", "reason": "unknown relation"}
        for i in (a_id, b_id):
            if not self.db.execute("SELECT 1 FROM records WHERE id=?", (i,)).fetchone():
                return {"status": "error", "reason": f"not recorded: {i}"}
        rid = h("REL", kind, *sorted((a_id, b_id)))
        self.db.execute(
            "INSERT OR IGNORE INTO relations(id,kind,a,b,t) VALUES(?,?,?,?,?)",
            (rid, kind, a_id, b_id, time.time()))
        self.db.commit()
        return {"status": "A", "relation": kind, "id": rid}

    def recall_topic(self, topic: str) -> dict:
        rows = [dict(r) for r in self.db.execute(
            "SELECT id,content,status,t FROM records WHERE topic=? AND gap=0",
            (topic.strip(),))]
        cf = [dict(r) for r in self.db.execute(
            "SELECT id,a,b,resolved FROM conflicts WHERE topic=?", (topic.strip(),))]
        return {"topic": topic.strip(), "records": rows, "conflicts": cf}

    def conflicts(self) -> list[dict]:
        return [dict(r) for r in self.db.execute(
            "SELECT id,topic,a,b,resolved FROM conflicts WHERE resolved=0 "
            "ORDER BY t")]

    def resolve_conflict(self, conflict_id: str, target_id: str,
                         reason_id: str) -> dict:
        row = self.db.execute("SELECT * FROM conflicts WHERE id=?", (conflict_id,)).fetchone()
        if not row:
            return {"status": "error", "reason": "unknown conflict"}
        if target_id not in (row["a"], row["b"]):
            return {"status": "error", "reason": "target is not part of this conflict"}
        out = self.contradict(target_id, reason_id)
        if out["status"] == "N":
            self.db.execute("UPDATE conflicts SET resolved=1 WHERE id=?", (conflict_id,))
            self.db.commit()
        return out

    def gaps(self) -> list[dict]:
        return [dict(r) for r in self.db.execute(
            "SELECT id,query,t FROM records WHERE gap=1 AND resolved=0 ORDER BY t")]

    def status(self) -> dict:
        c = lambda sql: self.db.execute(sql).fetchone()[0]
        return {
            "version": __version__,
            "records_A": c("SELECT COUNT(*) FROM records WHERE status='A' AND gap=0"),
            "records_N": c("SELECT COUNT(*) FROM records WHERE status='N'"),
            "gaps": c("SELECT COUNT(*) FROM records WHERE gap=1 AND resolved=0"),
            "claims": c("SELECT COUNT(*) FROM claims WHERE active=1"),
            "relations": c("SELECT COUNT(*) FROM relations"),
        }


TOOLS = [
    {"name": "remember", "description": "Remember an exact text record. Identical bytes reuse the existing record.",
     "inputSchema": {"type": "object", "properties": {
         "content": {"type": "string"}, "source": {"type": "string"},
         "topic": {"type": "string"}},
         "required": ["content"]}},
    {"name": "recall", "description": "Recall by exact bytes only. No match returns an affirmative gap.",
     "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}},
                     "required": ["query"]}},
    {"name": "contradict", "description": "Negate a record with a reason record. The reason must not be a gap.",
     "inputSchema": {"type": "object", "properties": {
         "target_id": {"type": "string"}, "reason_id": {"type": "string"}},
         "required": ["target_id", "reason_id"]}},
    {"name": "reaffirm", "description": "Withdraw all active negations against a record.",
     "inputSchema": {"type": "object", "properties": {"target_id": {"type": "string"}},
                     "required": ["target_id"]}},
    {"name": "declare_relation", "description": "Record same_kind or same_individual between two records.",
     "inputSchema": {"type": "object", "properties": {
         "kind": {"type": "string", "enum": ["same_kind", "same_individual"]},
         "a_id": {"type": "string"}, "b_id": {"type": "string"}},
         "required": ["kind", "a_id", "b_id"]}},
    {"name": "conflicts", "description": "List unresolved topic conflicts.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "resolve_conflict", "description": "Negate one side of a conflict with a reason record.",
     "inputSchema": {"type": "object", "properties": {
         "conflict_id": {"type": "string"}, "target_id": {"type": "string"},
         "reason_id": {"type": "string"}},
         "required": ["conflict_id", "target_id", "reason_id"]}},
    {"name": "recall_topic", "description": "All records and conflicts for a topic.",
     "inputSchema": {"type": "object", "properties": {"topic": {"type": "string"}},
                     "required": ["topic"]}},
    {"name": "gaps", "description": "List open gaps.", "inputSchema": {"type": "object", "properties": {}}},
    {"name": "status", "description": "Record counts.", "inputSchema": {"type": "object", "properties": {}}},
]


def call_tool(mem: Memory, name: str, args: dict) -> dict:
    if name == "remember":
        return mem.remember(args.get("content", ""), args.get("source", ""),
                            args.get("topic", ""))
    if name == "recall":
        return mem.recall(args.get("query", ""))
    if name == "contradict":
        return mem.contradict(args.get("target_id", ""), args.get("reason_id", ""))
    if name == "reaffirm":
        return mem.reaffirm(args.get("target_id", ""))
    if name == "declare_relation":
        return mem.declare(args.get("kind", ""), args.get("a_id", ""), args.get("b_id", ""))
    if name == "conflicts":
        return {"conflicts": mem.conflicts()}
    if name == "resolve_conflict":
        return mem.resolve_conflict(args.get("conflict_id", ""),
                                    args.get("target_id", ""),
                                    args.get("reason_id", ""))
    if name == "recall_topic":
        return mem.recall_topic(args.get("topic", ""))
    if name == "gaps":
        return {"gaps": mem.gaps()}
    if name == "status":
        return mem.status()
    return {"status": "error", "reason": f"unknown tool {name}"}


def mcp_loop(mem: Memory) -> None:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except Exception:
            continue
        mid = msg.get("id")
        method = msg.get("method")
        if mid is None:
            continue  # notification
        if method == "initialize":
            result = {"protocolVersion": "2024-11-05",
                      "capabilities": {"tools": {}},
                      "serverInfo": {"name": "sparkmemory", "version": __version__}}
        elif method == "tools/list":
            result = {"tools": TOOLS}
        elif method == "tools/call":
            params = msg.get("params", {})
            name = params.get("name", "")
            args = params.get("arguments", {}) or {}
            out = call_tool(mem, name, args)
            result = {"content": [{"type": "text",
                                   "text": json.dumps(out, ensure_ascii=False)}],
                      "isError": out.get("status") in ("error", "refused")}
        elif method == "ping":
            result = {}
        else:
            sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": mid,
                                         "error": {"code": -32601,
                                                   "message": "method not found"}}) + "\n")
            sys.stdout.flush()
            continue
        sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": mid, "result": result},
                                    ensure_ascii=False) + "\n")
        sys.stdout.flush()


def main() -> int:
    ap = argparse.ArgumentParser(prog="sparkmemory")
    ap.add_argument("--db", default=str(DB_DEFAULT))
    ap.add_argument("--version", action="version", version=f"sparkmemory {__version__}")
    sub = ap.add_subparsers(dest="cmd")
    for name in ("remember", "recall", "contradict", "reaffirm", "gaps",
                 "status", "conflicts", "recall-topic"):
        sp = sub.add_parser(name)
        if name in ("remember",):
            sp.add_argument("text"); sp.add_argument("--source", default="")
            sp.add_argument("--topic", default="")
        elif name in ("recall", "recall-topic"):
            sp.add_argument("text")
        elif name in ("contradict", "reaffirm"):
            sp.add_argument("target")
            if name == "contradict":
                sp.add_argument("reason")
    args = ap.parse_args()
    mem = Memory(args.db)
    if not args.cmd:
        mcp_loop(mem)
        return 0
    if args.cmd == "remember":
        out = mem.remember(args.text, args.source, args.topic)
    elif args.cmd == "recall":
        out = mem.recall(args.text)
    elif args.cmd == "contradict":
        out = mem.contradict(args.target, args.reason)
    elif args.cmd == "reaffirm":
        out = mem.reaffirm(args.target)
    elif args.cmd == "gaps":
        out = {"gaps": mem.gaps()}
    elif args.cmd == "conflicts":
        out = {"conflicts": mem.conflicts()}
    elif args.cmd == "recall-topic":
        out = mem.recall_topic(args.text)
    else:
        out = mem.status()
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
