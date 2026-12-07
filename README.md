# spark-plugin-for-dsh

Three plugins for DeepSeek Harness, built on one rule: **a claim exists only if
a record supports it; an unsupported claim is a gap, not a guess.**

| component | what it does | interface | version | license |
|---|---|---|---|---|
| `sparkguard/` | gates an answer before you send it | Harness skill (`SKILL.md` + CLI) | 0.6.2 | AGPL-3.0-or-later |
| `sparkmemory/` | exact-record memory for agents | MCP stdio server | 0.2.3 | AGPL-3.0-or-later |
| `sparkledger/` | long-lived claims, each attached to evidence | CLI + static HTML report | 0.2.3 | AGPL-3.0-or-later |

Bundle version: **0.1.0** (first packaging of the three together).

## Install

### 1. SparkGuard as a Harness skill

Copy or symlink `sparkguard/` into a skill root so that `SKILL.md` lands at the
expected place:

```text
Linux/macOS   ~/.dsh/skills/sparkguard/      (symlink is fine)
Windows       %USERPROFILE%\.dsh\skills\sparkguard\
```

```bash
ln -s /path/to/spark-plugin-for-dsh/sparkguard ~/.dsh/skills/sparkguard
```

The Harness watches the root; the skill appears in the catalog without a restart.

### 2. SparkMemory as an MCP server

Register a stdio MCP server:

```json
{
  "command": "python3",
  "args": ["/absolute/path/to/spark-plugin-for-dsh/sparkmemory/sparkmemory.py"]
}
```

Tools: `remember`, `recall`, `recall_topic`, `contradict`, `reaffirm`,
`declare_relation`, `conflicts`, `resolve_conflict`, `gaps`, `status`.

### 3. SparkLedger as a CLI

```bash
python3 sparkledger/sparkledger.py add-evidence notes.md
python3 sparkledger/sparkledger.py add-claim "Alpha beta is the default. [E1]"
python3 sparkledger/sparkledger.py report ledger.html
```

## Quick starts

```bash
# SparkGuard: index, then gate a draft
python3 sparkguard/sg.py index docs/ paper.md
python3 sparkguard/sg.py gate draft.md              # exit 1 = do not send

# SparkMemory: remember, recall exactly, see gaps
python3 sparkmemory/sparkmemory.py --db /tmp/mem.sqlite3 remember "天空是蓝的" --topic sky
python3 sparkmemory/sparkmemory.py --db /tmp/mem.sqlite3 recall "天空是蓝的"
python3 sparkmemory/sparkmemory.py --db /tmp/mem.sqlite3 gaps

# SparkLedger: evidence, claim, check, report
python3 sparkledger/sparkledger.py --db /tmp/led.sqlite3 add-evidence notes.md
python3 sparkledger/sparkledger.py --db /tmp/led.sqlite3 add-claim "Alpha beta is the default. [E1]"
python3 sparkledger/sparkledger.py --db /tmp/led.sqlite3 report /tmp/led.html
```

All three are Python 3.10+, standard library only.

## The shared doctrine

```text
1  match is byte-exact; nothing is "similar enough"
2  a miss is an affirmative gap, stored and listed
3  a negation needs a reason; it is reversible
4  one value rule: closing a gap +2, a contradiction −1, nothing else
5  no thresholds, no confidence, no accumulating score deciding anything
```

The three tools apply it at different time scales:

```text
SparkGuard   one answer, before it is sent
SparkMemory  what it has seen, across conversations
SparkLedger  what it believes, across documents and weeks
```

## Tests

```bash
make test      # runs all three suites
```

```text
sparkguard   21 tests
sparkmemory  18 tests
sparkledger  18 tests
```

CI runs the same suites on Ubuntu, Windows and macOS for Python 3.10 and 3.12.

## Repository layout

```text
spark-plugin-for-dsh/
    sparkguard/     SKILL.md, sg.py, tests, examples, README, LICENSE (AGPL)
    sparkmemory/    sparkmemory.py, tests, README, LICENSE (AGPL)
    sparkledger/    sparkledger.py, tests, README, LICENSE (AGPL)
    README.md
    LICENSES.md     the AGPL notice for the whole bundle
    CHANGELOG.md    bundle changes and component releases
    Makefile
    .github/workflows/ci.yml
```

## License

AGPL-3.0-or-later for the whole bundle.

```text
sparkguard/    AGPL-3.0-or-later
sparkmemory/   AGPL-3.0-or-later
sparkledger/   AGPL-3.0-or-later
```

See `LICENSES.md` and each component's `LICENSE`. If you modify any part and
offer it as a network service, the AGPL requires you to provide the
corresponding source to that service's users.

## AI disclosure

Architecture, rules and requirements: the human author. Implementation, tests,
CI and documentation: written with DeepSeek Harness as a programmer under the
author's direction. The AI is not an author; every claim and every error is the
human author's.
