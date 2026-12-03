---
name: api-backend
description: Node/TypeScript/Python backend API endpoints, schema validation, database migrations, and structured error handling.
---

# Web Full-Stack: API & Backend Engineering

## 1. Trigger Conditions
Load this skill when editing or reviewing:
- HTTP/REST/GraphQL routes, controllers, middleware, or auth guards
- Request/response schemas (Zod, Pydantic, OpenAPI, JSON Schema)
- ORM models, SQL migrations, or backend integration tests

## 2. Invariants & Checklist
- [ ] **Validate at Boundaries**: Parse and validate all external payloads, query params, and env vars at entry boundaries before business logic runs.
- [ ] **Parameterized Queries Only**: Never concatenate user input into raw SQL or shell commands.
- [ ] **Consistent Error Envelopes**: Return structured JSON errors with explicit HTTP status codes (`400`, `401`, `403`, `404`, `422`, `500`) without leaking stack traces or secrets.
- [ ] **Idempotent & Reversible Migrations**: Keep schema changes backward-compatible when deploying zero-downtime rollouts.
- [ ] **Auth & Ownership Checks**: Enforce both authentication and resource-level authorization on every protected route.

## 3. NotebookLM Query Pattern
Query your `<BACKEND_DOCS_NOTEBOOK>` alias for framework contracts and migration rules:
1. `"What are the project's API error envelope schema and auth middleware conventions?"`
2. `"What database migration and transaction isolation rules apply to multi-step writes?"`

## 4. Local Ollama Triage Scope
```bash
# Summarize failing test runner or server logs
python tools/local_ollama_triage.py --model small --task log --input test_output.log

# Pre-review a backend PR diff before final cloud verification
git diff src/api/ | python tools/local_ollama_triage.py --model coder --task diff --input -

# Normalize or validate a sample JSON payload
python tools/local_ollama_triage.py --model small --task json --input fixtures/sample_payload.json --prompt "Check required fields"
```

## 5. Verification
- Run typechecks/linting (`tsc --noEmit`, `ruff`, or `eslint`) and the API unit/integration test suite.
- Verify no secrets or `.env` values appear in logs or committed diffs.
