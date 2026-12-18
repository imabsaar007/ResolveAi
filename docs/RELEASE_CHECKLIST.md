# v1.0 release checklist

Run in a disposable clone with synthetic data. Python 3.12, Node 22+, optional Docker Engine + Compose V2. No paid APIs.

## Fast developer gates
From repo root with the API virtual environment activated:
```bash
pip install -r apps/api/requirements-dev.txt -c apps/api/constraints.txt
cd apps/api
python -m pytest -q
python -m app.evaluations.runner --mode fixture --output ../../fixture-report-local.json --min-pass-rate 1
cd ../web
npm ci --no-audit --no-fund
npm run typecheck
npm run build
cd ../..
```
PostgreSQL tests are skipped unless the explicit URL is supplied. For a disposable local PostgreSQL DB named `resolveai_test_ci`, create it and provide its own credentials:
```bash
cd apps/api
RESOLVEAI_TEST_POSTGRES_URL=postgresql+psycopg://resolveai:TEST_PASSWORD@127.0.0.1:5432/resolveai_test_ci python -m pytest -q tests/integration/test_postgres.py
```
Tests create and drop only random schemas in the named test database. Never supply a live DB. PowerShell: assign `$env:RESOLVEAI_TEST_POSTGRES_URL` then run pytest.

## Full service integration (requires Docker, no Ollama weights)
Do this only in a **fresh disposable clone**, with the normal application stopped so 3000/8000 are free and with the test-only .env copied from .env.example. Do not copy real credentials. The isolated project name is essential. Actual PostgreSQL, RabbitMQ/Celery, Valkey, Qdrant and Next.js are exercised; the private Ollama HTTP fixture returns deterministic classification and embeddings.
```bash
cp .env.example .env
docker compose -p resolveai-ci -f docker-compose.yml -f docker-compose.test.yml up -d --build --wait
python scripts/release_smoke.py --confirm-synthetic --expect-task-mode celery
python scripts/load_readonly.py --confirm-synthetic --clients 8 --requests 120 --output service-load-report.json
docker compose -p resolveai-ci -f docker-compose.yml -f docker-compose.test.yml logs --no-color
docker compose -p resolveai-ci -f docker-compose.yml -f docker-compose.test.yml down -v
```
PowerShell: replace cp with Copy-Item. The final command deletes **only the isolated synthetic test project's volumes**. The smoke mutates one simulated refund, creates a ticket, and modifies synthetic docs. It needs a fresh test DB on repeat. Load driver is read-only apart from login; restricted to loopback and 1–16 clients, 5–1000 requests; it measures HTTP latency including proxy/DB, not LLM inference.

## No-Docker browser / HTTP replay

Start disposable fixture from repo root with API venv active: `python scripts/run_release_fixture.py`. Build web then serve `cd apps/web && npm run start`. In another terminal, activate API venv and run `pip install playwright && playwright install chromium`.
```bash
python scripts/smoke_approval_ui.py
EVAL_REPORT=datasets/evaluation/fixture-report.json python scripts/smoke_evaluation_ui.py
```
PowerShell: set `$env:EVAL_REPORT="datasets/evaluation/fixture-report.json"` then run the second script. Restart the fixture before running `python scripts/release_smoke.py --confirm-synthetic` (the first browser already simulated refund AUR-1001). Fixture uses SQLite, embedded real Qdrant, fake cache protocol and deterministic model adapter, therefore not proof of distributed service health.

## Real model and release gates
- [ ] On your machine: start normal Compose and actual Ollama; run eval in real model mode per EVALUATIONS.md, inspect failures and latency. Never equate fixture pass rate with model accuracy.
- [ ] Execute the isolated Docker full-service integration above, including queue ledger/cache verification and local monitoring if enabled.
- [ ] Run the advisory scan workflow and address dependencies that need updates.
- [ ] Run backup/restore drill in a new local test project.
- [ ] Verify CI jobs pass after pushing to your GitHub repository. On a successful push to main, the release workflow uploads a SHA-256-checked source ZIP. It does not create a public deployment, tag or GitHub release.
- [ ] Do independent security review and production deployment work before real records or real payments.

See TEST_RESULTS.md for gates actually executed in this environment. CI definitions are supplied; a hosted CI run is not claimed. No cloud account or paid runtime is required.
