"""Consolidator agent: de-duplicates findings, resolves conflicts, computes scores and writes the executive summary."""

from app.evaluation.scoring import OUTCOME_NAME, ScoreCard, score
from app.integrations.llm import get_llm
from app.schemas.agent import AgentFinding, AgentResult

SEV_ORDER = ["critical", "high", "medium", "low", "informational"]
STATUS_ORDER = ["non_compliant", "partially_compliant", "insufficient_evidence", "requires_review", "compliant", "not_applicable"]


def deduplicate(results: list[AgentResult]) -> tuple[list[AgentResult], list[dict]]:
    """Same standard + same components reported by two different agents: keep the stricter status, record the conflict."""
    rank = {"non_compliant": 0, "partially_compliant": 1, "requires_review": 2, "insufficient_evidence": 3, "compliant": 4, "not_applicable": 5}
    seen: dict[tuple, tuple[AgentResult, AgentFinding]] = {}
    drop: set[int] = set()
    conflicts: list[dict] = []
    for r in results:
        for f in r.findings:
            key = (f.standard_id, tuple(sorted(f.component_ids)), f.method) if f.standard_id else None
            if key is None:
                continue
            if key not in seen:
                seen[key] = (r, f)
                continue
            owner, other = seen[key]
            if owner is r:
                continue  # one agent reporting distinct controls of the same standard (e.g. several template views)
            loser, winner = (other, f) if rank.get(f.status, 9) < rank.get(other.status, 9) else (f, other)
            drop.add(id(loser))
            if winner is f:
                seen[key] = (r, f)
            if other.status != f.status:
                conflicts.append(
                    {
                        "standard_id": f.standard_id,
                        "agents": [other.domain, f.domain],
                        "statuses": [other.status, f.status],
                        "kept_status": winner.status,
                        "resolution": f"Kept the stricter status ({winner.status}); flagged for human review.",
                    }
                )
    for r in results:
        r.findings = [f for f in r.findings if id(f) not in drop]
    return results, conflicts


_SEV_RANK = ("informational", "low", "medium", "high", "critical")


def apply_standard_settings(results: list[AgentResult], settings: dict[str, tuple[str | None, str | None]] | None) -> None:
    """A standard its owner downgraded (e.g. Optional, Low) caps the findings that cite it before they are scored."""
    for r in results:
        for i, f in enumerate(r.findings):
            sev, cls = (settings or {}).get(f.standard_id or "", (None, None))
            upd: dict = {}
            if sev in _SEV_RANK and f.severity in _SEV_RANK and _SEV_RANK.index(sev) < _SEV_RANK.index(f.severity):
                upd["severity"] = sev
            if cls and cls != "mandatory" and f.is_mandatory:
                upd["is_mandatory"] = False
            if upd:
                r.findings[i] = f.model_copy(update=upd)


async def consolidate(
    results: list[AgentResult], weights: dict[str, float] | None, standard_settings: dict | None = None
) -> tuple[ScoreCard, str, list[dict], int, int]:
    apply_standard_settings(results, standard_settings)
    results, conflicts = deduplicate(results)
    card = score(results, weights)
    gaps = sorted(
        (f for r in results for f in r.findings if f.status in ("non_compliant", "partially_compliant")),
        key=lambda f: (SEV_ORDER.index(f.severity), STATUS_ORDER.index(f.status)),
    )
    points = [f"Overall score {card.overall} · {OUTCOME_NAME.get(card.outcome, card.outcome)} ({card.outcome_label})"] + [
        f"{f.severity.upper()}: {f.title}" for f in gaps[:5]
    ]
    if card.auto_approval_blocked:
        points.append("Automatic approval blocked by failed mandatory critical controls")
    summary, tin, tout = await get_llm().summarize("Architecture evaluation summary", points)
    return card, summary, conflicts, tin, tout
