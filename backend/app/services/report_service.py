"""Evaluation reports: JSON, HTML, PDF (ReportLab) and Excel (openpyxl)."""

import io
import json

from jinja2 import Environment, select_autoescape
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api import serializers as S
from app.models.entities import Approval, EvaluationScore, EvidenceReference, Finding, Recommendation, Waiver
from app.services.evaluation_service import get_or_404

SEV = ["critical", "high", "medium", "low", "informational"]


async def build_report(db: AsyncSession, evaluation_id: str) -> dict:
    ev = await get_or_404(db, evaluation_id)
    scores = (await db.execute(select(EvaluationScore).where(EvaluationScore.evaluation_id == ev.id))).scalars().all()
    findings = (await db.execute(select(Finding).where(Finding.evaluation_id == ev.id))).scalars().all()
    out_findings = []
    for f in sorted(findings, key=lambda f: (SEV.index(f.severity), f.finding_ref)):
        recs = (await db.execute(select(Recommendation).where(Recommendation.finding_id == f.id))).scalars().all()
        evid = (await db.execute(select(EvidenceReference).where(EvidenceReference.finding_id == f.id))).scalars().all()
        out_findings.append(S.finding(f, recs, evid))
    approvals = (await db.execute(select(Approval).where(Approval.evaluation_id == ev.id))).scalars().all()
    waivers = (await db.execute(select(Waiver).where(Waiver.evaluation_id == ev.id))).scalars().all()
    a = ev.architecture
    return {
        "report_type": "Architecture Evaluation Report",
        "demo_data": ev.is_demo,
        "architecture": {
            "reference": a.reference,
            "name": a.name,
            "domain": a.domain,
            "type": a.architecture_type,
            "environment": a.environment,
            "business_owner": a.business_owner,
            "solution_architect": a.solution_architect,
            "status": a.status,
        },
        "evaluation": S.evaluation(ev),
        "executive_summary": (ev.scoring_explanation or {}).get("summary", ""),
        "scores": [S.score(s) for s in scores],
        "findings": out_findings,
        "gaps": [f for f in out_findings if f["evaluation_status"] in ("non_compliant", "partially_compliant")],
        "approvals": [S.approval(x) for x in approvals],
        "waivers": [S.waiver(w) for w in waivers],
        "canonical_model": ev.canonical_model,
    }


HTML = Environment(autoescape=select_autoescape(["html"])).from_string("""<!doctype html><html><head><meta charset="utf-8"><title>{{ r.architecture.name }} – Evaluation</title>
<style>body{font-family:Segoe UI,Arial,sans-serif;margin:32px;color:#1b1f3b}h1{color:#3f51b5}table{border-collapse:collapse;width:100%;margin:12px 0}
td,th{border:1px solid #ddd;padding:6px;font-size:13px;text-align:left}th{background:#eef}.critical{color:#b71c1c;font-weight:bold}.high{color:#e65100}
.badge{display:inline-block;padding:2px 8px;border-radius:8px;background:#eef}.demo{background:#fff3cd;padding:8px;border:1px solid #f0c36d}</style></head><body>
{% if r.demo_data %}<div class="demo">DEMO DATA – generated from fictional sample architectures with mock Azure adapters.</div>{% endif %}
<h1>Architecture Evaluation Report</h1><p><b>{{ r.architecture.name }}</b> ({{ r.architecture.reference }}) · {{ r.architecture.type }} · {{ r.architecture.environment }}</p>
<p>Overall score <span class="badge">{{ r.evaluation.overall_score }}</span> · Outcome <span class="badge">{{ r.evaluation.scoring_explanation.outcome_label if r.evaluation.scoring_explanation else '' }}</span>
{% if r.evaluation.auto_approval_blocked %}<span class="badge critical">Automatic approval blocked</span>{% endif %}</p>
<h2>Executive summary</h2><p>{{ r.executive_summary }}</p>
<h2>Domain scores</h2><table><tr><th>Domain</th><th>Weight</th><th>Score</th><th>Status</th><th>Explanation</th></tr>
{% for s in r.scores %}<tr><td>{{ s.domain }}</td><td>{{ (s.weight*100)|round(0) }}%</td><td>{{ s.score }}</td><td>{{ s.status }}</td><td>{{ s.explanation }}</td></tr>{% endfor %}</table>
<h2>Compliance gaps</h2><table><tr><th>ID</th><th>Severity</th><th>Domain</th><th>Title</th><th>Status</th><th>Recommendation</th><th>Evidence</th></tr>
{% for f in r.gaps %}<tr><td>{{ f.finding_ref }}</td><td class="{{ f.severity }}">{{ f.severity }}</td><td>{{ f.domain }}</td><td>{{ f.title }}<br><small>{{ f.description }}</small></td>
<td>{{ f.evaluation_status }}</td><td>{{ f.recommendations|map(attribute='text')|join('; ') }}</td><td><small>{{ f.evidence|map(attribute='reference')|join(', ') }}</small></td></tr>{% endfor %}</table>
<h2>Approvals</h2><ul>{% for a in r.approvals %}<li>{{ a.decision }} by {{ a.decided_by }} – {{ a.comments }}</li>{% else %}<li>No ARB decision yet.</li>{% endfor %}</ul>
</body></html>""")


def to_html(report: dict) -> str:
    return HTML.render(r=report)


def to_json(report: dict) -> str:
    return json.dumps(report, indent=2, default=str)


def to_xlsx(report: dict) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"
    rows = [
        ("Architecture", report["architecture"]["name"]),
        ("Reference", report["architecture"]["reference"]),
        ("Overall score", report["evaluation"]["overall_score"]),
        ("Outcome", report["evaluation"]["outcome"]),
        ("Auto-approval blocked", report["evaluation"]["auto_approval_blocked"]),
        ("Demo data", report["demo_data"]),
        ("Summary", report["executive_summary"]),
    ]
    for r in rows:
        ws.append(r)
    ws2 = wb.create_sheet("Scores")
    ws2.append(["Domain", "Weight", "Score", "Weighted", "Status", "Controls", "Passed", "Explanation"])
    for s in report["scores"]:
        ws2.append([s["domain"], s["weight"], s["score"], s["weighted_score"], s["status"], s["controls_evaluated"], s["controls_passed"], s["explanation"]])
    ws3 = wb.create_sheet("Findings")
    ws3.append(
        [
            "Finding",
            "Standard",
            "Rule",
            "Agent",
            "Domain",
            "Title",
            "Severity",
            "Status",
            "Method",
            "Mandatory",
            "Confidence",
            "Recommendation",
            "Owner",
            "Remediation",
        ]
    )
    for f in report["findings"]:
        ws3.append(
            [
                f["finding_ref"],
                f["standard_id"],
                f["rule_id"],
                f["agent_name"],
                f["domain"],
                f["title"],
                f["severity"],
                f["evaluation_status"],
                f["evaluation_method"],
                f["is_mandatory"],
                f["confidence"],
                "; ".join(r["text"] for r in f.get("recommendations", [])),
                f["assigned_owner"],
                f["remediation_status"],
            ]
        )
    for sheet in (ws2, ws3):
        for c in sheet[1]:
            c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="3F51B5")
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def to_pdf(report: dict) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    buf = io.BytesIO()
    styles = getSampleStyleSheet()
    doc = SimpleDocTemplate(buf, pagesize=A4, title=f"{report['architecture']['name']} evaluation")
    story = []
    if report["demo_data"]:
        story.append(Paragraph("<font color='#8a6d3b'>DEMO DATA – fictional sample architecture, mock Azure adapters.</font>", styles["Normal"]))
    story += [
        Paragraph("Architecture Evaluation Report", styles["Title"]),
        Paragraph(f"<b>{report['architecture']['name']}</b> ({report['architecture']['reference']})", styles["Normal"]),
        Paragraph(f"Overall score: <b>{report['evaluation']['overall_score']}</b> – {report['evaluation']['outcome']}", styles["Normal"]),
        Spacer(1, 8),
        Paragraph("Executive summary", styles["Heading2"]),
        Paragraph(report["executive_summary"] or "-", styles["Normal"]),
        Paragraph("Domain scores", styles["Heading2"]),
    ]
    t = Table([["Domain", "Weight", "Score", "Status"]] + [[s["domain"], f"{s['weight']:.0%}", s["score"], s["status"]] for s in report["scores"]])
    t.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#3F51B5")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.3, colors.grey),
            ]
        )
    )
    story += [t, Paragraph("Compliance gaps", styles["Heading2"])]
    gaps = [
        [
            Paragraph(f["finding_ref"].split("-")[-1], styles["Normal"]),
            f["severity"],
            Paragraph(f["title"], styles["Normal"]),
            Paragraph("; ".join(r["text"] for r in f.get("recommendations", [])) or "-", styles["Normal"]),
        ]
        for f in report["gaps"]
    ]
    if gaps:
        g = Table([["ID", "Severity", "Finding", "Recommendation"]] + gaps, colWidths=[50, 60, 180, 220])
        g.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#3F51B5")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("GRID", (0, 0), (-1, -1), 0.3, colors.grey),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ]
            )
        )
        story.append(g)
    else:
        story.append(Paragraph("No compliance gaps.", styles["Normal"]))
    doc.build(story)
    return buf.getvalue()
