"""Seeds roles, permissions, DEMO users, agents, templates, standards and DEMO architectures. Idempotent."""

from datetime import date

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.specialists import SPECIALISTS
from app.core.security import PERMISSIONS, ROLE_PERMISSIONS, ROLES
from app.document_processing.extractor import detect_format
from app.evaluation.rules import RULES
from app.evaluation.scoring import DEFAULT_WEIGHTS
from app.integrations.storage import get_storage, sha256
from app.knowledge_base.index import SEARCHABLE, LocalHybridIndex, get_index
from app.models.entities import (
    Architecture,
    ArchitectureDocument,
    ArchitectureTemplate,
    EvaluationAgent,
    EvaluationRule,
    Permission,
    Role,
    Standard,
    StandardVersion,
    TemplateVersion,
    User,
)
from app.seed.diagrams import DEMO_ARCHITECTURES
from app.seed.standards import STANDARDS
from app.seed.templates import COMMON_META, COMMON_VIEWS, TEMPLATES

DEMO_USERS = [
    ("ea.lead@demo.local", "Demo Enterprise Architect", ["Enterprise Architect"]),
    ("solution.architect@demo.local", "Demo Solution Architect", ["Solution Architect"]),
    ("security.architect@demo.local", "Demo Security Architect", ["Security Architect"]),
    ("arb.reviewer@demo.local", "Demo ARB Reviewer", ["ARB Reviewer"]),
    ("admin@demo.local", "Demo Administrator", ["Administrator"]),
    ("auditor@demo.local", "Demo Auditor", ["Auditor"]),
]


async def seed(db: AsyncSession, with_demo_architectures: bool = True) -> None:
    if (await db.execute(select(func.count(Role.id)))).scalar_one() == 0:
        perms = {code: Permission(code=code, description=desc) for code, desc in PERMISSIONS.items()}
        db.add_all(perms.values())
        roles = {name: Role(name=name, description=name, permissions=[perms[p] for p in ROLE_PERMISSIONS[name]]) for name in ROLES}
        db.add_all(roles.values())
        for email, name, role_names in DEMO_USERS:
            db.add(User(email=email, display_name=name, is_demo=True, roles=[roles[r] for r in role_names]))
        for agent in SPECIALISTS:
            db.add(
                EvaluationAgent(
                    code=agent.code, name=agent.name, domain=agent.domain, description=agent.description, weight=DEFAULT_WEIGHTS.get(agent.domain, 0)
                )
            )
        db.add(
            EvaluationAgent(
                code="supervisor", name="Supervisor Agent", domain="orchestration", description="Plans and coordinates specialist agents.", weight=0
            )
        )
        db.add(
            EvaluationAgent(
                code="consolidator", name="Consolidator Agent", domain="orchestration", description="Merges, de-duplicates and scores findings.", weight=0
            )
        )
        for rule in RULES:
            db.add(
                EvaluationRule(
                    rule_id=rule.rule_id,
                    version=rule.version,
                    name=rule.name,
                    description=rule.recommendation,
                    domain=rule.domain,
                    severity=rule.severity,
                    standard_id=rule.standard_id,
                    rule_type="python",
                    is_mandatory=rule.mandatory,
                    definition={"callable": rule.check.__name__},
                )
            )
        for t in TEMPLATES:
            tpl = ArchitectureTemplate(
                code=t["code"], name=t["name"], architecture_type=t["architecture_type"], description=t["description"], current_version="1.1"
            )
            tpl.versions = [
                TemplateVersion(
                    version="1.0",
                    effective_from=date(2025, 1, 1),
                    effective_to=date(2025, 12, 31),
                    mandatory_sections=["Overview", "Context", "Logical", "Deployment"],
                    mandatory_views=COMMON_VIEWS[:2],
                    required_metadata=COMMON_META[:3],
                    required_components=t["required_components"][:1],
                    applicable_standards=t["standards"],
                    scoring_weights=DEFAULT_WEIGHTS,
                ),
                TemplateVersion(
                    version="1.1",
                    effective_from=date(2026, 1, 1),
                    mandatory_sections=["Overview", "Context", "Logical", "Deployment", "Security", "Data", "NFR"],
                    mandatory_views=COMMON_VIEWS,
                    required_metadata=COMMON_META,
                    required_components=t["required_components"],
                    expected_relationships=[{"from": "user", "to": "gateway", "protocol": "HTTPS"}],
                    applicable_standards=t["standards"],
                    validation_rules=[r.rule_id for r in RULES],
                    scoring_weights=DEFAULT_WEIGHTS,
                ),
            ]
            db.add(tpl)
        for s in STANDARDS:
            std = Standard(
                standard_id=s["standard_id"],
                name=s["name"],
                description=s["content"].split("\n")[0],
                domain=s["domain"],
                classification=s["classification"],
                severity=s["severity"],
                effective_date=date(2025, 1, 1),
                version="1.0",
                owner="EA Standards Board (DEMO)",
                is_demo=True,
                validation_logic=", ".join(r.rule_id for r in RULES if r.standard_id == s["standard_id"]),
            )
            std.versions = [StandardVersion(version="1.0", content=s["content"], effective_date=date(2025, 1, 1), approval_status="approved", indexed=True)]
            db.add(std)
        await db.commit()

    await index_standards(db)

    if with_demo_architectures and (await db.execute(select(func.count(Architecture.id)))).scalar_one() == 0:
        templates = {t.code: t for t in (await db.execute(select(ArchitectureTemplate))).scalars()}
        storage = get_storage()
        for i, a in enumerate(DEMO_ARCHITECTURES, start=1):
            tpl = templates[a["template"]]
            arch = Architecture(
                reference=f"ARCH-DEMO-{i:03d}",
                name=a["name"],
                description=a["description"],
                domain=a["domain"],
                application=a["application"],
                business_owner=a["business_owner"],
                solution_architect=a["solution_architect"],
                technology_stack=a["technology_stack"],
                architecture_type=a["architecture_type"],
                environment=a["environment"],
                template_id=tpl.id,
                applicable_standards=next(t["standards"] for t in TEMPLATES if t["code"] == a["template"]),
                is_demo=True,
                created_by="solution.architect@demo.local",
                modified_by="solution.architect@demo.local",
            )
            db.add(arch)
            await db.flush()
            data = a["diagram"]()
            uri = await storage.put(f"{arch.id}/{a['file']}", data, "application/xml")
            db.add(
                ArchitectureDocument(
                    architecture_id=arch.id,
                    file_name=a["file"],
                    content_type="application/xml",
                    file_format=detect_format(a["file"]),
                    size_bytes=len(data),
                    sha256=sha256(data),
                    storage_uri=uri,
                    malware_scan_status="clean",
                    created_by="solution.architect@demo.local",
                    modified_by="solution.architect@demo.local",
                )
            )
        await db.commit()


async def index_standards(db: AsyncSession) -> int:
    index = get_index()
    count = 0
    for std in (await db.execute(select(Standard).where(Standard.is_deleted.is_(False)))).scalars():
        for v in std.versions:
            if isinstance(index, LocalHybridIndex) and v.approval_status != SEARCHABLE and v.chunk_count:
                count += v.chunk_count
                continue
            await db.refresh(v, attribute_names=["content"])
            v.chunk_count = index.upsert_standard(std.standard_id, std.name, std.domain, v.version, v.effective_date, v.approval_status, v.content)
            count += v.chunk_count
    await db.commit()
    return count
