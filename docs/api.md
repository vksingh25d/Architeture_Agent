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
