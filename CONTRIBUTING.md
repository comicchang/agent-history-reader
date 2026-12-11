# Contributing

## Adding support for a new agent

1. Add `references/adapters/<agent>.md` following the existing adapter shape:
   storage layout → authority priority → minimal read-only recipes → red lines.
2. Add one row to the routing table in `SKILL.md` (§1) and one entry to the
   probe table (§3).
3. State the evidence level honestly in the adapter header: measured on a real
   host (name the format version) or upstream-protocol only / unverified.
4. Do not create a separate top-level `*-history-reader` skill.

## Before submitting

```bash
python3 scripts/check.py   # adapter refs, fence compilation, secret/private-path guardrail
```

CI runs the same check plus `.gitignore` self-containment assertions.

## Rules for examples

- Use synthetic paths/usernames only (e.g. `home-alice-src-project`). Real
  usernames, home paths (including slugified forms), private IPs, or hostnames
  will fail the guardrail.
- Recipes must be read-only: SQLite via `?mode=ro` + `uri=True`, tolerant
  line-by-line JSONL parsing, index hits treated as candidates only.
