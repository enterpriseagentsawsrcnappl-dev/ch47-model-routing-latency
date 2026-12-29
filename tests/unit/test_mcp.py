import asyncio

from app import mcp_server
from app.store import MemoryStore
from app.seed import seed
from app.tools import pointer


def _bind():
    store = MemoryStore()
    seed(store)
    pointer(store)
    mcp_server.bind(store)


def test_mcp_server_exposes_three_routing_tools():
    names = {t.name for t in asyncio.run(mcp_server.mcp.list_tools())}
    assert names == {"route.classify", "answer.route", "report.latency"}


def test_mcp_classify_and_answer_route_work():
    _bind()
    assert "simple" in str(asyncio.run(mcp_server.mcp.call_tool("route.classify", {"question": "Can I bring a bag?"})))
    result = asyncio.run(mcp_server.mcp.call_tool("answer.route", {"principal_id": "customer-demo", "question": "Can I bring a bag?"}))
    assert "small" in str(result)
