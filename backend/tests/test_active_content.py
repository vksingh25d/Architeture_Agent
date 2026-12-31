import asyncio
import time

import pytest

from app.document_processing import active_content as ac
from tests.active_content_cases import CASES, body
from tests.conftest import login

CLEAN_ROW = "<h2 id=s{0}>Section {0}</h2><p class=MsoNormal>Paragraph {0} of the standard with <b>bold</b> text.</p><table><tr><td>SEC-{0}</td><td>TLS 1.2 or higher.</td></tr></table>"


def _is_md(fname: str) -> bool:
    return fname.rsplit(".", 1)[1].lower() in ("md", "markdown")


def _clean_html(mb: float) -> bytes:
    rows = int(mb * 1_048_576 / len(CLEAN_ROW.format(10000)))
    return (
        "<html><head><meta charset=utf-8><title>Catalogue</title></head><body>" + "".join(CLEAN_ROW.format(i) for i in range(rows)) + "</body></html>"
    ).encode()


async def _standard(client, email: str = "admin@demo.local") -> tuple[dict, str]:
    headers = await login(client, email)
    found = (await client.get("/api/v1/standards", headers=headers)).json()
    return headers, (found["items"] if isinstance(found, dict) else found)[-1]["id"]


async def _upload(client, headers, pk, version, name, content):
    return await client.post(
        f"/api/v1/standards/{pk}/documents",
        headers=headers,
        data={"version": version, "effective_date": "2027-01-01"},
        files={"file": (name, content, "text/markdown" if _is_md(name) else "text/html")},
    )


@pytest.mark.parametrize("case", CASES, ids=[c[0] for c in CASES])
def test_active_content_matches_browser_parsing(case):
    assert ac.active_content(body(case), markdown=_is_md(case[1])) is (case[3] == "reject")


async def test_upload_endpoint_judges_every_case(client):
    admin, pk = await _standard(client)
    wrong = []
    for i, case in enumerate(CASES):
        r = await _upload(client, admin, pk, f"7.{i + 1}", case[1], body(case))
        got = "reject" if r.status_code == 422 and "cannot contain" in r.text else "accept" if r.status_code == 201 else f"{r.status_code} {r.text[:150]}"
        if got != case[3]:
            wrong.append((case[0], got))
    assert not wrong


def test_clean_html_up_to_the_size_limit_is_checked_quickly():
    doc = _clean_html(19.5)
    start = time.monotonic()
    assert not ac.active_content(doc)
    assert time.monotonic() - start < ac.SCAN_TIMEOUT_SECONDS


async def test_clean_3mb_html_uploads(client):
    admin, pk = await _standard(client)
    start = time.monotonic()
    r = await _upload(client, admin, pk, "6.3", "catalogue.html", _clean_html(3))
    assert r.status_code == 201, r.text[:200]
    assert time.monotonic() - start < 10


async def test_unfinished_check_is_refused_as_too_complex(client, monkeypatch):
    monkeypatch.setattr(ac, "SCAN_TIMEOUT_SECONDS", 0.01)
    monkeypatch.setattr(ac, "SCAN_SECONDS_PER_MB", 0.0)
    admin, pk = await _standard(client)
    r = await _upload(client, admin, pk, "6.4", "tls.md", b"# TLS\n\nAll endpoints must use TLS 1.2 or higher.\n")
    assert r.status_code == 422 and "too complex" in r.json()["error"]["message"]


async def test_brackets_markdown_does_not_stall_the_server(client):
    admin, pk = await _standard(client)
    upload = asyncio.create_task(_upload(client, admin, pk, "6.1", "dos.md", b"[" * 600_000))
    await asyncio.sleep(0.2)
    start = time.monotonic()
    other = await client.get("/api/v1/standards", headers=admin)
    assert other.status_code == 200 and time.monotonic() - start < 1.0
    assert (await upload).status_code in (201, 422)


async def test_one_user_cannot_hold_every_scan_slot(client, monkeypatch):
    real = ac._run_child

    async def slow_for_brackets(data, markdown, timeout):
        if data.startswith(b"[[["):
            await asyncio.sleep(2)
            raise ac.ScanTooComplex
        return await real(data, markdown, timeout)

    monkeypatch.setattr(ac, "_run_child", slow_for_brackets)
    admin, pk = await _standard(client)
    other, _ = await _standard(client, "security.architect@demo.local")
    bombs = [asyncio.create_task(_upload(client, admin, pk, f"5.{i + 1}", f"b{i}.md", b"[" * 1000)) for i in range(6)]
    await asyncio.sleep(0.1)
    start = time.monotonic()
    r = await _upload(client, other, pk, "5.9", "tls.html", b"<html><body><h1>TLS</h1><p>All endpoints must use TLS 1.2 or higher.</p></body></html>")
    assert r.status_code == 201 and time.monotonic() - start < 1.9
    assert all(b.status_code == 422 for b in await asyncio.gather(*bombs))


X5 = (
    b'<html><head><meta charset="iso-2022-jp"><title>TLS</title></head><body><p>Legacy labels: '
    + b" ".join(b"charset=aa%d" % i for i in range(1, 7))
    + b'</p><h1>\x1b$B$3$s$K$A$O\x1b(B</h1><img src=x o\x1b(Bnerror="alert(1)"></body></html>'
)
DECOYS = b" ".join(b"charset=" + c for c in (b"big5", b"euc-kr", b"gbk", b"shift_jis", b"euc-jp", b"gb18030", b"windows-1252", b"koi8-r"))


def test_decoy_charset_labels_do_not_hide_an_iso_2022_jp_reading():
    assert any("onerror" in t for t in ac._readings(X5))
    assert any("onerror" in t for t in ac._readings(X5.replace(b"charset=aa1", DECOYS)))


async def test_decoy_charset_labels_are_refused_at_upload(client):
    admin, pk = await _standard(client)
    for i, data in enumerate((X5, X5.replace(b"charset=aa1", DECOYS)), start=1):
        r = await _upload(client, admin, pk, f"7.{i}", "x5.html", data)
        assert r.status_code == 422, r.text[:200]


async def test_upload_counts_chunks_and_detail_previews_only_the_shown_version(client, monkeypatch):
    from app.api.v1 import catalog

    admin, pk = await _standard(client)
    page = b"<html><body>" + b"".join(b"<p>Rule %d: use TLS 1.2 and private endpoints.</p>" % i for i in range(300)) + b"</body></html>"
    r = await _upload(client, admin, pk, "7.9", "big.html", page)
    assert r.status_code == 201, r.text[:200]
    added = next(v for v in r.json()["versions"] if v["version"] == "7.9")
    assert added["chunk_count"] > 1 and "content" not in added
    listed = (await client.get("/api/v1/standards", headers=admin)).json()
    assert all("content" not in v and "current_content" not in s for s in listed for v in s["versions"])
    monkeypatch.setattr(catalog, "CONTENT_PREVIEW_CHARS", 40)
    detail = (await client.get(f"/api/v1/standards/{pk}", headers=admin)).json()
    assert len(detail["current_content"]) == 40 < detail["current_content_length"] and detail["current_content_truncated"]
    assert all("content" not in v for v in detail["versions"])


async def test_unreadable_upload_is_refused(client):
    admin, pk = await _standard(client)
    r = await client.post(
        f"/api/v1/standards/{pk}/documents",
        headers=admin,
        data={"version": "7.8", "effective_date": "2027-01-01"},
        files={"file": ("broken.pdf", b"%PDF-1.7 not really a pdf", "application/pdf")},
    )
    assert r.status_code == 422 and "could not be read" in r.text


async def test_detail_without_a_current_version_previews_the_highest_and_flags_truncation(client, monkeypatch):
    from app.api.v1 import catalog

    admin = await login(client, "admin@demo.local")
    text = "🔒 Encrypt data at rest. " * 4
    r = await client.post(
        "/api/v1/standards",
        headers=admin,
        json={"standard_id": "SEC-777", "name": "Emoji draft", "domain": "security", "content": text, "effective_date": "2027-01-01", "version": "10.0"},
    )
    assert r.status_code == 201, r.text[:200]
    pk = r.json()["id"]
    assert (await _upload(client, admin, pk, "9.0", "older.md", b"# Older draft\nUse TLS 1.2 everywhere.")).status_code == 201
    monkeypatch.setattr(catalog, "CONTENT_PREVIEW_CHARS", len(text) - 1)
    detail = (await client.get(f"/api/v1/standards/{pk}", headers=admin)).json()
    assert detail["current_content"] == text[:-1] and detail["current_content_length"] == len(text) and detail["current_content_truncated"]
    monkeypatch.setattr(catalog, "CONTENT_PREVIEW_CHARS", len(text))
    detail = (await client.get(f"/api/v1/standards/{pk}", headers=admin)).json()
    assert detail["current_content"] == text and not detail["current_content_truncated"]


async def test_office_file_that_unpacks_past_the_limit_is_refused_quickly(client):
    import io
    import zipfile

    from app.knowledge_base import ingest

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml", b"<w:p/>" * (ingest.MAX_UNPACKED_BYTES // 6 + 1))
    data = buf.getvalue()
    with pytest.raises(ingest.UnreadableDocument, match="unpacks to more than 40 MB"):
        ingest.extract_text("bomb.docx", data)
    admin, pk = await _standard(client)
    start = time.monotonic()
    r = await client.post(
        f"/api/v1/standards/{pk}/documents",
        headers=admin,
        data={"version": "7.7", "effective_date": "2027-01-01"},
        files={"file": ("bomb.docx", data, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
    )
    assert r.status_code == 422 and "unpacks to more than 40 MB" in r.text and time.monotonic() - start < 10


async def test_child_process_indexing_builds_the_same_chunks():
    from datetime import date

    from app.knowledge_base import index as ix

    text = "\n\n".join(f"Rule {i}: TLS 1.2 TLS and private endpoints ✓ for zone-{i % 7}." for i in range(400))
    args = ("SEC-901", "Transport", "security", "1.0", date(2024, 1, 1), "approved")
    expected = ix.LocalHybridIndex().build_chunks(*args, text)
    assert ix.LocalHybridIndex.make_chunks(*args, ix._unpack(await ix._build_in_child("Transport", text, "tester"))) == expected
    for c in expected.values():
        tokens = ix.tokenize(f"Transport {c.text}")
        assert c.token_count == len(tokens) and c.tokens.count(" tls ") == tokens.count("tls") > 0


async def test_large_approved_version_is_indexed_in_a_child_and_searchable(client, monkeypatch):
    from datetime import date

    from app.knowledge_base import index as ix

    monkeypatch.setattr(ix, "IN_PROCESS_MAX_CHARS", 0)
    author, pk = await _standard(client, "security.architect@demo.local")
    body = b"# Zebra control\n\n" + b"\n\n".join(b"Zebracontrol %d: rotate keys every 90 days." % i for i in range(300))
    r = await _upload(client, author, pk, "7.6", "zebra.md", body)
    assert r.status_code == 201, r.text[:200]
    v = next(v for v in r.json()["versions"] if v["version"] == "7.6")
    admin = await login(client, "admin@demo.local")
    r = await client.post(f"/api/v1/standards/{pk}/versions/{v['id']}/approve", headers=admin)
    assert r.status_code == 200, r.text[:200]
    assert next(x for x in r.json()["versions"] if x["version"] == "7.6")["chunk_count"] == v["chunk_count"]
    hits = ix.get_index().search("zebracontrol rotate keys", as_of=date(2027, 1, 2))
    assert hits and hits[0].chunk.version == "7.6"


def test_version_text_is_stored_after_the_other_columns():
    from sqlalchemy.dialects import sqlite
    from sqlalchemy.schema import CreateTable

    from app.models.entities import StandardVersion

    ddl = str(CreateTable(StandardVersion.__table__).compile(dialect=sqlite.dialect()))
    assert ddl.index("content TEXT") > ddl.index("approval_status") > ddl.index("chunk_count")
