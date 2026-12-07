# Changelog

## 0.6.2 — 2026-12-07

- license changed from MIT to AGPL-3.0-or-later, with SPDX headers
- no functional change

## 0.6.1 — 2026-12-07

- fix: a line that is only a quoted span (`「…」[E#]`) no longer leaves the
  quote brackets in the fragment check; it now passes when the quote matches
- two tests for quote-only lines (pass and reject)
- version consistency test still guards VERSION/README/`--version`

## 0.6.0 — 2026-12-06

- fence delimiter lines are not claims; fenced content is checked by default,
  `--allow-code` skips it explicitly
- `--strict` kept as a deprecated alias, so old scripts keep working
- add `--version`
- remove dead `_unused_split`
- SECURITY: state that fetch follows HTTP redirects
- README: Python 3.9 and older unsupported; fenced-code policy
- add `scripts/release.sh` and `SHA256SUMS` for release artefacts

## 0.5.0 — 2026-12-06

Open-source release.

- add LICENSE (MIT) and SPDX headers
- single version source: `VERSION`, `sg.py.__version__`, README release line,
  enforced by a test
- add `tests/` (15 end-to-end tests, stdlib only, loopback HTTP for fetch)
- add CI for Ubuntu, Windows, macOS on Python 3.10 and 3.12
- add SECURITY.md, `.gitignore`, `Makefile`
- README: state side effects (outbound GET, local `.sparkguard/`), privacy,
  exit codes, repository layout

## 0.4.0 — 2026-12-06

Second audit pass.

- one single snapshot must support the whole line (no E1+E2 stitching)
- quotes need at least two tokens or two Han characters
- punctuation and spaces are tokens (Chinese boundary is no longer ignored)
- `gate` exits 1 whenever anything is blocked, including with `--json`;
  `--soft` is opt-in
- code fences are scanned as claims
- SKILL.md calls `sg.py` by the skill base directory, not a hard-coded home

## 0.3.0 — 2026-12-06

First audit pass.

- snapshot sha256 rechecked on every gate; edits block their citations
- stable evidence ids: index appends and reuses ids; `--reset` rebuilds
- UTC RFC 3339 timestamps
- `--json` for index/fetch/gate; gzip and `<meta charset>` handled on fetch

## 0.2.0 — 2026-12-06

- `fetch` records web pages as evidence (URL, time, raw sha, text)

## 0.1.0 — 2026-12-06

- initial skill: file evidence, `[E#]` citations, extractive/quote gate
