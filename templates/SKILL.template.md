---
name: example-domain-skill
description: Progressive-disclosure skill template for domain-specific invariants, NotebookLM queries, and local Ollama triage.
---

# Domain Skill: `<SKILL_TITLE>`

## 1. Trigger Conditions
Load this skill when the task involves any of the following:
- File paths matching `<PATH_PATTERN_1>` or `<PATH_PATTERN_2>`
- Symbols, modules, or subsystems related to `<SUBSYSTEM_NAME>`
- Build, runtime, or test failures inside `<DOMAIN_AREA>`

Do **not** load this skill for unrelated UI copy edits or general repository housekeeping.

## 2. Invariants & Checklist
- [ ] **Invariant 1**: `<CORE_CORRECTNESS_OR_SECURITY_RULE>`
- [ ] **Invariant 2**: `<PERFORMANCE_OR_MEMORY_BUDGET_RULE>`
- [ ] **Invariant 3**: `<BOUNDARY_VALIDATION_OR_ERROR_HANDLING_RULE>`
- [ ] **Invariant 4**: `<CONCURRENCY_OR_STATE_OWNERSHIP_RULE>`
- [ ] **Invariant 5**: Keep functions focused, avoid duplicating existing helpers, and preserve unrelated comments.

## 3. NotebookLM Query Pattern
Query notebook `<NOTEBOOK_ALIAS>` (ID configured in local MCP config) before guessing domain specs:
1. `"What are the exact API invariants and failure modes for <SUBSYSTEM_NAME>?"`
2. `"What numeric memory, latency, or payload limits apply to <DOMAIN_AREA>?"`

> If NotebookLM MCP returns an auth error, run `refresh_auth` once; if still unavailable, proceed using local repository files and note the gap.

## 4. Local Ollama Triage Scope
Pre-filter noisy context locally before bringing it into the cloud agent context:

```bash
# Summarize a noisy build or test log (auto-filtered to <= 80 error/warning lines)
python tools/local_ollama_triage.py --model small --task log --input <LOG_PATH>

# Review a staged diff for rule violations (CPU-safe fallback if GPU editor is running)
git diff | python tools/local_ollama_triage.py --model coder --task diff --input - --cpu-fallback

# Isolated single-file refactor (trimmed/warned above 250 lines)
python tools/local_ollama_triage.py --model coder --task refactor --input <FILE_PATH> --prompt "<SHORT_INSTRUCTION>"
```

If `local_ollama_triage.py` exits `2` (`gpu_busy`) or `3` (`ram_insufficient`), defer cleanly to the cloud agent without retrying in a loop.

## 5. Verification
Run the domain verification commands after every change:
- `<BUILD_OR_TYPECHECK_COMMAND>`
- `<UNIT_OR_INTEGRATION_TEST_COMMAND>`
