"""RAG-based semantic controls: retrieve approved standard excerpts, then ask the LLM to judge the control against the model.
When retrieval returns nothing the control is reported as insufficient_evidence instead of guessed."""

from dataclasses import dataclass

from app.integrations.llm import get_llm
from app.knowledge_base.index import get_index
from app.schemas.agent import AgentFinding, Evidence
from app.schemas.canonical import CanonicalArchitecture

SEMANTIC_CONTROLS: dict[str, list[dict]] = {
    "security": [
        {
            "id": "SEM-SEC-01",
            "standard_id": "SEC-005",
            "title": "Zero-trust segmentation between tiers",
            "query": "network segmentation zero trust between application and data tiers nsg",
            "evidence_keywords": ["subnet", "firewall"],
            "violation_keywords": [],
            "severity": "medium",
            "recommendation": "Segment tiers with subnets/NSGs and deny-by-default rules.",
        },
    ],
    "cloud": [
        {
            "id": "SEM-CLD-01",
            "standard_id": "CLD-001",
            "title": "Approved Azure PaaS services used",
            "query": "approved azure platform services landing zone paas preferred over iaas",
            "evidence_keywords": ["azure"],
            "violation_keywords": ["virtual machine"],
            "severity": "medium",
            "recommendation": "Prefer approved PaaS services from the landing-zone catalogue.",
        },
    ],
    "data": [
        {
            "id": "SEM-DAT-01",
            "standard_id": "DAT-001",
            "title": "Data classification and encryption at rest",
            "query": "data classification encryption at rest customer managed keys tde",
            "evidence_keywords": ["sql", "encrypt"],
            "violation_keywords": ["unencrypted"],
            "severity": "high",
            "recommendation": "Classify data and enable encryption at rest (TDE / CMK).",
        },
        {
            "id": "SEM-DAT-02",
            "standard_id": "DAT-002",
            "title": "Data retention and lineage",
            "query": "data retention lineage governance purview",
            "evidence_keywords": ["purview", "retention"],
            "violation_keywords": [],
            "severity": "low",
            "recommendation": "Document retention and lineage in Microsoft Purview.",
        },
    ],
    "integration": [
        {
            "id": "SEM-INT-01",
            "standard_id": "API-002",
            "title": "API versioning and contract governance",
            "query": "api versioning openapi contract governance",
            "evidence_keywords": ["api", "v1"],
            "violation_keywords": [],
            "severity": "low",
            "recommendation": "Version APIs and publish OpenAPI contracts.",
        },
    ],
    "nfr": [
        {
            "id": "SEM-NFR-01",
            "standard_id": "NFR-002",
            "title": "RPO/RTO targets defined",
            "query": "recovery point objective recovery time objective rpo rto disaster recovery",
            "evidence_keywords": ["rpo", "rto"],
            "violation_keywords": [],
            "severity": "high",
            "recommendation": "State RPO/RTO and how the design meets them.",
        },
    ],
    "devops": [
        {
            "id": "SEM-OPS-01",
            "standard_id": "OBS-002",
            "title": "Alerting and runbooks",
            "query": "alerting runbook incident response on-call",
            "evidence_keywords": ["alert"],
            "violation_keywords": [],
            "severity": "low",
            "recommendation": "Define alerts with action groups and runbooks.",
        },
    ],
    "cost": [
        {
            "id": "SEM-CST-01",
            "standard_id": "CST-002",
            "title": "Right-sized SKUs and tagging",
            "query": "cost management tagging right sizing sku",
            "evidence_keywords": ["tag"],
            "violation_keywords": ["premium"],
            "severity": "low",
            "recommendation": "Right-size SKUs and enforce cost-center tags.",
        },
    ],
}


@dataclass
class SemanticOutcome:
    findings: list[AgentFinding]
    input_tokens: int
    output_tokens: int
    provider: str
    retrieved: int


async def evaluate_semantic(domain: str, model: CanonicalArchitecture, prefix: str) -> SemanticOutcome:
    controls = SEMANTIC_CONTROLS.get(domain, [])
    llm = get_llm()
    index = get_index()
    findings: list[AgentFinding] = []
    tin = tout = retrieved = 0
    compact = {
        "components": [c.model_dump(include={"id", "name", "type", "technology", "properties"}) for c in model.components],
        "connections": [c.model_dump(include={"source", "target", "protocol"}) for c in model.connections],
        "annotations": model.text_annotations[:20],
    }
    for i, control in enumerate(controls, start=1):
        hits = index.search(control["query"], domains=None, top_k=3)
        retrieved += len(hits)
        judgement = await llm.judge_control(control, compact, [h.chunk.text for h in hits])
        tin += judgement.input_tokens
        tout += judgement.output_tokens
        evidence = [Evidence(type="standard", reference=h.citation(), excerpt=h.chunk.text[:300], score=h.score) for h in hits]
        evidence += [Evidence(type="diagram", reference=cid, location={"component_id": cid}) for cid in judgement.evidence_component_ids]
        findings.append(
            AgentFinding(
                finding_id=f"{prefix}-S{i:02d}",
                standard_id=control["standard_id"],
                rule_id=control["id"],
                domain=domain,
                title=control["title"],
                description=judgement.rationale,
                severity=control["severity"],
                status=judgement.status,
                method="rag",
                component_ids=judgement.evidence_component_ids,
                evidence=evidence,
                recommendation=judgement.recommendation or control["recommendation"],
                confidence=judgement.confidence,
            )
        )
    return SemanticOutcome(findings, tin, tout, llm.provider, retrieved)
