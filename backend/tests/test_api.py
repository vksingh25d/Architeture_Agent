import io
import struct
import zlib

from app.integrations.malware import EICAR
from tests.conftest import login, wait_for


def _png_with_manifest(text: str) -> bytes:
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
        + chunk(b"tEXt", b"aea-manifest\x00" + text.encode())
        + chunk(b"IEND", b"")
    )


async def test_health_and_correlation_id(client):
    r = await client.get("/health", headers={"x-correlation-id": "abc-123"})
    assert r.status_code == 200 and r.headers["x-correlation-id"] == "abc-123"
    assert r.headers["x-content-type-options"] == "nosniff"


async def test_auth_required_and_rbac(client):
    assert (await client.get("/api/v1/architectures")).status_code == 401
    assert (await client.get("/api/v1/architectures", headers={"Authorization": "Bearer junk"})).status_code == 401
    auditor = await login(client, "auditor@demo.local")
    r = await client.post("/api/v1/architectures", json={"name": "x" * 5, "domain": "R&D", "architecture_type": "solution"}, headers=auditor)
    assert r.status_code == 403 and r.json()["error"]["code"] == "forbidden"


async def test_validation_errors_are_structured(client):
    h = await login(client, "solution.architect@demo.local")
    r = await client.post("/api/v1/architectures", json={"name": "a", "domain": "R&D", "architecture_type": "nope"}, headers=h)
    assert r.status_code == 422 and r.json()["error"]["code"] == "validation_failed"


async def test_full_workflow_upload_evaluate_review_approve_report(client):
    sa = await login(client, "solution.architect@demo.local")
    arb = await login(client, "arb.reviewer@demo.local")
    sec = await login(client, "security.architect@demo.local")
    templates = (await client.get("/api/v1/templates", headers=sa)).json()
    tpl = next(t for t in templates if t["code"] == "SOLUTION")
    arch = (
        await client.post(
            "/api/v1/architectures",
            headers=sa,
            json={
                "name": "Test Portal",
                "domain": "R&D",
                "architecture_type": "solution",
                "template_id": tpl["id"],
                "business_owner": "Owner",
                "solution_architect": "solution.architect@demo.local",
                "technology_stack": ["AKS"],
                "environment": "prod",
            },
        )
    ).json()
    # rejected uploads
    bad_ext = await client.post(f"/api/v1/architectures/{arch['id']}/documents", headers=sa, files={"file": ("x.exe", b"MZ..", "application/octet-stream")})
    assert bad_ext.status_code == 422
    spoof = await client.post(f"/api/v1/architectures/{arch['id']}/documents", headers=sa, files={"file": ("x.pdf", b"not a pdf", "application/pdf")})
    assert spoof.status_code == 422
    infected = await client.post(
        f"/api/v1/architectures/{arch['id']}/documents", headers=sa, files={"file": ("x.svg", b"<svg>" + EICAR + b"</svg>", "image/svg+xml")}
    )
    assert infected.status_code == 422 and "malware" in infected.json()["error"]["message"]
    # evaluation without a clean document is refused
    no_doc = await client.post(f"/api/v1/architectures/{arch['id']}/evaluations", headers=sa)
    assert no_doc.status_code == 409, no_doc.text
    png = _png_with_manifest(
        "User Browser -> Application Gateway WAF [HTTPS]\nApplication Gateway WAF -> Web App [HTTPS]\nWeb App -> Azure SQL Database (public access) [SQL]"
    )
    up = await client.post(f"/api/v1/architectures/{arch['id']}/documents", headers=sa, files={"file": ("diagram.png", png, "image/png")})
    assert up.status_code == 201 and up.json()["malware_scan_status"] == "clean"
    ev = (await client.post(f"/api/v1/architectures/{arch['id']}/evaluations", headers=sa, json={"idempotency_key": "k-1"})).json()
    again = (await client.post(f"/api/v1/architectures/{arch['id']}/evaluations", headers=sa, json={"idempotency_key": "k-1"})).json()
    assert again["id"] == ev["id"]
    status = await wait_for(client, sa, ev["id"])
    assert status["status"] == "completed", status
    detail = (await client.get(f"/api/v1/evaluations/{ev['id']}", headers=sa)).json()
    assert detail["canonical_model"]["components"] and len(detail["scores"]) == 8
    assert {x["status"] for x in detail["agent_executions"]} <= {"completed", "skipped"}
    assert detail["auto_approval_blocked"] is True
    findings = (await client.get(f"/api/v1/evaluations/{ev['id']}/findings?severity=critical&evaluation_status=non_compliant", headers=sa)).json()["items"]
    blocker = next(f for f in findings if f["is_mandatory"])
    full = (await client.get(f"/api/v1/findings/{blocker['id']}", headers=sa)).json()
    assert full["evidence"] and full["recommendations"]
    # approval blocked until waiver
    r = await client.post(f"/api/v1/evaluations/{ev['id']}/approvals", headers=arb, json={"decision": "approved", "comments": "Looks fine"})
    assert r.status_code == 409
    # submitter cannot approve; architect review is audited
    assert (
        await client.post(f"/api/v1/findings/{blocker['id']}/review", headers=sec, json={"decision": "accepted", "comment": "Confirmed"})
    ).status_code == 200
    for f in findings:
        if f["is_mandatory"]:
            w = (
                await client.post(
                    "/api/v1/waivers",
                    headers=sa,
                    json={"finding_id": f["id"], "reason": "Migration planned next quarter", "owner": "Owner", "expiry_date": "2099-01-01"},
                )
            ).json()
            assert (
                await client.post(f"/api/v1/waivers/{w['id']}/decision", headers=sa, json={"decision": "approved", "comment": "Self approval"})
            ).status_code == 403
            assert (
                await client.post(f"/api/v1/waivers/{w['id']}/decision", headers=arb, json={"decision": "approved", "comment": "Accepted risk"})
            ).status_code == 200
    r = await client.post(
        f"/api/v1/evaluations/{ev['id']}/approvals",
        headers=arb,
        json={"decision": "approved_with_conditions", "comments": "Fix DB", "conditions": ["Private endpoint by Q3"]},
    )
    assert r.status_code == 201, r.text
    for fmt, ctype in (("pdf", "application/pdf"), ("xlsx", "spreadsheet"), ("html", "text/html"), ("json", "application/json")):
        rep = await client.get(f"/api/v1/evaluations/{ev['id']}/report?format={fmt}", headers=arb)
        assert rep.status_code == 200 and ctype in rep.headers["content-type"]
    audit = (await client.get(f"/api/v1/audit-logs?entity_id={ev['id']}", headers=arb)).json()["items"]
    assert {"evaluation.started", "evaluation.completed", "approval.approved_with_conditions"} <= {a["action"] for a in audit}
    dash = (await client.get("/api/v1/dashboard", headers=sa)).json()
    assert dash["totals"]["completed"] >= 1 and dash["domain_compliance"]


async def test_knowledge_search_and_standard_versioning(client):
    ea = await login(client, "ea.lead@demo.local")
    r = (await client.get("/api/v1/knowledge/search?q=private endpoints public network access", headers=ea)).json()
    assert r["results"] and r["results"][0]["citation"]
    std = (
        await client.post(
            "/api/v1/standards",
            headers=ea,
            json={
                "standard_id": "TST-001",
                "name": "Test std",
                "domain": "security",
                "content": "All test widgets must use quantum-safe encryption everywhere.",
                "effective_date": "2025-01-01",
                "approval_status": "draft",
            },
        )
    ).json()
    assert "id" in std, std
    md = io.BytesIO(b"# v1.1\n\nTest widgets must use quantum-safe encryption and hardware attestation.")
    r = await client.post(
        f"/api/v1/standards/{std['id']}/documents",
        headers=ea,
        data={"version": "1.1", "effective_date": "2025-06-01", "approval_status": "draft"},
        files={"file": ("std.md", md, "text/markdown")},
    )
    assert r.status_code == 201, r.text
    admin_token = (await client.post("/api/v1/auth/demo-login", json={"email": "admin@demo.local"})).json()["access_token"]
    admin = {"Authorization": f"Bearer {admin_token}"}
    for v in r.json()["versions"]:
        url = f"/api/v1/standards/{std['id']}/versions/{v['id']}/approve"
        assert (await client.post(url, headers=ea)).status_code == 403
        ap = await client.post(url, headers=admin)
        assert ap.status_code == 200, ap.text
    assert ap.json()["version"] == "1.1"
    hits = (await client.get("/api/v1/knowledge/search?q=quantum-safe hardware attestation", headers=ea)).json()["results"]
    assert hits[0]["standard_id"] == "TST-001" and hits[0]["version"] == "1.1"
