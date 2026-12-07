# Spark Ledger

**Version 0.2.3** — long-lived claims, each one attached to evidence.

A claim is admitted only if one recorded evidence item supports the whole line.
Unsupported claims do not disappear: they stay in the ledger as **gaps**, with
the reason. Evidence is hashed and rechecked; if it was edited after recording,
every claim that cites it is blocked.

## Why

Notes and wikis mix three things: what you observed, what you inferred, and what
you wish were true. Spark Ledger keeps claims as claims: each line must cite the
evidence item it came from, and a line that cannot be supported is kept as a gap
rather than quietly believed.

## Install

Python 3.10+, standard library only.

```bash
git clone https://github.com/YU-MUU/SparkLedger
cd SparkLedger
python3 sparkledger.py --version
```

Data lives in `~/.spark/ledger.sqlite3` unless `--db` is given.

## Commands

```bash
python3 sparkledger.py add-evidence notes.md
python3 sparkledger.py add-evidence https://example.com/page
python3 sparkledger.py add-claim "Alpha beta is the default. [E1]"   # gap -> exit 1
python3 sparkledger.py check          # re-verify every claim
python3 sparkledger.py impact E1      # which claims cite E1
python3 sparkledger.py remove-evidence E1   # tombstone; citing claims become gaps
python3 sparkledger.py gaps           # claims without support
python3 sparkledger.py report out.html
```

`add-claim` exits 1 when the line is a gap (CI-friendly); `--allow-gap` restores
exit 0. It runs the same rule as SparkGuard:

```text
1  one single cited evidence item must support the whole line
2  「…」 quotes must appear verbatim there (>= 2 tokens or 2 Han chars)
3  text outside quotes must be a contiguous token run in that item
4  punctuation and spaces are tokens: 删除旧文件 != 删除，旧文件
5  no cross-item stitching: E1's clause + E2's clause is not a record
```

A claim that fails is stored with `status=gap` and the concrete reason. It is not
deleted.

## Evidence

```text
files   stored as text, sha256 recorded
URLs    fetched once with a UA and gzip support, decompressed cap 5 MB
        redirects followed; the final URL is recorded as the source
        charset from the response header, then <meta charset>, then utf-8
        HTML stripped, stored as text
```

Evidence is immutable in spirit: editing the stored text makes `check` mark every
citing claim as a gap (`content sha256 mismatch`). Re-record changed sources as
new evidence.

## Report

`report out.html` writes a static page: claims with status and reason, evidence
with source and hash prefix. No JavaScript, no network.

## Limits

```text
1  support != truth: wrong evidence yields a supported wrong claim
2  paraphrase usually fails; extractive text or verbatim quotes pass
3  images, audio, scanned PDFs are not indexed
4  URL fetch does not run JavaScript and does not sanitise content
5  removed evidence keeps its id and hash as a tombstone; its text is gone
6  SQLite file has no encryption; protect the path yourself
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
