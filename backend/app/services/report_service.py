"""Evaluation reports: JSON, HTML, PDF (ReportLab) and Excel (openpyxl)."""

import io
import json
import re
from xml.sax.saxutils import escape

from jinja2 import Environment, select_autoescape
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api import serializers as S
from app.evaluation.scoring import OUTCOME_NAME
from app.models.entities import Approval, EvaluationScore, EvidenceReference, Finding, Recommendation, Waiver
from app.services.evaluation_service import get_or_404

SEV = ["critical", "high", "medium", "low", "informational"]


_ACRONYMS = {"nfr": "NFR", "devops": "DevOps", "devsecops": "DevSecOps", "iam": "IAM", "api": "API", "ai": "AI", "dr": "DR", "arb": "ARB", "sql": "SQL"}


def _label(value) -> str:
    if value in (None, ""):
        return "–"
    words = str(value).replace("_", " ").split()
    out = " ".join(_ACRONYMS.get(w.lower(), w) for w in words)
    return out[:1].upper() + out[1:]


def _text(item) -> str:
    if item in (None, ""):
        return ""
    if isinstance(item, dict):
        if isinstance(item.get("elements"), list):
            return ", ".join(str(e.get("name") or e.get("component_id")) for e in item["elements"] if isinstance(e, dict))
        head = item.get("excerpt") or item.get("reference") or item.get("name") or item.get("id") or ""
        loc = _text(item.get("location"))
        return f"{head} ({loc})" if loc else str(head)
    if isinstance(item, list | tuple):
        return "; ".join(t for t in (_text(i) for i in item) if t)
    return str(item)


def _ref_cell(ref: str) -> str:
    """EVAL-20261231-8DCE8D-NFR-R02 shows as NFR-R02: the report header already names the evaluation, and the full ID never fits the column."""
    parts = ref.split("-")
    return escape(ref) if len(parts) < 4 else escape("-".join(parts[-2:]))


def _component_names(keys: list | None, report: dict) -> str:
    """COMP-008 reads as the component's name, with the ID kept for traceability."""
    comps = {c.get("id"): c.get("name") for c in ((report.get("canonical_model") or {}).get("components") or []) if isinstance(c, dict)}
    return ", ".join(f"{comps[k]} ({k})" if comps.get(k) else str(k) for k in keys or [])


def _cites_other_standard(e, standard_id: str | None) -> bool:
    """A partial-evidence finding should not print another standard's text as its own evidence."""
    ref = str(e.get("reference") or "") if isinstance(e, dict) else ""
    m = re.match(r"([A-Z]{2,6}-\d{2,4})\b", ref)
    return bool(m) and m.group(1) != standard_id and not ref.startswith("COMP-")


def _pdf_evidence(f: dict, report: dict | None = None, full: bool = False) -> str:
    """At most two short evidence lines, preferring the finding's own standard and skipping text that repeats the finding."""
    items = f.get("evidence") or []
    items = items if isinstance(items, list) else [items]
    own = [e for e in items if isinstance(e, dict) and f.get("standard_id") and str(e.get("reference") or "").startswith(f["standard_id"])]
    repeats = {(f.get("description") or "").strip(), (f.get("title") or "").strip()}
    out: list[str] = []
    found = [e for e in items if e not in own and not _cites_other_standard(e, f.get("standard_id"))]
    comps = [e for e in found if isinstance(e, dict) and re.fullmatch(r"COMP-\d+", str(e.get("reference") or "")) and not e.get("excerpt")]
    found = [e for e in found if e not in comps]
    if comps:
        found.append("Components: " + _component_names([e["reference"] for e in comps], report or {}))
    for e in [*found, *own]:
        t = _text(e).strip()
        if t and t not in repeats and t not in out:
            out.append(t if full or len(t) <= 180 else t[:177] + "…")
        if len(out) == 2 and not full:
            break
    return "; ".join(out)


def _outcome(ev: dict) -> str:
    name = OUTCOME_NAME.get(ev.get("outcome"), _label(ev.get("outcome")))
    rec = (ev.get("scoring_explanation") or {}).get("outcome_label")
    return f"{name} ({rec})" if rec else name


def _meta_table(report: dict):
    from reportlab.lib import colors
    from reportlab.platypus import Table, TableStyle

    a, ev = report["architecture"], report["evaluation"]
    tpl = (report.get("traceability_manifest") or {}).get("template") or {}
    rows = [
        ["Reference", a["reference"], "Status", _label(a["status"])],
        ["Domain", _label(a["domain"]), "Type", _label(a["type"])],
        ["Environment", _label(a.get("environment")), "Template", f"{tpl.get('name')} v{tpl.get('version')}"[:40] if tpl else "–"],
        ["Business owner", str(a.get("business_owner") or "–")[:40], "Solution architect", str(a.get("solution_architect") or "–")[:40]],
        ["Evaluation", ev.get("reference") or "–", "Completed", str(ev.get("completed_at") or ev.get("created_date") or "–")[:16]],
    ]
    t = Table(rows, colWidths=[85, 170, 90, 170])
    t.setStyle(
        TableStyle(
            [
                ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
                ("FONTNAME", (2, 0), (2, -1), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("GRID", (0, 0), (-1, -1), 0.3, colors.grey),
            ]
        )
    )
    return t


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
    decided = sorted(approvals, key=lambda x: x.created_date)
    run_status = decided[-1].decision if decided else ("pending_review" if ev.status == "completed" else ev.status)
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
            "status": run_status,
            "latest_status": a.status,
        },
        "evaluation": S.evaluation(ev),
        "executive_summary": (ev.scoring_explanation or {}).get("summary", ""),
        "scores": [S.score(s) for s in scores],
        "findings": out_findings,
        "gaps": [f for f in out_findings if f["evaluation_status"] in ("non_compliant", "partially_compliant")],
        "approvals": [S.approval(x) for x in approvals],
        "waivers": [S.waiver(w) for w in waivers],
        "traceability_manifest": (ev.scoring_explanation or {}).get("manifest"),
        "conflicts": (ev.scoring_explanation or {}).get("conflicts", []),
        "open_blocking_findings": [
            f["finding_ref"]
            for f in out_findings
            if f["is_mandatory"]
            and f["severity"] == "critical"
            and f["evaluation_status"] == "non_compliant"
            and f["remediation_status"] not in ("waived", "resolved")
        ],
        "reviewed_findings": [f for f in out_findings if f["review_decision"]],
        "canonical_model": ev.canonical_model,
    }


HTML = Environment(autoescape=select_autoescape(["html"])).from_string("""<!doctype html><html><head><meta charset="utf-8"><title>{{ r.architecture.name }} – Evaluation</title>
<style>body{font-family:Segoe UI,Arial,sans-serif;margin:32px;color:#1b1f3b}h1{color:#3f51b5}table{border-collapse:collapse;width:100%;margin:12px 0}
td,th{border:1px solid #ddd;padding:6px;font-size:13px;text-align:left}th{background:#eef}.critical{color:#b71c1c;font-weight:bold}.high{color:#e65100}
.badge{display:inline-block;padding:2px 8px;border-radius:8px;background:#eef}.demo{background:#fff3cd;padding:8px;border:1px solid #f0c36d}</style></head><body>
{% if r.demo_data %}<div class="demo">DEMO DATA – generated from fictional sample architectures with mock Azure adapters.</div>{% endif %}
<h1>Architecture Evaluation Report</h1><p><b>{{ r.architecture.name }}</b> ({{ r.architecture.reference }}) · {{ r.architecture.type }} · {{ r.architecture.environment }}</p>
<p>Overall score <span class="badge">{{ r.evaluation.overall_score }}</span> · Outcome <span class="badge">{{ r.evaluation.scoring_explanation.outcome_label if r.evaluation.scoring_explanation else '' }}</span>
{% if r.open_blocking_findings %}<span class="badge critical">Approval blocked</span>{% endif %}</p>
<h2>Executive summary</h2><p>{{ r.executive_summary }}</p>
<h2>Domain scores</h2><table><tr><th>Domain</th><th>Weight</th><th>Score</th><th>Status</th><th>Explanation</th></tr>
{% for s in r.scores %}<tr><td>{{ s.domain }}</td><td>{{ (s.weight*100)|round(0) }}%</td><td>{{ s.score }}</td><td>{{ s.status }}</td><td>{{ s.explanation }}</td></tr>{% endfor %}</table>
<h2>Compliance gaps</h2><table><tr><th>ID</th><th>Severity</th><th>Domain</th><th>Title</th><th>Status</th><th>Recommendation</th><th>Evidence</th></tr>
{% for f in r.gaps %}<tr><td>{{ f.finding_ref }}</td><td class="{{ f.severity }}">{{ f.severity }}</td><td>{{ f.domain }}</td><td>{{ f.title }}<br><small>{{ f.description }}</small></td>
<td>{{ f.evaluation_status }}</td><td>{{ f.recommendations|map(attribute='text')|join('; ') }}</td><td><small>{{ f.evidence_display }}</small></td></tr>{% endfor %}</table>
<h2>Traceability manifest</h2>{% set m = r.traceability_manifest %}{% if m %}
<p>Evaluated on {{ m.evaluated_on }} · Template: {% if m.template %}{{ m.template.name }} ({{ m.template.code }}) v{{ m.template.version }}, effective {{ m.template.effective_from }}{% else %}{{ m.template_status }}{% endif %}</p>
<table><tr><th>Standard</th><th>Name</th><th>Domain</th><th>Version applied</th><th>Effective</th><th>Status</th></tr>
{% for s in m.standards %}<tr><td>{{ s.standard_id }}</td><td>{{ s.name or '' }}</td><td>{{ s.domain or '' }}</td><td>{{ s.version or '–' }}</td><td>{{ s.effective_date or '–' }}</td><td>{{ s.status }}</td></tr>{% endfor %}</table>
{% else %}<p>No manifest recorded for this evaluation.</p>{% endif %}
<h2>ARB governance</h2>
<p>{% if r.open_blocking_findings %}<span class="critical">Approval blocked by open mandatory critical findings: {{ r.open_blocking_findings|join(', ') }}</span>{% else %}No open mandatory critical findings.{% endif %}</p>
<h3>Decisions</h3><table><tr><th>Decision</th><th>By</th><th>Role</th><th>Date</th><th>Comments</th><th>Conditions</th></tr>
{% for a in r.approvals %}<tr><td>{{ a.decision }}</td><td>{{ a.decided_by }}</td><td>{{ a.decided_by_role }}</td><td>{{ a.created_date }}</td><td>{{ a.comments }}</td><td>{{ (a.conditions or [])|join('; ') }}</td></tr>{% else %}<tr><td colspan="6">No ARB decision yet.</td></tr>{% endfor %}</table>
<h3>Waivers</h3><table><tr><th>Finding</th><th>Status</th><th>Reason</th><th>Compensating controls</th><th>Owner</th><th>Expiry</th><th>Requested by</th><th>Decided by</th><th>Decision comment</th></tr>
{% for w in r.waivers %}<tr><td>{{ w.finding_ref }} {{ w.finding_title or '' }}</td><td>{{ w.status }}</td><td>{{ w.reason }}</td><td>{{ w.compensating_controls }}</td><td>{{ w.owner }}</td><td>{{ w.expiry_date }}</td><td>{{ w.created_by }}</td><td>{{ w.approved_by or '' }}</td><td>{{ w.decision_comment or '' }}</td></tr>{% else %}<tr><td colspan="9">No waivers.</td></tr>{% endfor %}</table>
<h3>Finding reviews</h3><table><tr><th>Finding</th><th>Decision</th><th>Severity</th><th>Status</th><th>Remediation</th><th>Owner</th><th>Comment</th></tr>
{% for f in r.reviewed_findings %}<tr><td>{{ f.finding_ref }} {{ f.title }}</td><td>{{ f.review_decision }}</td><td>{{ f.severity }}</td><td>{{ f.evaluation_status }}</td><td>{{ f.remediation_status }}</td><td>{{ f.assigned_owner or '' }}</td><td>{{ f.architect_comment or '' }}</td></tr>{% else %}<tr><td colspan="7">No findings reviewed yet.</td></tr>{% endfor %}</table>
<h2>Evidence</h2><table><tr><th>Finding</th><th>Evidence</th></tr>
{% for f in r.findings %}{% for e in f.evidence_items %}<tr><td>{{ f.finding_ref }}</td><td>{{ e.type }} · {{ e.reference }}{% if e.excerpt %}<br><small>{{ e.excerpt }}</small>{% endif %}</td></tr>{% endfor %}{% endfor %}</table>
{% if r.conflicts %}<h2>Agent conflicts</h2><ul>{% for c in r.conflicts %}<li>{{ c.standard_id }}: {{ c.agents|join(' vs ') }} ({{ c.statuses|join(' / ') }}) – {{ c.resolution }}</li>{% endfor %}</ul>{% endif %}
</body></html>""")


def to_html(report: dict) -> str:
    for f in report.get("findings") or []:
        f["evidence_display"] = _pdf_evidence(f, report, full=True)
        f["evidence_items"] = [
            {**e, "reference": _component_names([e["reference"]], report)} if str(e.get("reference") or "").startswith("COMP-") else e
            for e in f.get("evidence") or []
            if isinstance(e, dict) and not _cites_other_standard(e, f.get("standard_id"))
        ]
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
        ("Domain", _label(report["architecture"]["domain"])),
        ("Type", _label(report["architecture"]["type"])),
        ("Environment", _label(report["architecture"]["environment"])),
        ("Business owner", report["architecture"]["business_owner"]),
        ("Solution architect", report["architecture"]["solution_architect"]),
        ("Outcome", _outcome(report["evaluation"])),
        ("Open blocking findings", ", ".join(report.get("open_blocking_findings") or []) or "None"),
        ("Demo data", report["demo_data"]),
        ("Summary", report["executive_summary"]),
    ]
    for r in rows:
        ws.append(r)
    ws2 = wb.create_sheet("Scores")
    ws2.append(["Domain", "Weight", "Score", "Weighted", "Status", "Controls", "Passed", "Explanation"])
    for s in report["scores"]:
        ws2.append(
            [
                _label(s["domain"]),
                s["weight"],
                s["score"],
                s["weighted_score"],
                _label(s["status"]),
                s["controls_evaluated"],
                s["controls_passed"],
                s["explanation"],
            ]
        )
    ws3 = wb.create_sheet("Findings")
    ws3.append(
        [
            "Finding",
            "Standard",
            "Rule",
            "Agent",
            "Domain",
            "Title",
            "Description",
            "Severity",
            "Status",
            "Method",
            "Mandatory",
            "Confidence",
            "Recommendation",
            "Evidence",
            "Diagram reference",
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
                f.get("description") or "",
                _label(f["severity"]),
                _label(f["evaluation_status"]),
                f["evaluation_method"],
                f["is_mandatory"],
                f["confidence"],
                "; ".join(r["text"] for r in f.get("recommendations", [])),
                _pdf_evidence(f, report, full=True),
                _text(f.get("diagram_reference")) or _component_names(f.get("component_keys"), report),
                f["assigned_owner"],
                f["remediation_status"],
            ]
        )
    for sheet in (ws2, ws3):
        for c in sheet[1]:
            c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="3F51B5")
    buf = io.BytesIO()
    m = report.get("traceability_manifest") or {}
    wsm = wb.create_sheet("Manifest")
    tpl = m.get("template") or {}
    wsm.append(["Evaluated on", m.get("evaluated_on")])
    wsm.append(["Template", f"{tpl.get('name')} ({tpl.get('code')}) v{tpl.get('version')}" if tpl else m.get("template_status")])
    wsm.append([])
    wsm.append(["Standard", "Name", "Domain", "Version applied", "Effective", "Status"])
    for st in m.get("standards", []):
        wsm.append([st["standard_id"], st.get("name"), st.get("domain"), st.get("version"), st.get("effective_date"), st["status"]])
    wsg = wb.create_sheet("Governance")
    wsg.append(["Open blocking findings", ", ".join(report.get("open_blocking_findings", [])) or "None"])
    wsg.append([])
    wsg.append(["Decision", "By", "Role", "Date", "Comments", "Conditions"])
    for a in report.get("approvals", []):
        wsg.append([a["decision"], a["decided_by"], a.get("decided_by_role"), a.get("created_date"), a.get("comments"), "; ".join(a.get("conditions") or [])])
    wsg.append([])
    wsg.append(["Waiver finding", "Status", "Reason", "Compensating controls", "Owner", "Expiry", "Requested by", "Decided by", "Decision comment"])
    for w in report.get("waivers", []):
        wsg.append(
            [
                w.get("finding_ref"),
                w["status"],
                w["reason"],
                w.get("compensating_controls"),
                w.get("owner"),
                str(w.get("expiry_date")),
                w.get("created_by"),
                w.get("approved_by"),
                w.get("decision_comment"),
            ]
        )
    wsg.append([])
    wsg.append(["Reviewed finding", "Decision", "Severity", "Status", "Remediation", "Owner", "Comment"])
    for f in report.get("reviewed_findings", []):
        wsg.append(
            [
                f["finding_ref"],
                f["review_decision"],
                f["severity"],
                f["evaluation_status"],
                f["remediation_status"],
                f.get("assigned_owner"),
                f.get("architect_comment"),
            ]
        )
    wb.save(buf)
    return buf.getvalue()


def to_pdf(report: dict) -> bytes:
    from xml.sax.saxutils import escape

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
        _meta_table(report),
        Spacer(1, 6),
        Paragraph(f"Overall score: <b>{report['evaluation']['overall_score']}</b> · {escape(_outcome(report['evaluation']))}", styles["Normal"]),
        Spacer(1, 8),
        Paragraph("Executive summary", styles["Heading2"]),
        Paragraph(report["executive_summary"] or "-", styles["Normal"]),
        Paragraph("Domain scores", styles["Heading2"]),
    ]
    t = Table(
        [["Domain", "Weight", "Score", "Status"]] + [[_label(s["domain"]), f"{s['weight']:.0%}", s["score"], _label(s["status"])] for s in report["scores"]]
    )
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
    small = styles["BodyText"].clone("small", fontSize=7.5, leading=9)
    gaps = [
        [
            Paragraph(_ref_cell(f["finding_ref"]), small),
            Paragraph(_label(f["severity"]), small),
            Paragraph(f"<b>{escape(f['title'])}</b><br/>{escape(f.get('description') or '')}", small),
            Paragraph(
                escape(_pdf_evidence(f, report) or "–")
                + (f"<br/><i>Diagram: {escape(_text(f['diagram_reference']))}</i>" if _text(f.get("diagram_reference")) else ""),
                small,
            ),
            Paragraph(
                escape("; ".join(r["text"] for r in f.get("recommendations", [])) or "-")
                + f"<br/><i>Owner: {escape(f.get('assigned_owner') or 'unassigned')} · {escape(_label(f.get('remediation_status') or 'open'))}</i>"
                + (f"<br/>Architect: {escape(f['architect_comment'])}" if f.get("architect_comment") else ""),
                small,
            ),
        ]
        for f in report["gaps"]
    ]
    if gaps:
        g = Table([["ID", "Severity", "Finding", "Evidence and location", "Recommendation"]] + gaps, colWidths=[95, 50, 150, 110, 110], repeatRows=1)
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
    m = report.get("traceability_manifest") or {}
    tpl = m.get("template") or {}
    story.append(Paragraph("Traceability manifest", styles["Heading2"]))
    story.append(
        Paragraph(
            f"Evaluated on {m.get('evaluated_on', '–')}. Template: "
            + (f"{tpl.get('name')} ({tpl.get('code')}) v{tpl.get('version')}" if tpl else str(m.get("template_status", "–"))),
            styles["Normal"],
        )
    )
    if m.get("standards"):
        mt = Table(
            [["Standard", "Version", "Effective", "Status"]]
            + [
                [
                    st["standard_id"],
                    st.get("version") or "–",
                    st.get("effective_date") or "–",
                    Paragraph(escape(_label(st["status"])), styles["Normal"].clone("manifest_status", fontSize=8, leading=10)),
                ]
                for st in m["standards"]
            ],
            colWidths=[200, 80, 100, 135],
            repeatRows=1,
        )
        mt.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.3, colors.grey), ("FONTSIZE", (0, 0), (-1, -1), 8)]))
        story.append(mt)
    story.append(Paragraph("ARB governance", styles["Heading2"]))
    blockers = report.get("open_blocking_findings", [])
    story.append(Paragraph(f"Open mandatory critical findings: {', '.join(blockers) if blockers else 'none'}", styles["Normal"]))
    for a in report.get("approvals", []):
        cond = f" Conditions: {'; '.join(a['conditions'])}." if a.get("conditions") else ""
        story.append(
            Paragraph(f"Decision: {_label(a['decision'])} by {a['decided_by']} ({a.get('created_date')}) – {a.get('comments')}.{cond}", styles["Normal"])
        )
    if not report.get("approvals"):
        story.append(Paragraph("No ARB decision yet.", styles["Normal"]))
    for w in report.get("waivers", []):
        story.append(
            Paragraph(
                escape(
                    f"Waiver {w['status']} for {w.get('finding_ref')}: {w['reason']}. Owner {w.get('owner') or '–'}, expires {w.get('expiry_date') or '–'}; "
                    f"compensating controls: {w.get('compensating_controls') or 'none'} (requested by {w.get('created_by')}, decided by {w.get('approved_by') or '–'}"
                    f"{': ' + w['decision_comment'] if w.get('decision_comment') else ''})"
                ),
                styles["Normal"],
            )
        )
    if not report.get("waivers"):
        story.append(Paragraph("No waivers requested.", styles["Normal"]))
    if report.get("reviewed_findings"):
        story.append(Paragraph("Human reviews", styles["Heading2"]))
        for f in report["reviewed_findings"]:
            story.append(
                Paragraph(
                    escape(
                        f"{f['finding_ref']} {f['title']}: {_label(f['review_decision'])}, {_label(f.get('remediation_status') or 'open')}"
                        + (f" – {f['architect_comment']}" if f.get("architect_comment") else "")
                    ),
                    styles["Normal"],
                )
            )
    doc.build(story)
    return buf.getvalue()
