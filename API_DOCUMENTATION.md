# API

Base path `/api/v1`. Interactive OpenAPI at `/docs`. Auth: `Authorization: Bearer <token>`; roles viewer < engineer < admin. Errors use `{"error":{"code","message","correlation_id","details"}}`. Every response carries `X-Correlation-ID`. Long operations return `202` and are polled.

| Area | Endpoints (min role) |
|---|---|
| Session | `GET /me`, `GET /health`, `GET /ready` |
| Projects | `GET/POST /projects`, `GET /projects/{pid}`, `PATCH /projects/{pid}/config` (risk weights, threshold), `GET /projects/{pid}/overview` |
| Model | `applications`, `versions`, `routes`, `components`, `suites`, `tests` (GET viewer; POST engineer), `PATCH /tests/{tid}/enabled` |
| Change impact | `POST /projects/{pid}/changes` (diff text, engineer), `GET /projects/{pid}/changes`, `GET /assessments/{aid}` (factors, per-file scores, selected/excluded tests with reasons) |
| Execution | `POST /executions` (202), `GET /executions/{eid}`, `POST /executions/{eid}/cancel`, `GET /projects/{pid}/executions`, `GET /results/{rid}`, `GET /evidence/{eid}/file` |
| Investigation | `GET /projects/{pid}/failures`, `POST /results/{rid}/investigate`, `POST /results/{rid}/review` (human decision) |
| Flaky | `GET /projects/{pid}/flaky`, `POST /projects/{pid}/flaky/recompute` |
| Exploration | `POST /applications/{aid}/explorations` (202), `GET /explorations/{rid}`, `POST .../cancel` |
| Quality | `POST/GET /applications/{aid}/a11y-scans`, `visual/baselines`, `visual/compare`, `GET .../visual` |
| Generation | `POST /projects/{pid}/proposals`, `GET /projects/{pid}/proposals`, `POST /proposals/{prid}/review` (approve/reject, engineer) |
| Governance | `GET /settings`, `GET /audit`, `GET /ai/usage`, `POST/GET /change-requests`, `POST /change-requests/{cid}/decision` (admin, must differ from requester), `POST /maintenance/retention` (admin) |
| Demo (labelled) | `POST /seed`, `POST /reset`, `GET /scenarios`, `POST /scenarios/{sid}/apply`, `GET /defects`, `POST /defects/{name}` |

Authoritative request/response schemas: `/openapi.json`.
