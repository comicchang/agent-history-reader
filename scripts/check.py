#!/usr/bin/env python3
"""Guardrail: adapter refs resolve, all python fences compile, no secrets/private paths, no credential/session files tracked."""
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FAIL = []

skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
for ref in sorted(set(re.findall(r"references/adapters/([a-z0-9-]+\.md)", skill))):
    if not (ROOT / "references/adapters" / ref).exists():
        FAIL.append(f"missing adapter: {ref}")

# compile every python fence in SKILL + adapters (syntax only; claim no more)
n_blocks = 0
for md in [ROOT / "SKILL.md", *sorted((ROOT / "references/adapters").glob("*.md"))]:
    for probe in re.findall(r"```python\n(.*?)```", md.read_text(encoding="utf-8"), re.S):
        n_blocks += 1
        try:
            compile(probe, f"{md.name}#fence{n_blocks}", "exec")
        except SyntaxError as e:
            FAIL.append(f"syntax error in {md.relative_to(ROOT)}: {e}")

SENSITIVE = [
    re.compile(r"/Users/[A-Za-z0-9_-]+"),
    re.compile(r"(?<![A-Za-z0-9])(?:Users|home)-[A-Za-z][A-Za-z0-9_-]+"),  # slug forms: -Users-alice-... / -home-alice-...
    re.compile(r"(?<![\d.])(?:10\.\d{1,3}\.\d{1,3}\.\d{1,3}|192\.168\.\d{1,3}\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3}|169\.254\.\d{1,3}\.\d{1,3}|100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.\d{1,3}\.\d{1,3})(?![\d.])"),
    re.compile(r"BEGIN [A-Z ]*PRIVATE KEY"),
    re.compile(r"(?:api[_-]?key|secret|token)\s*[:=]\s*['\"][A-Za-z0-9_-]{16,}['\"]", re.I),
]
# regression samples for the patterns above (synthetic, must match)
for sample in ["/Users/alice/proj", "/Users/alice", "-Users-bob-src-x", "-home-carol-src-x", "192.168.1.2", "172.16.0.1", "172.31.255.254", "10.0.0.1"]:
    if not any(p.search(sample) for p in SENSITIVE):
        FAIL.append(f"sensitive pattern miss (regression): {sample}")
# negative samples: public IPs containing private-looking substrings must not match
for sample in ["110.1.2.3", "210.1.2.3", "192.169.1.1"]:
    if any(p.search(sample) for p in SENSITIVE):
        FAIL.append(f"sensitive pattern false positive (regression): {sample}")

SCAN_SUFFIXES = {".md", ".py", ".yml", ".yaml", ".txt", ".json", ".sh", ".toml", ""}
FORBIDDEN_SUFFIXES = {".db", ".sqlite", ".sqlite3", ".jsonl", ".zst", ".zstd", ".tar", ".gz", ".pb", ".pbtxt"}
FORBIDDEN_NAMES = {"auth.json", "oauth_creds.json", "google_accounts.json", "antigravity-oauth-token"}
tracked = [p for p in subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, text=True).stdout.split("\0") if p]
if not tracked:  # fallback when run outside a repo checkout
    tracked = [str(p.relative_to(ROOT)) for p in ROOT.rglob("*") if p.is_file() and ".git" not in p.parts]
for rel in tracked:
    if rel == "scripts/check.py":
        continue  # pattern literals + regression samples live here by design
    p = ROOT / rel
    name = Path(rel).name
    if name in FORBIDDEN_NAMES or (name.startswith(".env") and name != ".env.example") or Path(rel).suffix in FORBIDDEN_SUFFIXES:
        FAIL.append(f"forbidden tracked file: {rel}")
        continue
    if p.suffix in SCAN_SUFFIXES and p.is_file():
        text = p.read_text(encoding="utf-8", errors="ignore")
        for pat in SENSITIVE:
            for m in pat.finditer(text):
                if m.group(0) in {"/Users/alice", "home-alice-src-project", "home-alice-src-project--", "Users-alice-src-project"}:  # exact synthetic placeholders in docs
                    continue
                FAIL.append(f"sensitive pattern in {rel}: {pat.pattern} ({m.group(0)[:40]})")
                break

if FAIL:
    print("\n".join(FAIL))
    sys.exit(1)
print(f"check OK: {n_blocks} python blocks compile, adapters resolve, no sensitive patterns, no forbidden files · guardrail on duty — no session was written")
