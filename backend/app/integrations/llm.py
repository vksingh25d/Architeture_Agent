"""LLM gateway. Azure OpenAI (managed identity, JSON-schema structured output) or a deterministic MOCK reasoner for local dev.

The mock never fabricates evidence: it only judges a control from text actually present in the canonical model and the
retrieved standard chunks, and returns `insufficient_evidence` when neither supports a conclusion."""

import json
import re
from dataclasses import dataclass

from app.core.config import get_settings

PROMPT_VERSION = "semantic-control-v1.2"

SYSTEM_PROMPT = """You are an enterprise architecture reviewer. Judge ONE control against the architecture model.
Use ONLY the provided architecture JSON and standard excerpts. Never invent components, protocols or evidence.
If the evidence is not sufficient to decide, return status "insufficient_evidence".
Return JSON: {"status": "compliant|partially_compliant|non_compliant|not_applicable|insufficient_evidence",
"rationale": str, "evidence_component_ids": [str], "recommendation": str, "confidence": float 0-1}"""


@dataclass
class LlmJudgement:
    status: str
    rationale: str
    evidence_component_ids: list[str]
    recommendation: str
    confidence: float
    input_tokens: int
    output_tokens: int
    provider: str


def _tokens(text: str) -> int:
    return max(1, len(text) // 4)


class MockLlm:
    provider = "mock"
    name = "MOCK LLM reasoner (deterministic, local dev)"

    async def judge_control(self, control: dict, architecture: dict, excerpts: list[str]) -> LlmJudgement:
        blob = json.dumps(architecture).lower()
        positive = [k.lower() for k in control.get("evidence_keywords", [])]
        negative = [k.lower() for k in control.get("violation_keywords", [])]
        hits = [k for k in positive if k in blob]
        violations = [k for k in negative if re.search(rf"\b{re.escape(k)}\b", blob)]
        comp_ids = [c["id"] for c in architecture.get("components", []) if any(k in json.dumps(c).lower() for k in hits + violations)]
        prompt = SYSTEM_PROMPT + json.dumps(control) + blob[:4000] + " ".join(excerpts)
        if not excerpts:
            status, rationale, conf = "insufficient_evidence", "No approved standard excerpt was retrieved for this control.", 0.3
        elif violations:
            status, rationale, conf = "non_compliant", f"Architecture shows {', '.join(violations)} which the standard prohibits.", 0.78
        elif positive and len(hits) == len(positive):
            status, rationale, conf = "compliant", f"Architecture evidences {', '.join(hits)}.", 0.82
        elif hits:
            status, rationale, conf = "partially_compliant", f"Only partial evidence found: {', '.join(hits)}.", 0.65
        else:
            status, rationale, conf = "insufficient_evidence", "The diagram does not show evidence for this control.", 0.5
        return LlmJudgement(status, f"[MOCK LLM] {rationale}", comp_ids, control.get("recommendation", ""), conf, _tokens(prompt), 120, self.provider)

    async def summarize(self, title: str, bullet_points: list[str]) -> tuple[str, int, int]:
        text = f"{title}: " + "; ".join(bullet_points[:6])
        return f"[MOCK LLM summary] {text}", _tokens(text), _tokens(text) // 2


class AzureOpenAiLlm:
    provider = "azure-openai"
    name = "Azure OpenAI"

    def __init__(self):
        from azure.identity.aio import DefaultAzureCredential, get_bearer_token_provider
        from openai import AsyncAzureOpenAI

        s = get_settings()
        token_provider = get_bearer_token_provider(DefaultAzureCredential(), "https://cognitiveservices.azure.com/.default")
        self.client = AsyncAzureOpenAI(azure_endpoint=s.azure_openai_endpoint, azure_ad_token_provider=token_provider, api_version=s.azure_openai_api_version)
        self.deployment = s.azure_openai_chat_deployment

    async def judge_control(self, control: dict, architecture: dict, excerpts: list[str]) -> LlmJudgement:
        user = json.dumps({"control": control, "architecture": architecture, "standard_excerpts": excerpts})
        resp = await self.client.chat.completions.create(
            model=self.deployment,
            temperature=0,
            response_format={"type": "json_object"},
            messages=[{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user}],
        )
        data = json.loads(resp.choices[0].message.content or "{}")
        known = {c["id"] for c in architecture.get("components", [])}
        return LlmJudgement(
            status=data.get("status", "insufficient_evidence"),
            rationale=data.get("rationale", ""),
            evidence_component_ids=[c for c in data.get("evidence_component_ids", []) if c in known],  # drop hallucinated ids
            recommendation=data.get("recommendation", ""),
            confidence=float(data.get("confidence", 0.5)),
            input_tokens=resp.usage.prompt_tokens if resp.usage else 0,
            output_tokens=resp.usage.completion_tokens if resp.usage else 0,
            provider=self.provider,
        )

    async def summarize(self, title: str, bullet_points: list[str]) -> tuple[str, int, int]:
        resp = await self.client.chat.completions.create(
            model=self.deployment,
            temperature=0,
            messages=[
                {"role": "system", "content": "Write a concise 3-sentence executive summary using only the given points."},
                {"role": "user", "content": f"{title}\n" + "\n".join(bullet_points)},
            ],
        )
        usage = resp.usage
        return resp.choices[0].message.content or "", usage.prompt_tokens if usage else 0, usage.completion_tokens if usage else 0


_llm = None


def get_llm():
    global _llm
    if _llm is None:
        s = get_settings()
        _llm = AzureOpenAiLlm() if s.llm_provider == "azure" and s.azure_openai_endpoint else MockLlm()
    return _llm
