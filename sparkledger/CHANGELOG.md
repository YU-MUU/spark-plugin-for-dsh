# Changelog

## 0.2.3 — 2026-12-07

- fix URL evidence on Windows: detect the scheme before building a Path
- gzip decompression is capped with `decompressobj(..., max_length)` so a bomb
  cannot expand past 5 MB
- README documents the `add-claim` exit code change and `--allow-gap`
- add URL evidence tests: redirect, gzip, `<meta charset>`
- a line that is only a quoted span no longer leaves the quote brackets in the
  fragment check

## 0.2.2 — 2026-12-07

- `remove-evidence` now clears the stored text and keeps only id + sha as a
  tombstone (the README said this; the code did not)
- `status` splits evidence into active and removed
- `add-claim` exits 1 on a gap; `--allow-gap` restores exit 0
- URL evidence: User-Agent, gzip, 5 MB cap, header/meta charset, final URL
- README version line and test count corrected

## 0.2.1 — 2026-12-07

- license changed from MIT to AGPL-3.0-or-later, with SPDX headers
- no functional change

## 0.2.0 — 2026-12-07

- `impact` lists the claims that cite an evidence item
- `remove-evidence` turns those claims into gaps with a reason, keeps a
  tombstone (id + hash), and rechecks the whole ledger
- re-adding removed content creates a new evidence id
- four more tests (12 total)

## 0.1.0 — 2026-12-07

- first release: evidence store with sha256, claims with citations, gaps with
  reasons, re-check, static HTML report
- file and URL evidence
- eight end-to-end tests
