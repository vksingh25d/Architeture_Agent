from tests.conftest import login, wait_for


async def test_specification_paths(client):
    h = await login(client, "ea.lead@demo.local")
    ev = (await client.get("/api/v1/evaluations", headers=h)).json()["items"][0]
    await wait_for(client, h, ev["id"])
    agents = await client.get(f"/api/v1/evaluations/{ev['id']}/agents", headers=h)
    assert agents.status_code == 200 and agents.json()
    xlsx = await client.get(f"/api/v1/reports/{ev['id']}/excel", headers=h)
    assert xlsx.status_code == 200 and "spreadsheetml" in xlsx.headers["content-type"]
    assert (await client.get(f"/api/v1/reports/{ev['id']}/doc", headers=h)).status_code == 422
    arch = (await client.get(f"/api/v1/architectures/{ev['architecture_id']}", headers=h)).json()
    for doc in arch.get("documents", [])[:1]:
        assert (await client.get(f"/api/v1/documents/{doc['id']}", headers=h)).json()["id"] == doc["id"]
        assert (await client.get(f"/api/v1/documents/{doc['id']}/preview", headers=h)).status_code == 200
    assert (await client.get("/api/v1/documents/missing", headers=h)).status_code == 404
    assert (await client.get("/api/v1/evaluations", headers=h, params={"gap_domain": "security"})).status_code == 200
    assert (await client.get("/api/v1/evaluations", headers=h, params={"month": "2026-13"})).status_code == 422
