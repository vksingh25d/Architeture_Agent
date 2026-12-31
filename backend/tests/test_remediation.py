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
    assert is_connector_label("HTTPS") and is_connector_label("TDS / OIDC") and is_connector_label("A to B")
    assert not is_connector_label("Azure SQL Database")
    d = text_to_diagram("Orders API (Container Apps) -> Azure SQL [TLS 1.2]", "ocr")
    edges_from_text_lines(d)
    assert [e.label for e in d.edges] == ["TLS 1.2"]
