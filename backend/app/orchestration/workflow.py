"""LangGraph evaluation workflow: extract -> plan -> graph validation -> parallel specialists -> consolidate.

Specialists run concurrently (bounded by a semaphore) with per-agent timeout and retry; a failed agent is reported, not
silently dropped, and the consolidator scores only the domains that completed."""

import asyncio
import time
from collections.abc import Awaitable, Callable
from typing import Any, TypedDict

from langgraph.graph import END, StateGraph

from app.agents.consolidator import consolidate
from app.agents.specialists import BY_CODE
from app.agents.supervisor import plan
from app.core.config import get_settings
from app.evaluation import graph as graph_checks
from app.schemas.agent import AgentResult
from app.schemas.canonical import CanonicalArchitecture

ProgressFn = Callable[[str, int, dict | None], Awaitable[None]]


class EvalState(TypedDict, total=False):
    model: CanonicalArchitecture
    architecture_type: str
    enabled_agents: set[str]
    standards: list[str]
    weights: dict[str, float] | None
    standard_settings: dict | None
    context: dict[str, Any]
    plan: Any
    graph_findings: list
    results: list[AgentResult]
    failures: dict[str, str]
    scorecard: Any
    summary: str
    conflicts: list[dict]
    tokens: dict[str, int]


def build_workflow(progress: ProgressFn):
    settings = get_settings()

    async def plan_node(state: EvalState) -> EvalState:
        await progress("planning", 30, None)
        p = plan(state["architecture_type"], state["model"], state["enabled_agents"], state["standards"])
        for code, reason in p.skipped_agents.items():
            await progress("planning", 30, {"agent_code": code, "status": "skipped", "summary": reason})
        return {"plan": p}

    async def graph_node(state: EvalState) -> EvalState:
        await progress("graph_validation", 35, None)
        return {"graph_findings": graph_checks.validate(state["model"])}

    async def specialists_node(state: EvalState) -> EvalState:
        sem = asyncio.Semaphore(settings.agent_max_concurrency)
        codes = state["plan"].agents
        done = 0
        results: list[AgentResult] = []
        failures: dict[str, str] = {}
        ctx = {**state.get("context", {}), "graph_findings": state["graph_findings"]}

        async def run_one(code: str):
            nonlocal done
            agent = BY_CODE[code]
            async with sem:
                for attempt in range(1, settings.agent_max_retries + 2):
                    start = time.perf_counter()
                    await progress("agents_running", None, {"agent_code": code, "status": "running", "attempt": attempt})
                    try:
                        result = await asyncio.wait_for(agent.run(state["model"], ctx), timeout=settings.agent_timeout_seconds)
                        results.append(result)
                        done += 1
                        await progress(
                            "agents_running",
                            40 + int(45 * done / max(1, len(codes))),
                            {
                                "agent_code": code,
                                "status": "completed",
                                "attempt": attempt,
                                "result": result,
                                "duration_ms": int((time.perf_counter() - start) * 1000),
                            },
                        )
                        return
                    except Exception as exc:  # noqa: BLE001 - surfaced as agent failure
                        msg = "Timed out" if isinstance(exc, asyncio.TimeoutError) else f"{type(exc).__name__}: {exc}"
                        if attempt > settings.agent_max_retries:
                            failures[code] = msg
                            done += 1
                            await progress("agents_running", None, {"agent_code": code, "status": "failed", "attempt": attempt, "error": msg})
                            return
                        await asyncio.sleep(0.2 * attempt)

        await asyncio.gather(*(run_one(c) for c in codes))
        return {"results": results, "failures": failures}

    async def consolidate_node(state: EvalState) -> EvalState:
        await progress("consolidating", 90, {"agent_code": "consolidator", "status": "running", "attempt": 1})
        card, summary, conflicts, tin, tout = await consolidate(state["results"], state.get("weights"), state.get("standard_settings"))
        await progress("consolidating", 95, {"agent_code": "consolidator", "status": "completed", "attempt": 1, "summary": summary})
        return {"scorecard": card, "summary": summary, "conflicts": conflicts, "tokens": {"input": tin, "output": tout}}

    g = StateGraph(EvalState)
    g.add_node("supervisor", plan_node)
    g.add_node("graph_validation", graph_node)
    g.add_node("specialists", specialists_node)
    g.add_node("consolidate", consolidate_node)
    g.set_entry_point("supervisor")
    g.add_edge("supervisor", "graph_validation")
    g.add_edge("graph_validation", "specialists")
    g.add_edge("specialists", "consolidate")
    g.add_edge("consolidate", END)
    return g.compile()


async def run_evaluation(
    model: CanonicalArchitecture,
    architecture_type: str,
    enabled_agents: set[str],
    standards: list[str],
    weights: dict[str, float] | None,
    context: dict,
    progress: ProgressFn,
    standard_settings: dict | None = None,
) -> EvalState:
    workflow = build_workflow(progress)
    return await workflow.ainvoke(
        {
            "model": model,
            "architecture_type": architecture_type,
            "enabled_agents": enabled_agents,
            "standards": standards,
            "weights": weights,
            "standard_settings": standard_settings,
            "context": context,
        }
    )
