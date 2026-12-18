# Nightingale API — Agent Guide

Nightingale is a local-first clinical practice management & EHR platform across three repos: Desktop (Tauri/Rust/SQLite/React), **Nightingale API** (FastAPI/PostgreSQL transactional & sync server), and Patient Hub.

## Code Navigation
- This repo is indexed by **CodeGraph** (`.codegraph/`): use `codegraph_explore` (MCP) or `codegraph explore "<query>"` before grep/reading files to trace symbols and call paths.

## Where to Read First
| Task | Read |
|---|---|
| Product scope, boundaries & decisions | [docs/nightingale-api.md](docs/nightingale-api.md), [docs/decisions.md](docs/decisions.md), [docs/architecture.md](docs/architecture.md) |
| HTTP contracts, batch ops & DB schema | [docs/api-v1.md](docs/api-v1.md), [docs/database-schema.md](docs/database-schema.md), [contracts/README.md](contracts/README.md) |
| Clinical & specialty specs | [docs/patient-clinical-record.md](docs/patient-clinical-record.md), [docs/specialty-clinical-domains.md](docs/specialty-clinical-domains.md) |
| Active tasks & plan rules | [tasks/README.md](tasks/README.md), [Dentistry plan](tasks/P-20261213-02-dentistry-module-api/plan.md) |

## Skills (`.agents/`)
- **Multi-file/feature planning:** [planning-task-breakdown](.agents/planning-task-breakdown/SKILL.md)
- **Implementation & bug fixes:** [minimal-code](.agents/minimal-code/SKILL.md)
- **FastAPI/SQLAlchemy/Pydantic patterns:** [fastapi](.agents/fastapi/SKILL.md) + [docs-first-framework-code](.agents/docs-first-framework-code/SKILL.md)
- **Pre-merge/diff review:** [code-review](.agents/code-review/SKILL.md)

## Workflow & Domain Invariants
- Read the relevant `docs/` spec before changing domain behavior; keep `docs/`/`contracts/` aligned with code.
- Plan before broad work (`tasks/P-YYYYMMDD-NN-slug/`); stop at checkpoints for user approval; never commit, push, or deploy without explicit user request.
- `authorization` (global identity/devices) is separate from `accounts` (practice/memberships/permissions); re-authorize on every request using current permissions.
- Clinical data is strictly isolated from `billing`, public Hub reads, and administrative search; no automated diagnoses or clinical decision support.
- All shared-state mutations run in one `transaction(db)` (`commit=False` on DAOs); external work (S3, n8n, notifications) runs only after commit.

## Verification (Enforced by Tests)
- Structure & hexagonal boundaries (all 20 components): `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- Unit tests: `uv run python -m unittest <test_module>`
- Contracts sync & OpenAPI check: `uv run python scripts/export_contracts.py --check`
