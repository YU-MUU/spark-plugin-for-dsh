# Changelog

## 0.2.3 — 2026-12-07

- `remember` now closes a gap whose query is the same text (`resolved=1`)
- `gaps` and `status` only report unresolved gaps
- README version and gap semantics updated

## 0.2.2 — 2026-12-07

- MCP `remember` schema now declares `topic`
- identical content with a different topic returns `topic_ignored` instead of
  silently ignoring it; an empty topic on an existing record is filled
- MCP marks `refused` results as errors
- README documents multiple reasons and `reaffirm` withdrawing all of them
- README version line corrected

## 0.2.1 — 2026-12-07

- license changed from MIT to AGPL-3.0-or-later, with SPDX headers
- no functional change

## 0.2.0 — 2026-12-07

- optional `topic` on remember; same topic + different content records a
  conflict, without auto-negating either side
- `conflicts`, `recall_topic`, `resolve_conflict` tools
- CLI: `--topic`, `conflicts`, `recall-topic`
- four more tests (11 total)

## 0.1.0 — 2026-12-07

- first release: SQLite record store, exact recall, affirmative gaps,
  reversible negation with reason records, declared relations
- MCP stdio server with seven tools
- CLI for the same operations
- seven end-to-end tests, including an MCP handshake
