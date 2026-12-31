"""Generates DEMO Draw.io diagrams for the seeded architectures (clearly fictional systems)."""

from xml.sax.saxutils import escape


def drawio(title: str, nodes: list[tuple[str, str, str | None]], edges: list[tuple[str, str, str]], groups: list[tuple[str, str]] = ()) -> bytes:
    """nodes: (id, label, parent_group_id); edges: (src, dst, label); groups: (id, label)."""
    cells = ['<mxCell id="0"/>', '<mxCell id="1" parent="0"/>']
    for i, (gid, label) in enumerate(groups):
        cells.append(
            f'<mxCell id="{gid}" value="{escape(label)}" style="swimlane;container=1;" vertex="1" parent="1">'
            f'<mxGeometry x="{20 + i * 420}" y="20" width="400" height="560" as="geometry"/></mxCell>'
        )
    for i, (nid, label, parent) in enumerate(nodes):
        x, y = 40 + (i % 4) * 190, 60 + (i // 4) * 120
        cells.append(
            f'<mxCell id="{nid}" value="{escape(label)}" style="rounded=1;whiteSpace=wrap;" vertex="1" parent="{parent or 1}">'
            f'<mxGeometry x="{x}" y="{y}" width="160" height="60" as="geometry"/></mxCell>'
        )
    for i, (src, dst, label) in enumerate(edges):
        cells.append(
            f'<mxCell id="e{i}" value="{escape(label)}" style="endArrow=classic;" edge="1" parent="1" source="{src}" target="{dst}">'
            f'<mxGeometry relative="1" as="geometry"/></mxCell>'
        )
    xml = f'<mxfile host="aea-demo"><diagram id="p1" name="{escape(title)}"><mxGraphModel><root>' + "".join(cells) + "</root></mxGraphModel></diagram></mxfile>"
    return xml.encode()


DEMO_ARCHITECTURES: list[dict] = [
    {
        "name": "[DEMO] Clinical Trial Portal",
        "domain": "R&D",
        "application": "Trial Insights",
        "architecture_type": "solution",
        "template": "SOLUTION",
        "business_owner": "Demo Business Owner",
        "solution_architect": "solution.architect@demo.local",
        "technology_stack": ["React", "FastAPI", "Azure SQL", "AKS"],
        "environment": "prod",
        "description": "DEMO: Well-architected patient-facing portal with private networking and full observability.",
        "file": "clinical-trial-portal.drawio",
        "diagram": lambda: drawio(
            "Clinical Trial Portal",
            [
                ("u", "Researcher Browser", None),
                ("fd", "Azure Front Door WAF", None),
                ("agw", "Application Gateway WAF", "g1"),
                ("aks", "AKS Trial API (zone-redundant, autoscale, managed identity)", "g1"),
                ("apim", "API Management", "g1"),
                ("sql", "Azure SQL Database (private endpoint, TDE, geo-replication)", "g2"),
                ("blob", "Blob Storage (private endpoint, encrypted, geo-replication)", "g2"),
                ("kv", "Key Vault (private endpoint)", "g2"),
                ("entra", "Microsoft Entra ID", None),
                ("mon", "Application Insights + Log Analytics", None),
                ("sb", "Service Bus Queue", "g1"),
                ("ext", "External CRO Partner System", None),
                ("bk", "Azure Backup", None),
                ("ado", "Azure DevOps Pipeline + ACR", None),
            ],
            [
                ("u", "fd", "HTTPS"),
                ("fd", "agw", "HTTPS"),
                ("agw", "aks", "HTTPS"),
                ("aks", "sql", "TLS 1.2"),
                ("aks", "blob", "HTTPS"),
                ("aks", "kv", "HTTPS"),
                ("u", "entra", "HTTPS OAuth"),
                ("aks", "mon", "HTTPS"),
                ("aks", "sb", "AMQPS"),
                ("sb", "apim", "HTTPS"),
                ("apim", "ext", "HTTPS"),
                ("sql", "bk", "HTTPS"),
                ("ado", "aks", "HTTPS"),
            ],
            [("g1", "Application subnet zone"), ("g2", "Data subnet zone")],
        ),
    },
    {
        "name": "[DEMO] Legacy Inventory Sync",
        "domain": "Supply Chain",
        "application": "Inventory Hub",
        "architecture_type": "integration",
        "template": "INTEGRATION",
        "business_owner": "",
        "solution_architect": "solution.architect@demo.local",
        "technology_stack": ["Java", "VM", "SQL Server"],
        "environment": "prod",
        "description": "DEMO: Intentionally non-compliant integration (public database, HTTP, no gateway, no monitoring).",
        "file": "legacy-inventory-sync.drawio",
        "diagram": lambda: drawio(
            "Legacy Inventory Sync",
            [
                ("u", "Warehouse User", None),
                ("vm", "Inventory VM Service", None),
                ("sql", "SQL Server Database (public access)", None),
                ("sap", "SAP ERP (external)", None),
                ("ftp", "Partner FTP Drop", None),
                ("rpt", "Reporting Service", None),
            ],
            [("u", "vm", "HTTP"), ("vm", "sql", "SQL"), ("vm", "sap", "HTTP"), ("ftp", "vm", "FTP")],
        ),
    },
    {
        "name": "[DEMO] GenAI Knowledge Assistant",
        "domain": "Enterprise Technology",
        "application": "Ask-EA",
        "architecture_type": "ai_ml",
        "template": "AIML",
        "business_owner": "Demo Business Owner",
        "solution_architect": "solution.architect@demo.local",
        "technology_stack": ["Azure OpenAI", "AI Search", "Functions"],
        "environment": "test",
        "description": "DEMO: RAG assistant with some gaps (no content safety, no backup).",
        "file": "genai-knowledge-assistant.drawio",
        "diagram": lambda: drawio(
            "GenAI Knowledge Assistant",
            [
                ("u", "Employee Browser", None),
                ("agw", "Application Gateway WAF", None),
                ("fn", "Azure Functions Orchestrator (consumption, managed identity)", None),
                ("aoai", "Azure OpenAI GPT-4o", None),
                ("srch", "Azure AI Search", None),
                ("blob", "Blob Storage documents (private endpoint)", None),
                ("entra", "Microsoft Entra ID", None),
                ("kv", "Key Vault", None),
                ("mon", "Application Insights", None),
            ],
            [
                ("u", "agw", "HTTPS"),
                ("agw", "fn", "HTTPS"),
                ("fn", "aoai", "HTTPS"),
                ("fn", "srch", "HTTPS"),
                ("srch", "blob", "HTTPS"),
                ("fn", "kv", "HTTPS"),
                ("fn", "mon", "HTTPS"),
                ("u", "entra", "HTTPS"),
            ],
        ),
    },
]
