"""Regression tests for the tester findings: upload validation, token forgery and diagram extraction."""

import base64
import time
import zlib

import jwt
import pytest

from app.core.config import get_settings
from app.document_processing.extractor import is_connector_label
from app.document_processing.parsers import edges_from_text_lines
from app.integrations.document_intelligence import text_to_diagram
from tests.conftest import login

DRAWIO = b'<mxfile><diagram id="d"><mxGraphModel><root><mxCell id="0"/><mxCell id="1" parent="0"/><mxCell id="2" value="Orders API" vertex="1" parent="1"/></root></mxGraphModel></diagram></mxfile>'


async def _headers(client, email="ea.lead@demo.local"):
    token = (await client.post("/api/v1/auth/demo-login", json={"email": email})).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _claims(**over):
    now = int(time.time())
    return {"sub": "x", "email": "mallory@evil.test", "name": "M", "roles": ["Administrator"], "iss": "aea-demo", "iat": now, "exp": now + 3600, **over}


@pytest.mark.asyncio
async def test_forged_and_query_string_tokens_are_refused(client):
    for key in ("local-demo-only-not-a-secret", get_settings().demo_token_secret):
        forged = jwt.encode(_claims(), key, algorithm="HS256")
        assert (await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {forged}"})).status_code == 401
    real = (await _headers(client))["Authorization"].split()[1]
    assert (await client.get(f"/api/v1/auth/me?access_token={real}")).status_code == 401


@pytest.mark.asyncio
async def test_demo_token_roles_come_from_the_user_record(client):
    ea = await _headers(client)
    me = (await client.get("/api/v1/auth/me", headers=ea)).json()
    escalated = jwt.encode(_claims(sub=me["id"], email=me["email"]), get_settings().demo_token_secret, algorithm="HS256")
    me2 = (await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {escalated}"})).json()
    assert "Administrator" not in me2["roles"]


async def _upload(client, headers, name, data):
    arch = (await client.get("/api/v1/architectures", headers=headers)).json()["items"][0]
    return await client.post(f"/api/v1/architectures/{arch['id']}/documents", headers=headers, files={"file": (name, data, "application/octet-stream")})


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "name,data",
    [
        ("pom.xml", b"<project><name>pom</name></project>"),
        ("diagram.svg", b"<html><script>alert(document.domain)</script></html>"),
        ("logo.svg", b'<svg xmlns="http://www.w3.org/2000/svg"><rect onload="alert(1)"/></svg>'),
        ("invoice.php.png", b"\x89PNG\r\n\x1a\n" + b"<?php system($_GET['c']); ?>"),
        ("a\x01b.png", b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + b"\x00" * 40 + b"IEND\xaeB`\x82"),
        ("broken.drawio", b"<mxfile><diagram>"),
    ],
)
async def test_invalid_diagrams_are_rejected(client, name, data):
    r = await _upload(client, await _headers(client), name, data)
    assert r.status_code == 422, r.text


@pytest.mark.asyncio
async def test_decompression_bomb_is_rejected(client):
    c = zlib.compressobj(9, zlib.DEFLATED, -15)
    payload = c.compress(b"A" * (30 * 1024 * 1024)) + c.flush()
    bomb = b"<mxfile><diagram id='b'>" + base64.b64encode(payload) + b"</diagram></mxfile>"
    r = await _upload(client, await _headers(client), "bomb.drawio", bomb)
    assert r.status_code == 422 and "20 MB" in r.text


@pytest.mark.asyncio
async def test_duplicate_upload_is_refused(client):
    ea = await _headers(client)
    assert (await _upload(client, ea, "dup.drawio", DRAWIO)).status_code == 201
    assert (await _upload(client, ea, "dup-again.drawio", DRAWIO)).status_code == 409


def test_arrow_labels_are_not_components_and_ocr_edges_resolve():
    assert (
        is_connector_label("HTTPS")
        and is_connector_label("TDS / OIDC")
        and not is_connector_label("A to B")
        and not is_connector_label("Order to Cash Functions")
    )
    assert not is_connector_label("Azure SQL Database")
    d = text_to_diagram("Orders API (Container Apps) -> Azure SQL [TLS 1.2]", "ocr")
    edges_from_text_lines(d)
    assert [e.label for e in d.edges] == ["TLS 1.2"]


@pytest.mark.asyncio
async def test_ownership_download_role_admin_and_denied_audit(client):
    ea = await _headers(client)
    sa = await _headers(client, "solution.architect@demo.local")
    admin = await _headers(client, "admin@demo.local")
    arch = (
        await client.post("/api/v1/architectures", json={"name": "Owned by the EA lead", "domain": "R&D", "architecture_type": "solution"}, headers=ea)
    ).json()
    r = await client.patch(f"/api/v1/architectures/{arch['id']}", json={"description": "not mine"}, headers=sa)
    assert r.status_code == 403
    up = await client.post(f"/api/v1/architectures/{arch['id']}/documents", files={"file": ("own.drawio", DRAWIO, "application/xml")}, headers=ea)
    assert up.status_code == 201
    dl = await client.get(f"/api/v1/architectures/{arch['id']}/documents/{up.json()['id']}/content", headers=sa)
    assert dl.status_code == 200 and dl.content == DRAWIO and "attachment" in dl.headers["content-disposition"]

    url = "/api/v1/admin/users/auditor@demo.local/roles"
    assert (await client.put(url, json={"roles": ["Auditor", "ARB Reviewer"]}, headers=sa)).status_code == 403
    r = await client.put(url, json={"roles": ["Auditor", "ARB Reviewer"]}, headers=admin)
    assert r.status_code == 200 and set(r.json()["roles"]) == {"Auditor", "ARB Reviewer"}
    me = (await client.get("/api/v1/auth/me", headers=await _headers(client, "auditor@demo.local"))).json()
    assert "approval:decide" in me["permissions"]
    assert (await client.put(url, json={"roles": ["Auditor"]}, headers=admin)).status_code == 200
    assert (await client.put("/api/v1/admin/users/admin@demo.local/roles", json={"roles": ["Auditor"]}, headers=admin)).status_code == 422

    await client.post("/api/v1/auth/demo-login", json={"email": "nobody@demo.local"})
    logs = (await client.get("/api/v1/audit-logs", params={"actor": "nobody@demo.local"}, headers=admin)).json()["items"]
    assert any(e["action"] == "auth.failed" for e in logs)
    logs = (await client.get("/api/v1/audit-logs", params={"actor": "solution.architect@demo.local"}, headers=admin)).json()["items"]
    assert any(e["action"] == "access.denied" for e in logs)


def test_svg_arrows_become_connections():
    from app.document_processing.parsers import parse_svg

    svg = b"""<svg xmlns="http://www.w3.org/2000/svg">
<rect x="10" y="10" width="120" height="40"/><text x="20" y="35">Web App</text>
<rect x="300" y="10" width="120" height="40"/><text x="310" y="35">Orders API</text>
<line x1="130" y1="30" x2="300" y2="30" marker-end="url(#a)"/><text x="200" y="25">HTTPS</text>
</svg>"""
    d = parse_svg(svg)
    names = {s.element_id: s.label for s in d.shapes}
    assert [(names[e.source], names[e.target], e.label) for e in d.edges] == [("Web App", "Orders API", "HTTPS")]


@pytest.mark.asyncio
async def test_standard_retire_edit_and_bad_domain(client):
    admin = await _headers(client, "admin@demo.local")
    sec = await _headers(client, "security.architect@demo.local")
    body = {"standard_id": "QA-777", "name": "Retire me", "domain": "made_up_domain", "content": "x" * 40, "effective_date": "2026-01-01"}
    r = await client.post("/api/v1/standards", json=body, headers=admin)
    assert r.status_code == 422 and r.json()["error"]["details"]["allowed"]
    body["domain"] = "security"
    std = (await client.post("/api/v1/standards", json=body, headers=admin)).json()
    vid = std["versions"][0]["id"]
    assert (await client.post(f"/api/v1/standards/{std['id']}/versions/{vid}/approve", headers=sec)).status_code == 200
    r = await client.post(f"/api/v1/standards/{std['id']}/versions/{vid}/retire", headers=sec)
    assert r.status_code == 200 and r.json()["versions"][0]["approval_status"] == "retired"
    r = await client.patch(f"/api/v1/standards/{std['id']}", json={"owner": "Platform team", "severity": "critical"}, headers=admin)
    assert r.status_code == 200 and r.json()["severity"] == "critical"
    assert (await client.patch(f"/api/v1/standards/{std['id']}", json={"domain": "x"}, headers=admin)).status_code == 422


@pytest.mark.asyncio
async def test_document_version_and_reference_lookup(client):
    ea = await _headers(client)
    body = {"name": "Bad version", "domain": "R&D", "architecture_type": "solution", "document_version": "final"}
    assert (await client.post("/api/v1/architectures", json=body, headers=ea)).status_code == 422
    evs = (await client.get("/api/v1/evaluations", headers=ea)).json()["items"]
    if evs:
        r = await client.get(f"/api/v1/evaluations/{evs[0]['reference']}", headers=ea)
        assert r.status_code == 200 and r.json()["id"] == evs[0]["id"]


@pytest.mark.asyncio
async def test_bad_input_returns_4xx_with_reference(client):
    ea = await _headers(client)
    r = await client.post("/api/v1/auth/demo-login", json={"email": ["a"]})
    assert r.status_code == 422 and r.json()["error"]["correlation_id"]
    assert (await client.get("/api/v1/evaluations/does-not-exist/findings", headers=ea)).status_code == 404
    assert (await client.get("/api/v1/knowledge/search", params={"q": "tls", "top_k": -3}, headers=ea)).status_code == 422


async def test_html_standard_with_script_is_rejected(client):
    h = await login(client, "admin@demo.local")
    listing = (await client.get("/api/v1/standards", headers=h)).json()
    std = (listing["items"] if isinstance(listing, dict) else listing)[0]
    html = b"<html><body><h1>Encryption</h1><p>All data must be encrypted at rest with AES-256.</p><script>alert(1)</script></body></html>"
    r = await client.post(
        f"/api/v1/standards/{std['id']}/documents",
        data={"version": "9.1", "effective_date": "2026-01-01"},
        files={"file": ("std.html", html, "text/html")},
        headers=h,
    )
    assert r.status_code in (400, 422) and "scripts" in r.text


async def test_arb_queue_and_run_report_reflect_current_blockers(client):
    reviewer = await login(client, "arb.reviewer@demo.local")
    queue = (await client.get("/api/v1/reviews/pending", headers=reviewer)).json()
    for e in queue:
        findings = (await client.get(f"/api/v1/evaluations/{e['id']}/findings", headers=reviewer, params={"page_size": 200})).json()["items"]
        open_blockers = [
            f
            for f in findings
            if f["is_mandatory"]
            and f["severity"] == "critical"
            and f["evaluation_status"] == "non_compliant"
            and f["remediation_status"] not in ("waived", "resolved")
        ]
        assert e["auto_approval_blocked"] == bool(open_blockers)


async def test_risk_drilldown_matches_dashboard_risks(client):
    h = await login(client, "ea.lead@demo.local")
    risks = (await client.get("/api/v1/dashboard", headers=h)).json()["risk_counts"]
    crit = (await client.get("/api/v1/evaluations", headers=h, params={"risk": "critical", "page_size": 100})).json()["items"]
    assert bool(crit) == bool(risks["critical"])
    for e in crit:
        findings = (await client.get(f"/api/v1/evaluations/{e['id']}/findings", headers=h, params={"page_size": 200})).json()["items"]
        assert any(
            f["severity"] == "critical"
            and f["evaluation_status"] in ("non_compliant", "partially_compliant")
            and f["remediation_status"] not in ("waived", "resolved")
            for f in findings
        )
        assert "locked_reason" in (await client.get(f"/api/v1/evaluations/{e['id']}", headers=h)).json()
    assert (await client.get("/api/v1/evaluations", headers=h, params={"risk": "severe"})).status_code == 422


def test_active_content_variants_rejected():
    from app.document_processing.active_content import active_content as _active_content

    for bad in (
        b'<a href="jav&#x61;script:alert(1)">x</a>',
        b'<a href="java\tscript:alert(1)">x</a>',
        b"<svg/onload=alert(1)>",
        b'<a href="data:text/html;base64,xx">x</a>',
        b'<meta http-equiv="refresh" content="0;url=x">',
        b"<base href=//x><form><input type=password></form>",
        b"<frameset><frame src=x></frameset>",
        b"<applet code=x>",
        b"# Title\n<script>alert(1)</script>",
    ):
        assert _active_content(bad), bad
    assert not _active_content(b"<h1>Standard</h1><p>Use TLS 1.2; data: classified.</p><a href='https://x'>link</a>")


def test_dashed_border_becomes_zone_box():
    from app.document_processing.parsers import _dashed_boxes

    segs = []
    for x in range(100, 300, 8):
        segs += [{"x0": x, "x1": x + 4, "top": 50, "bottom": 50}, {"x0": x, "x1": x + 4, "top": 200, "bottom": 200}]
    for y in range(50, 200, 8):
        segs += [{"x0": 100, "x1": 100, "top": y, "bottom": y + 4}, {"x0": 300, "x1": 300, "top": y, "bottom": y + 4}]
    assert _dashed_boxes(segs) == [[100, 50, 200, 150]]
    elbow = [s for s in segs if (s["top"] == s["bottom"] == 50) or s["x0"] == 300]
    assert _dashed_boxes(elbow) == []


def test_active_content_real_tags_and_links_only():
    from app.document_processing.active_content import active_content as _active_content

    for bad, md in (
        (b"\xff\xfe" + "<p>x</p><script>alert(1)</script>".encode("utf-16-le"), False),
        ("<p>x</p><script>alert(1)</script>".encode("utf-16-le"), False),
        (b'<a href="data:image/svg+xml;base64,xx">x</a>', False),
        (b"# Title\n<script>alert(1)</script>", True),
        (b"[x](javascript:alert(1))", True),
        (b"[x](jav&#x61;script:alert(1))", True),
    ):
        assert _active_content(bad, markdown=md), bad
    assert not _active_content(b"- JavaScript: ES2022 or later\n- Never use `<form>` or `<script>` in pages\n```\n<script>x</script>\n```\n", markdown=True)
    assert not _active_content(b"<p>JavaScript: ES2022 or later.</p><p>Do not use &lt;form&gt; or &lt;script&gt; tags.</p><img src='data:image/png;base64,xx'>")


def test_downgraded_standard_caps_findings_before_scoring():
    from types import SimpleNamespace

    from app.agents.consolidator import apply_standard_settings

    class F(SimpleNamespace):
        def model_copy(self, update):
            return F(**{**vars(self), **update})

    r = SimpleNamespace(findings=[F(standard_id="SEC-001", severity="critical", is_mandatory=True), F(standard_id="X-1", severity="high", is_mandatory=True)])
    apply_standard_settings([r], {"SEC-001": ("low", "optional")})
    assert (r.findings[0].severity, r.findings[0].is_mandatory) == ("low", False)
    assert (r.findings[1].severity, r.findings[1].is_mandatory) == ("high", True)
