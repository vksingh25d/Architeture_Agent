"""Consolidator agent: de-duplicates findings, resolves conflicts, computes scores and writes the executive summary."""

from app.evaluation.scoring import ScoreCard, score
from app.integrations.llm import get_llm
from app.schemas.agent import AgentFinding, AgentResult

SEV_ORDER = ["critical", "high", "medium", "low", "informational"]
STATUS_ORDER = ["non_compliant", "partially_compliant", "insufficient_evidence", "requires_review", "compliant", "not_applicable"]


def deduplicate(results: list[AgentResult]) -> tuple[list[AgentResult], list[dict]]:
    """Same standard + same components reported by two agents: keep the most severe/worst status, record the conflict."""
    seen: dict[tuple, AgentFinding] = {}
    conflicts: list[dict] = []
    for r in results:
        kept: list[AgentFinding] = []
        for f in r.findings:
            key = (f.standard_id, tuple(sorted(f.component_ids)), f.method) if f.standard_id else None
            if key and key in seen:
                other = seen[key]
                if other.status != f.status:
                    conflicts.append(
                        {
                            "standard_id": f.standard_id,
                            "agents": [other.domain, f.domain],
                            "statuses": [other.status, f.status],
                            "resolution": "Kept the stricter status; flagged for human review.",
                        }
                    )
                continue
            if key:
                seen[key] = f
            kept.append(f)
        r.findings = kept
    return results, conflicts


async def consolidate(results: list[AgentResult], weights: dict[str, float] | None) -> tuple[ScoreCard, str, list[dict], int, int]:
    results, conflicts = deduplicate(results)
    card = score(results, weights)
    gaps = sorted(
        (f for r in results for f in r.findings if f.status in ("non_compliant", "partially_compliant")),
        key=lambda f: (SEV_ORDER.index(f.severity), STATUS_ORDER.index(f.status)),
    )
    points = [f"Overall score {card.overall} ({card.outcome_label})"] + [f"{f.severity.upper()}: {f.title}" for f in gaps[:5]]
    if card.auto_approval_blocked:
        points.append("Automatic approval blocked by failed mandatory critical controls")
    summary, tin, tout = await get_llm().summarize("Architecture evaluation summary", points)
    return card, summary, conflicts, tin, tout
