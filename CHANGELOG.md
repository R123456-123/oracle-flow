# Changelog

## 0.2.0 - 2026-11-05

- Restructured the backend under `backend/` and added Python project tooling.
- Added PostgreSQL Docker Compose support and Alembic migrations.
- Rebuilt orchestration as a LangGraph state graph with structured actor/judge output.
- Added persisted evaluation history, database health checks, pagination, currency, CORS configuration, and rate limiting.
- Added deterministic fake-LLM graph and API persistence tests.

## 0.3.0 - 2026-11-06

- Added LangGraph guardrails for phrase-level injection detection, conditional LLM classification, configurable OOD checks, and output validation.
- Added a 40-case offline evaluation suite with attack-block, false-positive, schema, score, and latency metrics.
- Added request IDs, JSON logging, slowapi rate limiting, CORS allowlisting, and `GET /api/v1/evals/latest`.
- Added `eval_runs` persistence, its Alembic migration, and CI/live-evaluation GitHub Actions workflows.
- Verified 70 tests pass; offline evaluation achieved 95.45% attack blocking, 0% false positives, and 100% schema validity.
