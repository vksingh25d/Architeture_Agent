"""DEMO architecture templates."""

COMMON_VIEWS = [
    {"name": "Context view", "keywords": ["user", "external", "context"]},
    {"name": "Deployment view", "keywords": ["vnet", "subnet", "zone", "region"]},
    {"name": "Security view", "keywords": ["entra", "key vault", "waf", "firewall"]},
    {"name": "Data flow view", "keywords": ["https", "tls", "amqps", "sql"]},
]
COMMON_META = ["business_owner", "solution_architect", "domain", "environment", "technology_stack"]

TEMPLATES: list[dict] = [
    {
        "code": "SOLUTION",
        "name": "Solution Architecture",
        "architecture_type": "solution",
        "description": "End-to-end solution architecture for business applications.",
        "required_components": [
            {"type": "identity", "label": "Identity provider", "severity": "high"},
            {"type": "monitoring", "label": "Monitoring and logging", "severity": "high"},
            {"type": "key_vault", "label": "Secrets management", "severity": "high"},
            {"type": "database", "label": "Data store", "severity": "medium", "mandatory": False},
        ],
        "standards": ["SEC-001", "SEC-002", "SEC-003", "SEC-004", "IAM-001", "CLD-002", "API-001", "NFR-001", "DR-001", "OBS-001"],
    },
    {
        "code": "APPLICATION",
        "name": "Application Architecture",
        "architecture_type": "application",
        "description": "Internal structure of a single application.",
        "required_components": [
            {"type": "identity", "label": "Identity provider", "severity": "high"},
            {"type": "monitoring", "label": "Application monitoring", "severity": "medium"},
        ],
        "standards": ["SEC-003", "IAM-001", "OBS-001", "API-002"],
    },
    {
        "code": "INTEGRATION",
        "name": "Integration Architecture",
        "architecture_type": "integration",
        "description": "APIs, messaging and system-to-system integration.",
        "required_components": [
            {"type": "api_management", "label": "API gateway", "severity": "high"},
            {"type": "queue", "label": "Message broker", "severity": "medium"},
        ],
        "standards": ["API-001", "API-002", "INT-002", "SEC-003"],
    },
    {
        "code": "DATA",
        "name": "Data Architecture",
        "architecture_type": "data",
        "description": "Data platforms, pipelines and analytics.",
        "required_components": [
            {"type": "storage", "label": "Data lake / storage", "severity": "high"},
            {"type": "key_vault", "label": "Key management", "severity": "high"},
        ],
        "standards": ["DAT-001", "DAT-002", "SEC-002", "DR-001"],
    },
    {
        "code": "INFRASTRUCTURE",
        "name": "Infrastructure Architecture",
        "architecture_type": "infrastructure",
        "description": "Networks, compute and platform infrastructure.",
        "required_components": [
            {"type": "firewall", "label": "Network firewall", "severity": "high"},
            {"type": "monitoring", "label": "Monitoring", "severity": "high"},
        ],
        "standards": ["CLD-001", "SEC-005", "NFR-001", "OBS-001"],
    },
    {
        "code": "CLOUD",
        "name": "Cloud Architecture",
        "architecture_type": "cloud",
        "description": "Azure landing-zone workloads.",
        "required_components": [
            {"type": "identity", "label": "Microsoft Entra ID", "severity": "high"},
            {"type": "monitoring", "label": "Azure Monitor", "severity": "high"},
            {"type": "key_vault", "label": "Azure Key Vault", "severity": "high"},
        ],
        "standards": ["CLD-001", "CLD-002", "CLD-003", "SEC-001", "SEC-002", "CST-001"],
    },
    {
        "code": "SECURITY",
        "name": "Security Architecture",
        "architecture_type": "security",
        "description": "Security controls and threat surface.",
        "required_components": [
            {"type": "identity", "label": "Identity provider", "severity": "critical"},
            {"type": "firewall", "label": "Firewall / WAF", "severity": "critical"},
            {"type": "key_vault", "label": "Key Vault", "severity": "high"},
        ],
        "standards": ["SEC-001", "SEC-002", "SEC-003", "SEC-004", "SEC-005", "IAM-001"],
    },
    {
        "code": "AIML",
        "name": "AI/ML Architecture",
        "architecture_type": "ai_ml",
        "description": "Generative AI and machine learning solutions.",
        "required_components": [
            {"type": "ai_service", "label": "AI model endpoint", "severity": "high"},
            {"type": "search", "label": "Grounding / vector search", "severity": "medium"},
            {"type": "identity", "label": "Identity provider", "severity": "high"},
        ],
        "standards": ["AI-001", "SEC-003", "DAT-001", "OBS-001"],
    },
]
