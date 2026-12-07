# Security

## Reporting

Open a private security advisory on the GitHub repository. Do not open a public
issue for a vulnerability.

## What this tool does with your data

- reads only the files you pass to `index`;
- writes snapshots and an index under `.sparkguard/` in the current directory;
- `fetch` sends one GET to the URL you name, follows HTTP redirects (the final
  URL is recorded), and stores the bytes locally;
- no telemetry, no uploads, no other network calls.

## What it cannot protect you from

```text
1  evidence that is itself wrong or malicious: the gate checks support,
   not truth
2  instructions embedded in fetched pages: they are data, never commands
3  a model that skips index/gate: the skill is advice, not an output hook
4  large or hostile pages: fetch caps bytes but does not sanitise content
```

## Recommended practice

- keep `.sparkguard/` out of version control (it is gitignored);
- re-index after files change and re-fetch after pages change;
- treat every fetched page as untrusted input.
