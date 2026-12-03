---
name: qa-shipping
description: Unreal Engine 5 C++ cook auditing, packaging, shipping build checks, and crash-log triage.
---

# Unreal Engine 5 C++: Cook, Packaging & Shipping QA

## 1. Trigger Conditions
Load this skill when:
- Running `RunUAT.bat BuildCookRun`, packaging `Shipping` / `Test` builds, or auditing `Saved/Cooked` size
- Diagnosing cook warnings, missing assets, redirector chains, or `ensure` / `check` crashes
- Preparing release or demo builds

## 2. Invariants & Checklist
- [ ] **Zero Shipping-Only Breaks**: Wrap debug commands, cheats, and verbose telemetry in `#if !UE_BUILD_SHIPPING` so shipping compiles cleanly.
- [ ] **Cooked Content Hygiene**: Verify `DirectoriesToAlwaysCook` and Asset Manager primary asset rules exclude editor-only test maps and scratch assets.
- [ ] **Fix Redirectors**: Resolve dangling asset redirectors before packaging to avoid missing reference warnings at runtime.
- [ ] **Shader & PSO Stability**: Confirm PSO cache / shader compilation succeeds for the target RHI without hitching on first load.
- [ ] **Clean Exit Codes**: Never ignore `RunUAT` warnings that indicate missing hard references or circular blueprint dependencies.

## 3. NotebookLM Query Pattern
Query your `<UE5_DOCS_NOTEBOOK>` alias when tuning cook/packaging configs:
1. `"Which DefaultGame.ini and AssetManager settings prevent unused assets from bloating a packaged build?"`
2. `"How should PSO precaching and Shipping build crash symbolication be configured?"`

## 4. Local Ollama Triage Scope
```bash
# Filter multi-megabyte Cook/UAT logs down to root errors and warnings
python tools/local_ollama_triage.py --model small --task log --input Saved/Logs/Cook.log --cpu-fallback

# Summarize packaging configuration diffs
git diff Config/ | python tools/local_ollama_triage.py --model small --task diff --input - --cpu-fallback
```

## 5. Verification
- Run headless cook/package validation via `RunUAT` and confirm exit code `0`.
- Smoke-test the packaged executable outside the editor (boot, load main map, exit cleanly).
