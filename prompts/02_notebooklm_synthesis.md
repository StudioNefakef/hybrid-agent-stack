# Prompt 02: Synthesize `RULES.md` + Modular `SKILL.md` Files from NotebookLM

Paste this prompt into **NotebookLM Chat** after uploading your project's architecture docs, API specs, and reference guides. It splits your knowledge into a tiny always-loaded constitution (`RULES.md` <= 100 lines) and modular domain skills (`SKILL.md`) loaded only when relevant.

---

## Copy-Paste Prompt

```text
Using ONLY the sources currently loaded in this notebook, produce two outputs for an AI coding agent operating in a 3-tier hybrid stack (NotebookLM MCP + Local Ollama Triage + Cloud Coding Agent):

### Output 1: Lean `RULES.md` (STRICTLY <= 100 lines)
- Include only global, non-negotiable engineering invariants that apply across the entire repository.
- Include the 3-tier token routing policy:
  1. Static reference facts -> query NotebookLM MCP (`notebook_query` / `source_describe`).
  2. Noisy logs, diffs, JSON transforms, single-file summaries -> run `tools/local_ollama_triage.py` (`keep_alive=0`, `--cpu-fallback` if GPU busy).
  3. Multi-file architecture and final code edits -> Cloud Coding Agent.
- Include a compact **Skill Routing Table** mapping domain keywords/file paths to the modular `SKILL.md` files below.
- Do NOT embed long code blocks, tutorial prose, or subsystem details that belong in a skill.

### Output 2: Modular `SKILL.md` Drafts (3 to 6 focused skills)
Group the remaining domain knowledge from these sources into focused skills (for example: networking/API, persistence/data, build/CI/QA, rendering/UI, performance).
For EACH skill, output a complete `SKILL.md` using this structure:
1. YAML frontmatter with `name` (kebab-case) and `description` (concise trigger summary).
2. **Trigger Conditions**: exact file paths, symbols, or user request patterns that load this skill.
3. **Invariants & Checklist**: 5-10 concrete, testable rules grounded in the notebook sources.
4. **NotebookLM Query Pattern**: 2-3 targeted questions to ask this notebook when deeper detail is needed.
5. **Local Ollama Triage Scope**: which tasks (`log`, `diff`, `json`, `summary`, `refactor`) should be routed through `tools/local_ollama_triage.py` before escalating to the cloud agent.
6. **Verification**: exact build, test, or lint commands to prove a change works.

Keep every citation faithful to the uploaded sources. If a source leaves a threshold unspecified, explicitly mark it as `[UNSPECIFIED IN SOURCES]`.
```
