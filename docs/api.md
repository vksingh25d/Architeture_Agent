# REST API (v1)
Base path `/api/v1`. The OpenAPI UI is at `/api/docs`. Every response carries `x-correlation-id`. Errors use the shape `{"error": {"code", "message", "details"}}`. List endpoints take `page`, `page_size` and `sort` (prefix `-` for descending) plus filters.

| Area | Endpoints |
|---|---|
| Auth | `POST /auth/demo-login`, `GET /auth/demo-users`, `GET /auth/me` (Entra bearer tokens in Azure) |
| Architectures | `GET/POST /architectures`, `GET/PATCH/DELETE /architectures/{id}`, `POST /architectures/{id}/documents` (multipart), `DELETE …/documents/{doc}` |
| Evaluations | `POST /architectures/{id}/evaluations` (idempotency key), `GET /evaluations`, `GET /evaluations/{id}`, `GET …/status`, `GET …/events` (SSE), `POST …/retry`, `POST …/cancel`, `GET /evaluations/{a}/compare/{b}` |
| Findings and governance | `GET /evaluations/{id}/findings`, `GET /findings/{id}`, `POST /findings/{id}/review`, `POST /evaluations/{id}/approvals`, `GET /approvals`, `GET /reviews/pending`, `POST/GET /waivers`, `POST /waivers/{id}/decision` |
| Catalog | `GET/POST /templates`, `POST /templates/{id}/versions`, `GET/POST /standards`, `POST /standards/{id}/versions`, `POST /standards/{id}/documents`, `GET /knowledge/search`, `GET /rules`, `GET/PATCH /agents` |
| Platform | `GET /dashboard`, `GET /evaluations/{id}/report?format=json|html|pdf|xlsx`, `GET /audit-logs`, `GET /notifications`, `POST /notifications/{id}/read`, `GET /system/adapters`, `GET /health` |

## Specification paths
The paths listed in the product specification are served too, by the same handlers and permissions as the canonical routes above.

| Specification path | Same as |
|---|---|
| `PUT /architectures/{id}` | `PATCH /architectures/{id}` (partial update) |
| `POST /documents/upload` (multipart: `architecture_id`, `file`, `version`) | `POST /architectures/{id}/documents` |
| `GET /documents/{id}` | document metadata |
| `GET /documents/{id}/preview` | `GET /architectures/{id}/documents/{doc}/content` (inline for PNG, JPG and PDF) |
| `POST /evaluations` (`architecture_id`, `idempotency_key`) | `POST /architectures/{id}/evaluations` |
| `GET /evaluations/{id}/agents` | the `agent_executions` of `GET /evaluations/{id}` |
| `PUT /standards/{id}` | `PATCH /standards/{id}` |
| `DELETE /standards/{id}` | retires the standard and all its versions |
| `PUT /templates/{id}` | updates name, description and active flag; rules change through new versions |
| `GET /reports/{evaluation_id}/pdf`, `/json`, `/excel` | `GET /evaluations/{id}/report?format=pdf|json|xlsx` |
| `POST /approvals` (`evaluation_id` plus the decision body) | `POST /evaluations/{id}/approvals` |
