# Security Policy

## Reporting a vulnerability

Please report suspected vulnerabilities privately via GitHub Security Advisories
(Repository → Security → Advisories → Report a vulnerability), not in public issues.

This repository contains documentation and read-only query recipes only — no
executable that touches live session stores. Reports about credential leakage in
recipes, guardrail bypasses, or unsafe example commands are especially welcome.

## Scope notes

- Never paste real session content, tokens, cookies, or private paths into an
  issue. Synthetic fixtures only.
- The skill contract forbids writing to any agent's session store; any recipe
  that would mutate a store is a security bug — report it as above.
