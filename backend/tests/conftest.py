import os
import tempfile

_tmp = tempfile.mkdtemp(prefix="aea-test-")
os.environ["AEA_DATABASE_URL"] = f"sqlite+aiosqlite:///{_tmp}/test.db"
os.environ["AEA_DATA_DIR"] = _tmp
os.environ["AEA_RATE_LIMIT_PER_MINUTE"] = "100000"

import asyncio  # noqa: E402

import httpx  # noqa: E402
import pytest  # noqa: E402

from app.main import app  # noqa: E402


@pytest.fixture(scope="session")
async def client():
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
            yield c


async def login(client, email: str) -> dict:
    r = await client.post("/api/v1/auth/demo-login", json={"email": email})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


async def wait_for(client, headers, evaluation_id, timeout=60):
    for _ in range(timeout * 4):
        r = await client.get(f"/api/v1/evaluations/{evaluation_id}/status", headers=headers)
        if r.json()["status"] in ("completed", "failed", "cancelled"):
            return r.json()
        await asyncio.sleep(0.25)
    raise AssertionError("evaluation did not finish")


def pytest_collection_modifyitems(items):
    """Run every async test on the session loop so the in-process evaluation worker started by the app keeps running."""
    import pytest_asyncio

    marker = pytest.mark.asyncio(loop_scope="session")
    for item in items:
        if pytest_asyncio.is_async_test(item):
            item.add_marker(marker, append=False)
