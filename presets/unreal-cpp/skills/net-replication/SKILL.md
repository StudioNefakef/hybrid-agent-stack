---
name: net-replication
description: Unreal Engine 5 C++ multiplayer replication, server authority, RPC validation, and NetDormancy optimization.
---

# Unreal Engine 5 C++: Network Replication & Authority

## 1. Trigger Conditions
Load this skill when modifying or debugging:
- `Source/**/Net/**`, `GameMode`, `GameState`, `PlayerController`, `PlayerState`, or `ActorComponent` replication code
- `GetLifetimeReplicatedProps`, `DOREPLIFETIME*`, `FFastArraySerializer`, or `UFUNCTION(Server|Client|NetMulticast)`
- Dedicated server desyncs, RPC drops, or replication bandwidth spikes

## 2. Invariants & Checklist
- [ ] **Server Authority**: Validate gameplay mutations (`HasAuthority()`) on the server; never trust client-submitted damage, inventory counts, or currency deltas.
- [ ] **RPC Validation & Rate Limits**: Mark `Server` RPCs with `WithValidation` and reject out-of-range inputs cleanly without crashing the server.
- [ ] **FastArray Over Large TArrays**: Use `FFastArraySerializer` for replicated inventory/slot arrays to send delta updates instead of full array snapshots.
- [ ] **Conditionals & Dormancy**: Use `COND_OwnerOnly` / `COND_InitialOnly` where appropriate and set `NetDormancy` (`DORM_DormantAll`) on static world containers until mutated.
- [ ] **Push Model**: Call `MARK_PROPERTY_DIRTY_FROM_NAME` when `bUsePushModel` is enabled so Iris/ReplicationGraph skips unchanged properties.

## 3. NotebookLM Query Pattern
Query your `<UE5_DOCS_NOTEBOOK>` alias before writing custom replication graphs or Iris filters:
1. `"What are the UE5 requirements for FFastArraySerializer callbacks and push-model dirty marking?"`
2. `"Which NetDormancy transitions wake an actor cleanly without dropping pending RepNotifies?"`

## 4. Local Ollama Triage Scope
Unreal Editor often occupies VRAM—pass `--cpu-fallback` when inspecting logs or diffs alongside the editor:

```bash
# Distill a noisy UnrealBuildTool or Dedicated Server log (<= 80 error/warning lines)
python tools/local_ollama_triage.py --model small --task log --input Saved/Logs/ProjectServer.log --cpu-fallback

# Audit a replication diff for missing HasAuthority() or WithValidation guards
git diff Source/ | python tools/local_ollama_triage.py --model coder --task diff --input - --cpu-fallback
```

## 5. Verification
- Compile the server and editor targets via UnrealBuildTool (`Development Editor` and `Development Server`).
- Run multiplayer PIE (`NetMode: Play As Client` with 2+ players or Dedicated Server) and verify `OnRep_*` triggers on clients.
