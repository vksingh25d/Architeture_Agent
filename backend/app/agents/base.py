"""Specialist agent base: hybrid evaluation (deterministic rules + graph checks + RAG/LLM) with a common output schema."""

from app.evaluation.rules import rules_for
from app.evaluation.semantic import evaluate_semantic
from app.schemas.agent import AgentFinding, AgentResult, Evidence
from app.schemas.canonical import CanonicalArchitecture


class SpecialistAgent:
    code = "base"
    name = "Base Agent"
    domain = "base"
    prefix = "BAS"
    description = ""
    responsibilities: list[str] = []

    async def run(self, model: CanonicalArchitecture, context: dict) -> AgentResult:
        findings: list[AgentFinding] = []
        n = 0
        for rule in rules_for(self.domain):
            res = rule.check(model)
            n += 1
            ev = [Evidence(type="rule", reference=f"{rule.rule_id} v{rule.version}", excerpt=res.message)]
            ev += [self._diagram_evidence(model, cid) for cid in res.component_ids]
            findings.append(
                AgentFinding(
                    finding_id=f"{self.prefix}-R{n:02d}",
                    standard_id=rule.standard_id,
                    rule_id=rule.rule_id,
                    domain=self.domain,
                    title=rule.name,
                    description=res.message,
                    severity=rule.severity,
                    status=res.status,
                    method="rule",
                    is_mandatory=rule.mandatory,
                    component_ids=res.component_ids,
                    diagram_reference=self._diagram_ref(model, res.component_ids),
                    evidence=ev,
                    recommendation=rule.recommendation if res.status != "compliant" else "",
                    confidence=0.97,
                )
            )
        for i, g in enumerate((g for g in context.get("graph_findings", []) if g.domain == self.domain), start=1):
            findings.append(
                AgentFinding(
                    finding_id=f"{self.prefix}-G{i:02d}",
                    rule_id=g.check_id,
                    domain=self.domain,
                    title=g.title,
                    description=g.message,
                    severity=g.severity,
                    status=g.status,
                    method="graph",
                    is_mandatory=g.severity == "critical",
                    component_ids=g.component_ids,
                    diagram_reference=self._diagram_ref(model, g.component_ids),
                    evidence=[Evidence(type="graph", reference=g.check_id, excerpt=g.message)] + [self._diagram_evidence(model, c) for c in g.component_ids],
                    recommendation=g.recommendation if g.status != "compliant" else "",
                    confidence=0.9,
                )
            )
        semantic = await evaluate_semantic(self.domain, model, self.prefix)
        findings += semantic.findings
        findings += self.extra_findings(model)
        return self._result(findings, semantic.input_tokens, semantic.output_tokens, semantic.provider)

    def extra_findings(self, model: CanonicalArchitecture) -> list[AgentFinding]:
        return []

    def _diagram_ref(self, model: CanonicalArchitecture, ids: list[str]) -> dict:
        comps = [model.component(i) for i in ids[:5]]
        return {
            "elements": [
                {"component_id": c.id, "name": c.name, "page": c.source.page, "element_id": c.source.element_id, "bbox": c.source.bbox} for c in comps if c
            ]
        }

    def _diagram_evidence(self, model: CanonicalArchitecture, cid: str) -> Evidence:
        c = model.component(cid)
        return Evidence(
            type="diagram", reference=cid, excerpt=c.name if c else cid, location={"page": c.source.page, "element_id": c.source.element_id} if c else {}
        )

    def _result(self, findings: list[AgentFinding], tin: int, tout: int, provider: str) -> AgentResult:
        applicable = [f for f in findings if f.status != "not_applicable"]
        passed = [f for f in applicable if f.status == "compliant"]
        with_evidence = [f for f in applicable if any(e.type in ("diagram", "standard", "graph") for e in f.evidence) or f.status == "compliant"]
        conf = round(sum(f.confidence for f in applicable) / len(applicable), 2) if applicable else 1.0
        gaps = [f.title for f in applicable if f.status in ("non_compliant", "partially_compliant")]
        unsure = len(applicable) - len(passed) - len(gaps)
        summary = (
            f"{self.name}: {len(passed)}/{len(applicable)} controls compliant, {len(gaps)} failed"
            + (f", {unsure} with insufficient evidence or needing review" if unsure else "")
            + "."
            + (f" Key gaps: {'; '.join(gaps[:3])}." if gaps else " No failed controls.")
        )
        return AgentResult(
            agent_code=self.code,
            agent_name=self.name,
            domain=self.domain,
            summary=summary,
            findings=findings,
            controls_evaluated=len(applicable),
            controls_passed=len(passed),
            confidence=conf,
            evidence_coverage=round(len(with_evidence) / len(applicable), 2) if applicable else 1.0,
            input_tokens=tin,
            output_tokens=tout,
            llm_provider=provider,
        )
