# Changelog

## Unreleased

- Initial public release of the unified multi-agent history-reading skill:
  routing `SKILL.md`, 8 adapter files covering 9 agents (OMP, OpenCode,
  Gemini CLI, Antigravity GUI, agy, Alma, DSH, Claude Code, Codex),
  `common-anti-patterns.md`, and the `scripts/check.py` guardrail.
- Hardened after a 3-model (GPT Sol / GLM / DeepSeek) adversarial review:
  de-identified example paths, corrected DSH/Gemini contracts, HANDOFF
  authority downgrade, credential masking when quoting transcripts.
