"""Weighted, explainable scoring with the critical-control auto-approval guard."""

from dataclasses import dataclass, field

from app.schemas.agent import AgentResult

DEFAULT_WEIGHTS: dict[str, float] = {
    "template": 0.10,
    "cloud": 0.15,
    "security": 0.20,
    "integration": 0.10,
    "data": 0.10,
    "nfr": 0.15,
    "devops": 0.10,
    "cost": 0.10,
}
STATUS_POINTS = {"compliant": 1.0, "partially_compliant": 0.5, "non_compliant": 0.0, "insufficient_evidence": 0.25, "requires_review": 0.5}
SEVERITY_WEIGHT = {"critical": 4.0, "high": 3.0, "medium": 2.0, "low": 1.0, "informational": 0.5}
THRESHOLDS = [(90, "compliant"), (75, "minor_gaps"), (60, "significant_gaps"), (0, "non_compliant")]
OUTCOME_LABEL = {
    "compliant": "Approved for ARB review",
    "minor_gaps": "Approved with conditions recommended",
    "significant_gaps": "Changes required",
    "non_compliant": "Not compliant",
}
OUTCOME_NAME = {"compliant": "Compliant", "minor_gaps": "Minor gaps", "significant_gaps": "Significant gaps", "non_compliant": "Non-compliant"}


@dataclass
class DomainScore:
    domain: str
    weight: float
    score: float
    weighted_score: float
    status: str
    controls_evaluated: int
    controls_passed: int
    evidence_coverage: float
    agent_confidence: float
    explanation: str


@dataclass
class ScoreCard:
    overall: float
    outcome: str
    outcome_label: str
    auto_approval_blocked: bool
    blocking_findings: list[str]
    risk_counts: dict[str, int]
    domains: list[DomainScore] = field(default_factory=list)
    explanation: list[str] = field(default_factory=list)


def classify(score: float) -> str:
    return next(label for threshold, label in THRESHOLDS if score >= threshold)


def domain_score(result: AgentResult, weight: float) -> DomainScore:
    applicable = [f for f in result.findings if f.status != "not_applicable"]
    if not applicable:
        return DomainScore(
            domain=result.domain,
            weight=weight,
            score=0.0,
            weighted_score=0.0,
            status="not_assessed",
            controls_evaluated=0,
            controls_passed=0,
            evidence_coverage=result.evidence_coverage,
            agent_confidence=result.confidence,
            explanation="No applicable controls could be evaluated, so this domain is not assessed and is excluded from the overall score.",
        )
    else:
        total = sum(SEVERITY_WEIGHT[f.severity] for f in applicable)
        earned = sum(SEVERITY_WEIGHT[f.severity] * STATUS_POINTS.get(f.status, 0.0) for f in applicable)
        score = round(100 * earned / total, 1)
    failed = [f for f in applicable if f.status in ("non_compliant", "partially_compliant")]
    passed = [f for f in applicable if f.status == "compliant"]
    unsure = len(applicable) - len(passed) - len(failed)
    expl = (
        f"{len(applicable)} applicable controls; {len(passed)} passed, {len(failed)} failed"
        + (f", {unsure} insufficient evidence or needing review" if unsure else "")
        + "."
        + (f" Gaps: {', '.join(f.title for f in failed[:4])}." if failed else "")
    )
    return DomainScore(
        domain=result.domain,
        weight=weight,
        score=score,
        weighted_score=round(score * weight, 2),
        status=classify(score),
        controls_evaluated=len(applicable),
        controls_passed=len(passed),
        evidence_coverage=result.evidence_coverage,
        agent_confidence=result.confidence,
        explanation=expl,
    )


def score(results: list[AgentResult], weights: dict[str, float] | None = None) -> ScoreCard:
    weights = weights or DEFAULT_WEIGHTS
    by_domain = {r.domain: r for r in results if r.domain in weights}
    domains = [domain_score(r, weights[d]) for d, r in by_domain.items()]
    assessed = [d for d in domains if d.status != "not_assessed"]
    active_weight = sum(d.weight for d in assessed) or 1.0
    overall = round(sum(d.score * d.weight for d in assessed) / active_weight, 1)
    findings = [f for r in results for f in r.findings]
    risk = {s: sum(1 for f in findings if f.severity == s and f.status in ("non_compliant", "partially_compliant")) for s in SEVERITY_WEIGHT}
    blocking = [f.finding_id for f in findings if f.is_mandatory and f.severity == "critical" and f.status == "non_compliant"]
    outcome = classify(overall)
    explanation = [
        f"{d.domain}: not assessed (no applicable controls)" if d.status == "not_assessed" else f"{d.domain}: {d.score} x {d.weight:.0%} = {d.weighted_score}"
        for d in domains
    ]
    if active_weight < 0.999:
        explanation.append(f"Weights re-normalized over evaluated domains (sum {active_weight:.2f}).")
    if blocking:
        explanation.append(f"Automatic approval blocked: {len(blocking)} mandatory critical control(s) failed regardless of the overall score.")
        if outcome in ("compliant", "minor_gaps"):
            outcome = "significant_gaps"
    return ScoreCard(overall, outcome, OUTCOME_LABEL[outcome], bool(blocking), blocking, risk, domains, explanation)
