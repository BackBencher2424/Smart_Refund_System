"""Model Context Protocol server: lets Claude Desktop, Claude Code, Cursor or any MCP client
call the refund triage tools directly.

    python -m mcp_server.server            # stdio transport (Claude Desktop / Claude Code)
    python -m mcp_server.server --http     # streamable HTTP on :8765
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

try:  # MCP Python SDK 2.x
    from mcp.server.mcpserver import MCPServer as _Server  # noqa: E402
    _V2 = True
except ImportError:  # SDK 1.x
    from mcp.server.fastmcp import FastMCP as _Server  # noqa: E402
    _V2 = False

from refundbot.pipeline import triage  # noqa: E402
from refundbot.retrieval import get_retriever  # noqa: E402
from refundbot.schemas import Mode, TriageRequest  # noqa: E402

mcp = _Server("smart-refund-support", instructions="Retail refund and return triage grounded in Best Buy, "
              "Amazon, Target, Walmart and FTC policies. Call triage_refund for a decision label with citations.")


@mcp.tool()
def triage_refund(query: str, mode: str = "rag", retailer: Optional[str] = None, model: Optional[str] = None) -> dict:
    """Classify a customer's refund/return request as APPROVE, DENY, INFO_NEEDED, MANUAL_REVIEW or ABSTAIN,
    with a rationale and policy citations. mode: retrieval_only | rag | llm_only.
    retailer: optional filter (Best Buy, Amazon, Target, Walmart)."""
    r = triage(TriageRequest(query=query, mode=Mode(mode), retailer=retailer, model=model))
    return {"decision": r.decision.value, "rationale": r.rationale, "customer_message": r.customer_message,
            "missing_info": r.missing_info, "citations": r.citations, "guardrail_flags": r.guardrails.flags,
            "model": r.model}


@mcp.tool()
def search_policies(query: str, k: int = 4, retailer: Optional[str] = None) -> list[dict]:
    """Search the retail return-policy knowledge base and return the best matching passages."""
    return [{"chunk_id": c.chunk_id, "retailer": c.retailer, "section": c.section, "text": c.text,
             "source_url": c.source_url} for c in get_retriever().search(query, k, retailer)]


@mcp.resource("policies://index")
def policy_index() -> str:
    """List of every policy section in the knowledge base."""
    return "\n".join(f"{c.chunk_id}\t{c.retailer}\t{c.section}" for c in get_retriever().chunks)


if __name__ == "__main__":
    if "--http" in sys.argv:
        if _V2:
            mcp.run("streamable-http", port=8765)
        else:
            mcp.settings.port = 8765
            mcp.run("streamable-http")
    else:
        mcp.run("stdio")
