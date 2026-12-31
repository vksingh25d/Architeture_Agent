import io
import zipfile

from app.document_processing.extractor import flag_missing_connections, merge, normalize
from app.document_processing.parsers import parse_svg, parse_vsdx
from app.schemas.canonical import CanonicalArchitecture, Component, Connection

SVG = b"""<svg xmlns="http://www.w3.org/2000/svg">
<rect x="0" y="0" width="400" height="200"/><text x="10" y="15">Spoke VNet</text>
<rect x="20" y="50" width="100" height="50"/><text x="30" y="75">App Service</text>
<rect x="250" y="50" width="100" height="50"/><text x="260" y="75">Azure SQL Database</text>
<rect x="500" y="50" width="100" height="50"/><text x="510" y="75">Salesforce CRM</text>
<line x1="120" y1="75" x2="250" y2="75"/>
<line x1="500" y1="75" x2="400" y2="190"/>
</svg>"""

PAGE = """<PageContents><Shapes>
<Shape ID="1" NameU="Rectangle"><Cell N="PinX" V="1"/><Cell N="Width" V="1"/><Text>Shape A</Text></Shape>
<Shape ID="2" NameU="Rectangle"><Cell N="PinX" V="3"/><Cell N="Width" V="1"/><Text>Shape B</Text></Shape>
<Shape ID="3" NameU="Dynamic connector"><Cell N="BeginX" V="1"/><Text>HTTPS</Text></Shape>
</Shapes><Connects><Connect FromSheet="3" FromCell="BeginX" ToSheet="1"/><Connect FromSheet="3" FromCell="EndX" ToSheet="2"/></Connects></PageContents>"""


def _vsdx(pages: int) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for n in range(1, pages + 1):
            zf.writestr(f"visio/pages/page{n}.xml", PAGE)
    return buf.getvalue()


def test_svg_container_is_a_zone_not_a_flow_endpoint():
    raw = parse_svg(SVG)
    vnet = next(s for s in raw.shapes if s.label == "Spoke VNet")
    assert vnet.is_container
    assert len(raw.edges) == 1
    model = normalize(raw, "arch")
    assert [c.name for c in model.components] == ["App Service", "Azure SQL Database", "Salesforce CRM"]
    assert len(model.deployment_zones) == 1 and len(model.deployment_zones[0].component_ids) == 2


def test_vsdx_shapes_repeated_on_pages_are_one_component():
    raw = parse_vsdx(_vsdx(2))
    assert [s.label for s in raw.shapes] == ["Shape A", "Shape B"]
    assert len(raw.edges) == 1 and raw.edges[0].label == "HTTPS"


def test_merge_keeps_one_copy_of_flows_zones_and_questions():
    a, b = normalize(parse_svg(SVG), "arch"), normalize(parse_svg(SVG), "arch")
    flag_missing_connections(a)
    flag_missing_connections(b)
    merged = merge([a, b], "arch")
    assert len(merged.components) == 3 and len(merged.connections) == 1
    assert len(merged.deployment_zones) == 1
    assert len(merged.clarifications) == len({c.question for c in merged.clarifications})


def test_isolated_components_get_a_clarification():
    comps = [Component(id=f"COMP-00{i}", name=n, type="api", layer="application", confidence=0.9) for i, n in enumerate(["A", "B", "Lonely"], start=1)]
    model = CanonicalArchitecture(
        architecture_id="x", components=comps, connections=[Connection(id="CONN-001", source="COMP-001", target="COMP-002", confidence=0.9)]
    )
    flag_missing_connections(model)
    assert any("Lonely" in c.question for c in model.clarifications)


def test_pdf_boxes_and_lines_become_flows():
    from reportlab.pdfgen import canvas

    from app.document_processing.parsers import parse_pdf

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(600, 300))
    for x, name in ((40, "Orders API"), (360, "Azure SQL Database")):
        c.rect(x, 120, 180, 60)
        c.drawString(x + 10, 145, name)
    c.line(220, 150, 360, 150)
    c.drawString(270, 160, "TLS 1.2")
    c.save()
    raw = parse_pdf(buf.getvalue())
    assert sorted(s.label for s in raw.shapes) == ["Azure SQL Database", "Orders API"]
    assert len(raw.edges) == 1 and raw.edges[0].label == "TLS 1.2"


def test_svg_arrow_labels_on_a_background_are_not_zones():
    from app.document_processing.parsers import parse_svg

    svg = b"""<svg xmlns="http://www.w3.org/2000/svg" width="600" height="200"><rect x="0" y="0" width="600" height="200" fill="#fff"/>
<rect x="20" y="50" width="120" height="50" rx="10"/><text x="30" y="80">Web App</text>
<rect x="300" y="50" width="120" height="50" rx="10"/><text x="310" y="80">Orders API</text>
<line x1="140" y1="75" x2="300" y2="75"/><text x="200" y="70">HTTPS</text></svg>"""
    d = parse_svg(svg)
    assert not [s for s in d.shapes if s.is_container]
    assert [e.label for e in d.edges] == ["HTTPS"]


def test_rounded_box_pdf_gives_connections():
    import io

    from reportlab.pdfgen import canvas

    from app.document_processing.parsers import parse_pdf

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(600, 200))
    for x, name in ((20, "Web App"), (300, "Orders API")):
        c.roundRect(x, 100, 120, 50, 10)
        c.drawString(x + 10, 120, name)
    c.line(140, 125, 300, 125)
    c.drawString(200, 130, "HTTPS")
    c.save()
    d = parse_pdf(buf.getvalue())
    assert d.method == "pdf_vector" and [e.label for e in d.edges] == ["HTTPS"]
