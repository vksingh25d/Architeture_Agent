import asyncio
import time

import pytest

from app.document_processing import active_content as ac
from tests.active_content_cases import CASES, body
from tests.conftest import login


def _is_md(fname: str) -> bool:
    return fname.rsplit(".", 1)[1].lower() in ("md", "markdown")


def _upload(case: tuple) -> dict:
    return {"file": (case[1], body(case), "text/markdown" if _is_md(case[1]) else "text/html")}


async def _standard(client) -> tuple[dict, str]:
    admin = await login(client, "admin@demo.local")
    found = (await client.get("/api/v1/standards", headers=admin)).json()
    return admin, (found["items"] if isinstance(found, dict) else found)[-1]["id"]


@pytest.mark.parametrize("case", CASES, ids=[c[0] for c in CASES])
def test_active_content_matches_browser_parsing(case):
    assert ac.active_content(body(case), markdown=_is_md(case[1])) is (case[3] == "reject")


async def test_upload_endpoint_judges_every_case(client):
    admin, pk = await _standard(client)
    wrong = []
    for i, case in enumerate(CASES):
        r = await client.post(
            f"/api/v1/standards/{pk}/documents", headers=admin, data={"version": f"7.{i + 1}", "effective_date": "2027-01-01"}, files=_upload(case)
        )
        got = "reject" if r.status_code == 422 and "cannot contain" in r.text else "accept" if r.status_code == 201 else f"{r.status_code} {r.text[:150]}"
        if got != case[3]:
            wrong.append((case[0], got))
    assert not wrong


async def test_slow_markdown_does_not_stall_the_server(client, monkeypatch):
    monkeypatch.setattr(ac, "SCAN_TIMEOUT_SECONDS", 3.0)
    admin, pk = await _standard(client)
    upload = asyncio.create_task(
        client.post(
            f"/api/v1/standards/{pk}/documents",
            headers=admin,
            data={"version": "6.1", "effective_date": "2027-01-01"},
            files={"file": ("dos.md", b"[" * 600_000, "text/markdown")},
        )
    )
    await asyncio.sleep(1.0)
    start = time.monotonic()
    other = await client.get("/api/v1/standards", headers=admin)
    assert other.status_code == 200 and time.monotonic() - start < 1.0 and not upload.done()
    r = await upload
    assert r.status_code == 422 and "too complex" in r.json()["error"]["message"]
