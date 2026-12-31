from datetime import date

from app.document_processing.classifier import classify, detect_protocol
from app.document_processing.extractor import normalize
from app.document_processing.parsers import parse_drawio, parse_svg
from app.knowledge_base.index import LocalHybridIndex
from app.seed.diagrams import DEMO_ARCHITECTURES


def test_drawio_extraction_preserves_traceability_and_confidence():
    raw = parse_drawio(DEMO_ARCHITECTURES[0]["diagram"]())
    model = normalize(raw, "ARCH-T", "doc-1")
    names = {c.name for c in model.components}
    assert "Microsoft Entra ID" in names
    sql = next(c for c in model.components if c.name.startswith("Azure SQL"))
    assert sql.type == "database" and sql.properties["private_endpoint"] is True and sql.source.element_id == "sql" and sql.source.bbox
    assert sql.zone == "Data subnet zone"
    assert all(0 <= c.confidence <= 1 for c in model.components)
    assert any(c.protocol == "AMQPS" for c in model.connections)
    assert model.deployment_zones and model.extraction_confidence > 0.7


def test_svg_extraction_with_arrow_annotations():
    svg = b'<svg xmlns="http://www.w3.org/2000/svg"><title>T</title><text x="1" y="2">Web App</text><text x="5" y="6">Azure SQL Database</text><text>Web App -> Azure SQL Database [TLS 1.2]</text></svg>'
    raw = parse_svg(svg)
    from app.document_processing.parsers import edges_from_text_lines

    edges_from_text_lines(raw)
    model = normalize(raw, "A", None)
    assert len(model.components) == 2 and len(model.connections) == 1 and model.connections[0].encrypted is True


def test_unknown_labels_trigger_clarification():
    from app.document_processing.parsers import RawDiagram, RawShape

    model = normalize(RawDiagram(method="t", shapes=[RawShape("x", "Zorblax 9000")]), "A")
    assert model.components[0].type == "unknown" and model.clarifications


def test_classifier_and_protocols():
    assert classify("Azure Key Vault")[0] == "key_vault"
    assert classify("API Management")[0] == "api_management"
    assert detect_protocol("HTTPS OAuth") == "HTTPS" and detect_protocol("plain") is None


def test_hybrid_search_filters_by_approval_effective_date_and_latest_version():
    idx = LocalHybridIndex()
    idx.upsert_standard("SEC-002", "Isolation", "security", "1.0", date(2024, 1, 1), "approved", "Databases must disable public network access.")
    idx.upsert_standard(
        "SEC-002", "Isolation", "security", "2.0", date(2024, 6, 1), "approved", "Databases must use private endpoints and disable public network access."
    )
    idx.upsert_standard("SEC-009", "Draft", "security", "1.0", date(2024, 1, 1), "draft", "Draft databases public network rule.")
    idx.upsert_standard("FUT-001", "Future", "security", "1.0", date(2099, 1, 1), "approved", "Future databases public network rule.")
    hits = idx.search("database public network access", top_k=5)
    assert hits and {h.chunk.standard_id for h in hits} == {"SEC-002"}
    assert all(h.chunk.version == "2.0" for h in hits)
    assert hits[0].citation().startswith("SEC-002 v2.0")
    assert idx.search("database public network", domains=["cost"]) == []


def test_long_documents_pack_short_paragraphs():
    from app.knowledge_base.index import chunk_text

    short = "\n\n".join(f"Heading {i}" for i in range(5))
    assert chunk_text(short) == [f"Heading {i}" for i in range(5)]
    long = "\n\n".join(f"Section {i} must use TLS 1.2" for i in range(1000))
    chunks = chunk_text(long)
    assert len(chunks) < 60 and all(len(c.split()) <= 120 for c in chunks)
    assert " ".join(chunks).split() == long.split()


def test_html_text_skips_styles_and_keeps_inline_text():
    from app.knowledge_base.ingest import extract_text

    fmt, text = extract_text("s.html", b"<html><head><style>p{color:red}</style></head><body><h1>TLS</h1><p>Use <b>TLS 1.2</b> or higher.</p></body></html>")
    assert fmt == "html" and "TLS 1.2" in text and "or higher." in text and "color" not in text


def test_only_approved_versions_keep_chunks_in_memory():
    idx = LocalHybridIndex()
    text = "\n\n".join(f"Rule {i}: databases must disable public network access." for i in range(5))
    assert idx.upsert_standard("SEC-010", "Isolation", "security", "1.0", date(2024, 1, 1), "draft", text) == 5
    assert not idx.chunks
    assert idx.upsert_standard("SEC-010", "Isolation", "security", "1.0", date(2024, 1, 1), "approved", text) == 5
    assert len(idx.chunks) == 5 and idx.search("public network access")
    assert idx.upsert_standard("SEC-010", "Isolation", "security", "1.0", date(2024, 1, 1), "retired", text) == 5
    assert not idx.chunks
