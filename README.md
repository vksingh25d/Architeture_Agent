# Architecture Evaluation Agent

An AI-assisted Enterprise Architecture review platform. Upload architecture diagrams (PNG, JPG, PDF, SVG, draw.io, Visio). The platform then:

1. Extracts a **canonical architecture model** from the diagrams: components, connections, zones and trust boundaries, each with a confidence score and a page or element source.
2. Runs a **LangGraph multi-agent evaluation**. A supervisor, 8 specialist agents (template, cloud, security, integration, data, NFR/resilience, DevOps, cost) and a consolidator use three methods: deterministic versioned rules, graph validation (NetworkX), and RAG over approved enterprise standards with citations.
3. Produces **weighted, explainable scores** and findings with evidence and recommendations. A failed mandatory critical control always blocks automatic approval.
4. Supports **human governance**: finding review, time-bound waivers, ARB decisions with segregation of duties, a full audit trail, and reports in PDF, Excel, HTML and JSON.

> **Local DEMO mode.** Without Azure credentials, every Azure dependency uses an adapter labelled MOCK or LOCAL in the UI (top bar and Administration page). Seeded data is fictional and tagged `[DEMO]`. Set the `AEA_*_PROVIDER` variables to switch each capability to Azure (see `backend/.env.example`).

## Run locally

```bash
# Backend (Python 3.12)
cd backend
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
uvicorn app.main:app --reload --port 8000     # seeds DEMO data on first start; API docs at http://localhost:8000/api/docs

# Frontend (Node 22+)
cd frontend
npm install
npm run dev                                   # http://localhost:5173 (proxies /api to :8000)
```

Or use Docker: `docker compose up --build`, then open http://localhost:8080.

Sign in as one of the demo users. Each has a different role: EA lead, solution architect, security architect, ARB reviewer, admin or auditor. Three DEMO architectures are seeded: a mostly compliant clinical trial portal, an intentionally non-compliant legacy sync, and a GenAI assistant with known gaps.

## Tests

```bash
cd backend && PYTHONPATH=. pytest -q && ruff check app tests
cd frontend && npm run lint && npm run typecheck && npm test && npm run build
```

## Repository layout

| Path | Contents |
|---|---|
| `backend/app/document_processing` | draw.io, VSDX, SVG and PDF parsers, the component classifier and normalisation into the canonical model |
| `backend/app/evaluation` | deterministic rules, graph checks, semantic (RAG + LLM) checks and weighted scoring |
| `backend/app/agents`, `backend/app/orchestration` | supervisor, specialist agents, consolidator, LangGraph workflow and queue workers |
| `backend/app/integrations`, `backend/app/knowledge_base` | adapters for Azure and local mocks: Blob, Defender, Document Intelligence, OpenAI, AI Search, hybrid index |
| `backend/app/api/v1` | versioned REST API |
| `backend/alembic` | database migrations (SQLite locally, Azure SQL in Azure) |
| `frontend/src` | React 19 + TypeScript + MUI single-page app (dashboard, submission, evaluation, findings, ARB, waivers, templates, standards, agents, reports, audit) |
| `infra/terraform` | Azure module plus dev, test and prod environments |
| `docs/` | architecture, API, deployment, security and user guide |
