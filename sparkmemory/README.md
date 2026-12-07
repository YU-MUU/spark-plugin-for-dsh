# Spark Memory

**Version 0.2.3** — exact-record memory for agents, exposed as an MCP server.

No embeddings. No similarity search. No confidence. A memory exists if its bytes
are identical; anything else is a **gap**. Contradictions need a reason record,
and they are reversible.

```text
remember   identical bytes reuse the same id
recall     exact only; a miss creates an affirmative gap
contradict target + reason; a gap cannot be the reason
reaffirm   withdraw all active negations
declare    same_kind / same_individual between two records
conflicts  list unresolved topic conflicts (nothing is auto-negated)
resolve    negate one side with a reason record
gaps       list what is still missing (remembering the exact text closes it)
```

## Why

Vector memory answers every query with "the closest thing", even when nothing
matches. Spark Memory does the opposite: if no identical record exists, it says
so and records the gap. That makes memory auditable and keeps drift visible.

The price is recall: paraphrases do not match. That is the design, not a bug.

## Install

Python 3.10+, standard library only.

```bash
git clone https://github.com/YU-MUU/SparkMemory
cd SparkMemory
python3 sparkmemory.py --version
```

Data lives in `~/.spark/memory.sqlite3` unless `--db` is given.

## Use as an MCP server

Register a stdio MCP server with:

```json
{
  "command": "python3",
  "args": ["/absolute/path/to/sparkmemory.py"]
}
```

The server speaks JSON-RPC over stdio and exposes ten tools: `remember`,
`recall`, `recall_topic`, `contradict`, `reaffirm`, `declare_relation`,
`conflicts`, `resolve_conflict`, `gaps`, `status`.

## CLI

```bash
python3 sparkmemory.py remember "天空是蓝的" --source note --topic sky
python3 sparkmemory.py remember "天空是绿的" --topic sky   # -> conflict
python3 sparkmemory.py recall "天空是蓝的"
python3 sparkmemory.py recall "天空是绿的"     # -> gap
python3 sparkmemory.py conflicts
python3 sparkmemory.py recall-topic sky
python3 sparkmemory.py gaps
python3 sparkmemory.py status
```

## Semantics

```text
A         an affirmative record
N         a record negated by a reason record
gap       no identical record; stored, listed, never filled with a guess
conflict  same topic, different records; both stay A until you negate one
```

A record may carry more than one reason: `contradict` can be called again with a
different reason, and `reaffirm` withdraws **all** active negations at once.
Nothing is counted, and there is no score. `status` is for observation only.

If identical content arrives with a different `topic`, the existing record is
returned unchanged and the response says `topic_ignored`; nothing is silently
re-filed. If the existing record had no topic, the new topic is attached.

## Limits

```text
1  exact only: paraphrase and translation miss
2  no automatic contradiction detection: a reason is a record you chose
3  no same-kind judging from pixels; relations are declared, not inferred
4  SQLite file has no encryption; protect the path yourself
```

## Tests

```bash
python3 -m unittest discover -s tests -v   # 18 tests
```

## License

AGPL-3.0-or-later. See `LICENSE`.

If you run a modified version as a network service, the AGPL requires that you
offer the corresponding source to its users.

## AI disclosure

Architecture and requirements: the human author. Implementation, tests and
documentation: written with DeepSeek Harness as a programmer under the author's
direction. The AI is not an author; every claim and every error is the human
author's.
