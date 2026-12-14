# Development

Requirements: Python 3.12+, Node 22, (optional) Docker.

```powershell
# backend
cd backend
python -m venv ..\.venv ; ..\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
python -m playwright install chromium
$env:QA_ATLAS_TOKENS = "admin:dev-admin-token,admin:dev-admin-token2,engineer:dev-engineer-token,viewer:dev-viewer-token"
$env:QA_ATLAS_AI_PROVIDER = "mock"
$env:QA_ATLAS_AUTO_CREATE_SCHEMA = "true"     # or: alembic upgrade head
uvicorn app.main:app --port 8000
# demo app (new terminal)
cd demo_app ; pip install -r requirements.txt ; uvicorn main:app --port 8100
# frontend (new terminal)
cd frontend ; npm ci ; npm run dev            # http://localhost:5173, proxies /api to :8000
```
Sign in by pasting an admin token (here `dev-admin-token`) into the *API token* field. Every token must be at least 8 characters, otherwise it is silently ignored, then go to **Settings → Demo lab** and click **Load demo project**. The demo app on port 8100 must be running for executions, defect switches and the "Simulate" scenarios. On Windows, keep the venv path short (long paths can break DLL loading).

## Layout
`backend/app/{core,security,services,ai,execution,risk,flaky,investigation,explore,quality,generation,routers}`, `demo_app/` (ShopLite), `frontend/src/pages`, `scripts/capture_screenshots.py`.

## Conventions
Ruff (line 130) + mypy; new endpoints need RBAC via `require(role)` and an audit event if they mutate state; anything from a page, diff or log is untrusted; never add code paths that execute generated content.

## Migrations
`alembic revision --autogenerate -m "msg"` from `backend/`; `test_migrations.py` fails if models and migrations drift.
