from app.document_processing.extractor import apply_answers
from app.schemas.canonical import CanonicalArchitecture, Clarification, Component
from tests.conftest import login, wait_for
from tests.test_api import _png_with_manifest


def test_answer_reclassifies_element_and_closes_its_clarification():
    model = CanonicalArchitecture(
        architecture_id="A",
        components=[Component(id="COMP-001", name="Widget Box", type="unknown", confidence=0.3, needs_clarification=True)],
        clarifications=[Clarification(element_ref="COMP-001", question="What is 'Widget Box' (technology and role)?", reason="unmapped")],
        unknown_elements=["Widget Box"],
    )
    out = apply_answers(model, {"widget box": {"answer": "Azure SQL Database holding report data"}})
    comp = out.components[0]
    assert not out.clarifications and not out.unknown_elements
    assert not comp.needs_clarification and comp.type != "unknown"
    assert comp.properties["clarification"] == "Azure SQL Database holding report data"


async def test_clarification_answer_is_saved_and_cleared(client):
    sa = await login(client, "solution.architect@demo.local")
    auditor = await login(client, "auditor@demo.local")
    arch = (
        await client.post(
            "/api/v1/architectures",
            headers=sa,
            json={
                "name": "Clarified",
                "domain": "R&D",
                "architecture_type": "solution",
                "business_owner": "O",
                "solution_architect": "solution.architect@demo.local",
            },
        )
    ).json()
    url = f"/api/v1/architectures/{arch['id']}/clarifications"
    r = await client.put(url, headers=sa, json={"element": "Widget Box", "answer": "Azure SQL"})
    assert r.status_code == 200 and r.json()["clarification_answers"]["widget box"]["answer"] == "Azure SQL"
    assert (await client.put(url, headers=auditor, json={"element": "Widget Box", "answer": "x"})).status_code == 403
    r = await client.put(url, headers=sa, json={"element": "Widget Box", "answer": ""})
    assert r.json()["clarification_answers"] == {}


async def test_duplicate_weight_keys_are_named(client):
    ea = await login(client, "ea.lead@demo.local")
    tpl = next(t for t in (await client.get("/api/v1/templates", headers=ea)).json() if t["code"] == "SOLUTION")
    r = await client.post(
        f"/api/v1/templates/{tpl['id']}/versions",
        headers=ea,
        json={"version": "9.9", "effective_from": "2027-01-01", "scoring_weights": {"Template": 0.5, "template": 0.5}},
    )
    assert r.status_code == 422, r.text
    assert "Duplicate scoring weight keys" in r.json()["error"]["message"] and "template" in r.json()["error"]["message"]


async def test_answered_clarification_is_applied_on_rerun(client):
    sa = await login(client, "solution.architect@demo.local")
    tpl = next(t for t in (await client.get("/api/v1/templates", headers=sa)).json() if t["code"] == "SOLUTION")
    body = {
        "name": "Widget run",
        "domain": "R&D",
        "architecture_type": "solution",
        "template_id": tpl["id"],
        "business_owner": "O",
        "solution_architect": "solution.architect@demo.local",
    }
    arch = (await client.post("/api/v1/architectures", headers=sa, json=body)).json()
    png = _png_with_manifest("User Browser -> Web App [HTTPS]\nWeb App -> Widget Box [HTTPS]")
    await client.post(f"/api/v1/architectures/{arch['id']}/documents", headers=sa, files={"file": ("d.png", png, "image/png")})

    async def run(key):
        ev = (await client.post(f"/api/v1/architectures/{arch['id']}/evaluations", headers=sa, json={"idempotency_key": key})).json()
        assert (await wait_for(client, sa, ev["id"]))["status"] == "completed"
        return (await client.get(f"/api/v1/evaluations/{ev['id']}", headers=sa)).json()["canonical_model"]

    first = await run("w-1")
    ref = next(c["id"] for c in first["components"] if c["name"] == "Widget Box")
    assert any(q["element_ref"] == ref for q in first["clarifications"])
    await client.put(
        f"/api/v1/architectures/{arch['id']}/clarifications", headers=sa, json={"element": "Widget Box", "answer": "Azure SQL Database for reports"}
    )
    second = await run("w-2")
    widget = next(c for c in second["components"] if c["name"] == "Widget Box")
    assert not any(q["element_ref"] == widget["id"] for q in second["clarifications"])
    assert widget["type"] != "unknown" and not widget["needs_clarification"]
