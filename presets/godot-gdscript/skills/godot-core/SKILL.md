---
name: godot-core
description: Godot 4.x GDScript architecture, static typing, signal decoupling, scene tree lifecycle, and headless export checks.
---

# Godot 4.x GDScript Core Architecture

## 1. Trigger Conditions
Load this skill when working on:
- `*.gd`, `*.tscn`, `*.tres`, or `project.godot`
- Node lifecycle (`_ready`, `_process`, `_physics_process`), signal buses, or `Resource` data definitions
- Scene instantiation, collision layers, or headless export/test runs

## 2. Invariants & Checklist
- [ ] **Static Typing Everywhere**: Type variables, parameters, and return types (`var speed: float = 10.0`, `func apply_damage(amount: int) -> void:`) to catch errors at parse time.
- [ ] **Signal Up, Call Down**: Child nodes emit typed signals upward; parent nodes call child methods or set `@export` dependencies downward without fragile `get_node("../../...")` paths.
- [ ] **Physics Separation**: Keep movement, raycasts, and `move_and_slide()` strictly inside `_physics_process(delta)`—never in `_process(delta)`.
- [ ] **Typed Resource Schemas**: Store shared item, enemy, or level stats in custom `class_name` `Resource` scripts rather than untyped dictionaries.
- [ ] **Safe Node Teardown**: Check `is_instance_valid(node)` before using cached references across async `await` boundaries.

## 3. NotebookLM Query Pattern
Query your `<GODOT4_DOCS_NOTEBOOK>` alias for Godot 4 API specifics:
1. `"What are the Godot 4.x differences for CharacterBody2D/3D move_and_slide() and typed signals?"`
2. `"What headless CLI flags validate GDScript parsing and run GUT/GdUnit4 tests in CI?"`

## 4. Local Ollama Triage Scope
```bash
# Distill Godot headless console errors or parser warnings
python tools/local_ollama_triage.py --model small --task log --input godot_headless.log --cpu-fallback

# Refactor an isolated GDScript helper under 250 lines
python tools/local_ollama_triage.py --model coder --task refactor --input scripts/player_controller.gd --prompt "Add strict static type hints"
```

## 5. Verification
- Run `godot --headless --quit --path .` to verify clean script parsing and zero resource-load errors.
- Run your project's test suite (e.g., GUT or GdUnit4 headless runner) and inspect export templates before shipping.
