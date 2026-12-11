## What changed

## Evidence level

- [ ] Measured on a real host (name agent + format version):
- [ ] Upstream-protocol only, marked unverified in the adapter header:

## Checks

- [ ] `python3 scripts/check.py` passes
- [ ] No real usernames, home paths (incl. slugified), private IPs, hostnames, or secrets in examples
- [ ] Recipes remain read-only (`mode=ro`, tolerant parsing, candidates verified against authoritative stores)
