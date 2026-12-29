"""MCP server exposing the routing tools (Model Context Protocol, official Python SDK / FastMCP).

Run over stdio for an MCP client:  python -m app.mcp_server
The caller is identified by `principal_id`, set by the MCP host from its verified session.
"""

from __future__ import annotations

import uuid
from typing import Any

from mcp.server.fastmcp import FastMCP

from app import tools as route_tools
from app.agent import RouterAgent
from app.config import get_settings
from app.llm import build_tiers
from app.store import Store, build_store

mcp = FastMCP("model-routing")
_state: dict[str, Any] = {}


def bind(store: Store) -> None:
    settings = get_settings()
    _state["store"] = store
    _state["agent"] = RouterAgent(store, build_tiers(settings), settings)


def _ensure() -> None:
    if "store" not in _state:
        bind(build_store(get_settings().database_url))


@mcp.tool(name="route.classify")
def route_classify(question: str) -> dict[str, Any]:
    """Classify a question as simple or complex with the active rule. Read only."""
    _ensure()
    version, rule = route_tools.effective_rule(_state["store"], "mcp-preview")
    label, score = route_tools.classify(question, rule)
    return {"label": label, "score": score, "rule_version": version}


@mcp.tool(name="answer.route")
def answer_route(principal_id: str, question: str) -> dict[str, Any]:
    """Answer a travel question through the router with fallback. Customer, platform or product role."""
    _ensure()
    result = _state["agent"].answer(principal_id, question, request_id=f"mcp-{uuid.uuid4().hex[:12]}")
    return {"route": result.route, "latency_ms": result.latency_ms, "quality": result.quality,
            "answer": result.answer}


@mcp.tool(name="report.latency")
def report_latency(principal_id: str) -> dict[str, Any]:
    """p50 latency and average quality by route. Platform or product role."""
    _ensure()
    route_tools.authorize(_state["store"], principal_id, route_tools.ROLES_CAN_READ_REPORTS)
    return route_tools.route_report(_state["store"])


if __name__ == "__main__":
    mcp.run()
