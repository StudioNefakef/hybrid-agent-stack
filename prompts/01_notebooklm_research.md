# Prompt 01: Deep Research for NotebookLM Knowledge Base

Use this parameterized prompt in a Deep Research tool (or web-enabled research assistant) to generate clean, high-signal technical reference documents before importing them into your NotebookLM notebook.

Replace `<PROJECT_TYPE>`, `<HARDWARE>`, `<STACK>`, `<TARGET_PLATFORM>`, and `<PRIORITY_TOPICS>` with your own project details.

---

## Copy-Paste Prompt

```text
You are preparing a dense, implementation-ready technical reference manual for a software engineering team building a <PROJECT_TYPE> project.

Project Context:
- Stack / Engine / Framework: <STACK>
- Target Hardware / Runtime Constraints: <HARDWARE>
- Target Platform(s): <TARGET_PLATFORM>
- Priority Subsystems / Topics: <PRIORITY_TOPICS>

Requirements:
1. Produce structured, self-contained Markdown sections separated by clear headings so each section can be stored as an independent NotebookLM source.
2. Focus strictly on verified architectural patterns, official API signatures, failure modes, memory/performance budgets, security invariants, and common pitfalls—avoid marketing fluff or beginner tutorials.
3. For every subsystem in <PRIORITY_TOPICS>, include:
   - Core invariants (rules that must never be violated)
   - Recommended data structures / APIs / lifecycle hooks
   - Common bugs or anti-patterns and exact fixes
   - Verification checklist (commands, tests, or profiling metrics)
4. Where hardware limits apply (<HARDWARE>), specify concrete numeric thresholds (e.g., VRAM/RAM ceilings, draw-call or query budgets, payload size limits, timeout bounds).
5. Cite official documentation sections, RFCs, or release versions inline so an engineer can audit every claim.
```

---

## Suggested Workflow

1. Run the prompt above once per major subsystem or once for your entire stack.
2. Save the output as Markdown files (e.g., `docs/ref_architecture.md`, `docs/ref_performance.md`).
3. Upload those files into a dedicated NotebookLM notebook, then run [prompts/02_notebooklm_synthesis.md](02_notebooklm_synthesis.md) inside NotebookLM to generate your lean `RULES.md` and modular `SKILL.md` files.
