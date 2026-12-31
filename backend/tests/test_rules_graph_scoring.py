import pytest

from app.evaluation import graph
from app.evaluation.rules import RULES
from app.evaluation.scoring import DEFAULT_WEIGHTS, classify, score
from app.schemas.agent import AgentFinding, AgentResult
from app.schemas.canonical import CanonicalArchitecture, Connection
from tests.fixtures import bad_model, comp, good_model

RULE = {r.rule_id: r for r in RULES}


@pytest.mark.parametrize(
    "rule_id,expected",
    [
        ("SEC-R001", "compliant"),
        ("SEC-R002", "compliant"),
        ("SEC-R003", "compliant"),
        ("SEC-R004", "compliant"),
        ("SEC-R005", "compliant"),
        ("CLD-R001", "compliant"),
        ("NFR-R001", "compliant"),
        ("NFR-R002", "compliant"),
        ("OPS-R001", "compliant"),
        ("OPS-R002", "compliant"),
    ],
)
def test_rules_pass_on_good_model(rule_id, expected):
    assert RULE[rule_id].check(good_model()).status == expected


@pytest.mark.parametrize("rule_id", ["SEC-R001", "SEC-R002", "SEC-R003", "SEC-R004", "SEC-R005", "NFR-R001", "NFR-R002", "OPS-R001"])
def test_rules_fail_on_bad_model(rule_id):
    result = RULE[rule_id].check(bad_model())
    assert result.status == "non_compliant", result.message


def test_public_db_rule_points_at_component():
    assert RULE["SEC-R001"].check(bad_model()).component_ids == ["COMP-003"]


def test_rules_are_versioned_and_mapped_to_standards():
    assert all(r.version and r.standard_id and r.severity in {"critical", "high", "medium", "low"} for r in RULES)
    assert len({(r.rule_id, r.version) for r in RULES}) == len(RULES)


def test_graph_detects_gateway_bypass_and_unencrypted_store_flow():
    by_id = {g.check_id: g for g in graph.validate(bad_model())}
    assert by_id["GRAPH-001"].status == "non_compliant"
    assert by_id["GRAPH-002"].status == "non_compliant"
    good = {g.check_id: g for g in graph.validate(good_model())}
    assert good["GRAPH-001"].status == "compliant"


def test_canonical_model_rejects_dangling_connection():
    with pytest.raises(ValueError):
        CanonicalArchitecture(
            architecture_id="x", components=[comp(1, "A", "api")], connections=[Connection(source="COMP-001", target="COMP-999", confidence=0.5)]
        )


def _result(domain, *findings):
    return AgentResult(agent_code=domain, agent_name=domain, domain=domain, summary="", findings=list(findings))


def _f(domain, status, severity="high", mandatory=False):
    return AgentFinding(
        finding_id=f"{domain}-{status}",
        domain=domain,
        title="t",
        description="d",
        severity=severity,
        status=status,
        method="rule",
        is_mandatory=mandatory,
        confidence=0.9,
    )


def test_weighted_score_and_classification():
    results = [_result(d, _f(d, "compliant")) for d in DEFAULT_WEIGHTS]
    card = score(results)
    assert card.overall == 100 and card.outcome == "compliant" and not card.auto_approval_blocked
    assert abs(sum(DEFAULT_WEIGHTS.values()) - 1) < 1e-9
    assert [classify(s) for s in (95, 80, 65, 10)] == ["compliant", "minor_gaps", "significant_gaps", "non_compliant"]


def test_critical_mandatory_failure_blocks_auto_approval_even_with_high_score():
    results = [_result(d, *([_f(d, "compliant")] * 20)) for d in DEFAULT_WEIGHTS]
    results[2].findings.append(_f("security", "non_compliant", "critical", mandatory=True))
    card = score(results)
    assert card.overall >= 90
    assert card.auto_approval_blocked and card.outcome == "significant_gaps"


def test_not_applicable_findings_do_not_affect_score():
    card = score([_result("security", _f("security", "compliant"), _f("security", "not_applicable"))])
    assert card.overall == 100
