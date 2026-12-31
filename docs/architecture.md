# Solution architecture

```mermaid
flowchart LR
  U[Architect / ARB reviewer] --> FD[Azure Front Door + WAF] --> WEB[React SPA]
  WEB --> API[FastAPI API]
  API --> SQL[(Azure SQL)]
  API --> BLOB[(Blob Storage + Defender malware scan)]
  API --> SB[[Service Bus: evaluation-requests]]
  SB --> W[Evaluation worker]
  W --> DI[AI Document Intelligence]
  W --> LG{{LangGraph workflow}}
  LG --> SUP[Supervisor] --> GV[Graph validation] --> SP[8 specialist agents] --> CON[Consolidator]
  SP --> RULES[Deterministic rules]
  SP --> SRCH[AI Search hybrid + semantic]
  SP --> AOAI[Azure OpenAI]
  W --> SQL
  API & W --> KV[Key Vault] & MON[App Insights / Log Analytics]
```

## Evaluation pipeline
1. **Upload.** The extension, size and magic bytes are validated. The file is malware-scanned, stored by SHA-256 and audited.
2. **Extraction.** The draw.io, VSDX, SVG and PDF parsers, or Document Intelligence for images, produce raw shapes and edges. These are normalised into a `CanonicalArchitecture` (Pydantic) with confidence, source page, element ID and bounding box, zones, trust boundaries and clarification questions.
3. **Supervisor.** It picks the agents from the architecture type, template and enabled agents, and records why each skipped agent was skipped.
4. **Graph validation.** Checks cover gateway bypass, unencrypted data-store flows, single points of failure, cycles and cross-zone unencrypted flows.
5. **Specialists.** Agents run in parallel with bounded concurrency, a timeout per agent and retries. Each runs deterministic rules, graph findings and RAG-grounded semantic checks. With no approved evidence, the result is `insufficient_evidence`, never a guess.
6. **Consolidator.** It de-duplicates findings, keeps the stricter status, and records conflicts for human review.
7. **Scoring.** Default weights are template 10%, cloud 15%, security 20%, integration 10%, data 10%, NFR 15%, DevOps 10% and cost 10%. Outcome bands are ≥90 compliant, ≥75 minor gaps, ≥60 significant gaps, and below 60 non-compliant. A failed mandatory critical control blocks automatic approval.
8. **Governance.** Architects review findings. Waivers need a second person. The ARB decision cannot come from the submitter or an agent. Everything is audited.

## Data model
Users, roles and permissions; architectures, documents, components and connections; versioned templates, standards and rules; evaluations, agents and agent executions; findings, recommendations, evidence and scores; approvals, waivers, audit logs and notifications. See `backend/app/models/entities.py` and `backend/alembic/versions`.
