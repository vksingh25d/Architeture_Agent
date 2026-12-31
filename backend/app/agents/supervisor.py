"""Supervisor agent: plans which specialists run for this architecture type and what is in scope. It never approves."""

from app.agents.specialists import SPECIALISTS
from app.schemas.agent import SupervisorPlan
from app.schemas.canonical import CanonicalArchitecture

SKIP_RULES: dict[str, dict[str, str]] = {
    "security": {"cost_optimization": "Security architectures are evaluated without cost scoring."},
    "data": {},
    "infrastructure": {"integration_architecture": "Infrastructure-only designs have no integration scope."},
}


def plan(architecture_type: str, model: CanonicalArchitecture, enabled_codes: set[str], standards: list[str]) -> SupervisorPlan:
    skipped = {code: "Disabled by administrator" for code in (a.code for a in SPECIALISTS) if code not in enabled_codes}
    skipped.update({k: v for k, v in SKIP_RULES.get(architecture_type, {}).items() if k not in skipped})
    if not model.components:
        skipped.update({a.code: "No components extracted" for a in SPECIALISTS if a.code != "template_compliance"})
    agents = [a.code for a in SPECIALISTS if a.code not in skipped]
    return SupervisorPlan(
        architecture_type=architecture_type,
        agents=agents,
        skipped_agents=skipped,
        standards_in_scope=standards,
        rationale=f"{len(model.components)} components and {len(model.connections)} connections extracted; "
        f"running {len(agents)} specialist agents in parallel for a {architecture_type} architecture.",
    )
