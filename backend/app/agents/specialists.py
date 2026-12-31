import re

from app.agents.base import SpecialistAgent
from app.schemas.agent import AgentFinding, Evidence
from app.schemas.canonical import CanonicalArchitecture


class TemplateComplianceAgent(SpecialistAgent):
    code, name, domain, prefix = "template_compliance", "Template Compliance Agent", "template", "TPL"
    description = "Checks mandatory template sections, views, metadata and required components."
    responsibilities = ["Mandatory sections", "Required views", "Required metadata", "Required components", "Missing information"]

    async def run(self, model, context):
        tv = context.get("template_version") or {}
        meta = context.get("architecture_metadata") or {}
        findings: list[AgentFinding] = []
        blob = model.text_blob()
        types = {c.type for c in model.components}
        for i, comp in enumerate(tv.get("required_components", []), start=1):
            ok = comp["type"] in types
            findings.append(
                AgentFinding(
                    finding_id=f"TPL-C{i:02d}",
                    standard_id="EA-001",
                    rule_id=f"TPL-COMP-{comp['type']}",
                    domain="template",
                    title=f"Required component: {comp['label']}",
                    description=("Present." if ok else f"Template requires a {comp['label']} which is not shown."),
                    severity=comp.get("severity", "medium"),
                    status="compliant" if ok else "non_compliant",
                    method="template",
                    is_mandatory=comp.get("mandatory", True),
                    component_ids=[c.id for c in model.of_type(comp["type"])],
                    evidence=[Evidence(type="rule", reference=f"Template {tv.get('version', '?')}", excerpt=comp["label"])],
                    recommendation="" if ok else f"Add the {comp['label']} to the architecture.",
                    confidence=0.95,
                )
            )
        for i, view in enumerate(tv.get("mandatory_views", []), start=1):
            ok = any(k in blob for k in view.get("keywords", [view["name"].lower()]))
            findings.append(
                AgentFinding(
                    finding_id=f"TPL-V{i:02d}",
                    standard_id="EA-002",
                    rule_id="TPL-VIEW",
                    domain="template",
                    title=f"Mandatory view: {view['name']}",
                    description="View or equivalent detail found." if ok else f"No evidence of the {view['name']} view in the submission.",
                    severity="medium",
                    status="compliant" if ok else "partially_compliant",
                    method="template",
                    is_mandatory=False,
                    evidence=[Evidence(type="document", reference="submission", excerpt=view["name"])],
                    recommendation="" if ok else f"Include a {view['name']} view.",
                    confidence=0.7,
                )
            )
        names = {c.id: f"{c.name} {c.type}".lower() for c in model.components}
        for i, rel in enumerate(tv.get("expected_relationships", []), start=1):
            src, dst = str(rel.get("from", "")).lower(), str(rel.get("to", "")).lower()
            proto = str(rel.get("protocol") or "").lower()
            hits = [c for c in model.connections if _names_match(src, names.get(c.source, "")) and _names_match(dst, names.get(c.target, ""))]
            ok = bool(hits) and (not proto or any(_names_match(proto, f"{c.protocol or ''} {c.label or ''}".lower()) for c in hits))
            label = f"{rel.get('from')} -> {rel.get('to')}" + (f" [{rel['protocol']}]" if rel.get("protocol") else "")
            findings.append(
                AgentFinding(
                    finding_id=f"TPL-R{i:02d}",
                    standard_id="EA-001",
                    rule_id=f"TPL-REL-{i:02d}",
                    domain="template",
                    title=f"Expected relationship: {label}",
                    description="Relationship shown in the diagram." if ok else f"The template expects {label}, which the diagram does not show.",
                    severity=rel.get("severity", "medium"),
                    status="compliant" if ok else "non_compliant",
                    method="template",
                    is_mandatory=False,
                    component_ids=sorted({x for c in hits for x in (c.source, c.target)}),
                    evidence=[Evidence(type="rule", reference=f"Template {tv.get('version', '?')}", excerpt=label)],
                    recommendation="" if ok else f"Show the {label} flow, or explain why it is not needed.",
                    confidence=0.8,
                )
            )
        for i, field in enumerate(tv.get("required_metadata", []), start=1):
            ok = bool(meta.get(field))
            findings.append(
                AgentFinding(
                    finding_id=f"TPL-M{i:02d}",
                    standard_id="EA-003",
                    rule_id="TPL-META",
                    domain="template",
                    title=f"Required metadata: {field}",
                    description="Provided." if ok else f"Metadata field '{field}' is missing.",
                    severity="low",
                    status="compliant" if ok else "non_compliant",
                    method="template",
                    evidence=[Evidence(type="document", reference="submission metadata", excerpt=field)],
                    recommendation="" if ok else f"Provide {field}.",
                    confidence=1.0,
                )
            )
        if model.clarifications:
            findings.append(
                AgentFinding(
                    finding_id="TPL-X01",
                    domain="template",
                    title="Diagram elements need clarification",
                    description=f"{len(model.clarifications)} element(s) need clarification: "
                    + "; ".join(getattr(q, "question", "") or str(q.element_ref) for q in model.clarifications[:5]),
                    severity="low",
                    status="requires_review",
                    method="template",
                    component_ids=[c.element_ref for c in model.clarifications],
                    recommendation="Answer the clarification question for each element listed, then re-run the evaluation.",
                    confidence=0.5,
                )
            )
        return self._result(findings, 0, 0, "none")


class CloudArchitectureAgent(SpecialistAgent):
    code, name, domain, prefix = "cloud_architecture", "Cloud Architecture Agent", "cloud", "CLD"
    description = "Azure landing zone, service selection, private networking, managed identity, scalability and DR."
    responsibilities = ["Azure landing zone", "Approved services", "Private endpoints", "Managed identity", "Scalability", "Disaster recovery"]


class SecurityArchitectureAgent(SpecialistAgent):
    code, name, domain, prefix = "security_architecture", "Security Architecture Agent", "security", "SEC"
    description = "IAM, encryption, secrets, network exposure, zero trust, threat surface and AI safety."
    responsibilities = ["Identity and access", "Encryption in transit/at rest", "Secrets management", "WAF and ingress", "Zero trust", "OWASP / AI guardrails"]


class IntegrationArchitectureAgent(SpecialistAgent):
    code, name, domain, prefix = "integration_architecture", "Integration Architecture Agent", "integration", "INT"
    description = "API gateway, sync/async patterns, messaging, contracts, retries and idempotency."
    responsibilities = ["API gateway", "Async messaging", "Contract governance", "Dependency analysis"]


class DataArchitectureAgent(SpecialistAgent):
    code, name, domain, prefix = "data_architecture", "Data Architecture Agent", "data", "DAT"
    description = "Data classification, encryption, retention, lineage, residency and data flows."
    responsibilities = ["Classification", "Encryption at rest", "Retention", "Lineage", "Data flow security"]

    def extra_findings(self, model: CanonicalArchitecture) -> list[AgentFinding]:
        stores = model.of_type("database", "storage", "cache")
        enc = [c for c in stores if c.properties.get("encryption_at_rest")]
        if not stores:
            return []
        status = "compliant" if len(enc) == len(stores) else ("partially_compliant" if enc else "insufficient_evidence")
        return [
            AgentFinding(
                finding_id="DAT-X01",
                standard_id="DAT-001",
                rule_id="DAT-ENC-REST",
                domain="data",
                title="Encryption at rest declared for data stores",
                description=f"{len(enc)}/{len(stores)} data stores declare encryption at rest.",
                severity="high",
                status=status,
                method="rule",
                component_ids=[c.id for c in stores],
                recommendation="" if status == "compliant" else "Declare TDE / storage service encryption with CMK where required.",
                evidence=[Evidence(type="diagram", reference=c.id, excerpt=c.name) for c in stores],
                confidence=0.85,
            )
        ]


class NfrResilienceAgent(SpecialistAgent):
    code, name, domain, prefix = "nfr_resilience", "NFR and Resilience Agent", "nfr", "NFR"
    description = "Availability, scalability, backup, DR, RPO/RTO and single points of failure."
    responsibilities = ["High availability", "Autoscaling", "Backup and DR", "RPO/RTO", "Single points of failure"]


class DevOpsOperationsAgent(SpecialistAgent):
    code, name, domain, prefix = "devops_operations", "DevOps and Operations Agent", "devops", "OPS"
    description = "CI/CD, IaC, observability, alerting, runbooks and release strategy."
    responsibilities = ["CI/CD", "Infrastructure as code", "Monitoring and logging", "Alerting", "Operational readiness"]


class CostOptimizationAgent(SpecialistAgent):
    code, name, domain, prefix = "cost_optimization", "Cost Optimization Agent", "cost", "CST"
    description = "Right sizing, autoscale, reservations, serverless, tagging and budgets."
    responsibilities = ["Right sizing", "Autoscale", "Reservations", "Tagging", "Budgets"]


SPECIALISTS = [
    TemplateComplianceAgent(),
    CloudArchitectureAgent(),
    SecurityArchitectureAgent(),
    IntegrationArchitectureAgent(),
    DataArchitectureAgent(),
    NfrResilienceAgent(),
    DevOpsOperationsAgent(),
    CostOptimizationAgent(),
]
BY_CODE = {a.code: a for a in SPECIALISTS}


def _names_match(term: str, text: str) -> bool:
    """ "API Management" matches "Azure API Management"; a fragment such as "v" or "man" matches nothing."""
    return len(term.strip()) >= 2 and re.search(rf"(?<![\w-]){re.escape(term.strip())}(?![\w-])", text) is not None
