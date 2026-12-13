# SPDX-License-Identifier: Apache-2.0
"""Pick accuracy and the KPIs around it must be measured or shown as n/a.

Nothing in the database records pick errors, labour hours, order lines or
deliveries, yet four unwired stubs hard-coded figures for them (pick accuracy
98.5%, 99.5% and 0.98, among others). This calls each stub and checks that
every such figure is None with a reason, and that the legacy operations agent's
fallback answer and the context it gives the model say "n/a" with the reason.
It also checks that GET /api/v1/metrics publishes no pick accuracy: the gauge
was registered at import, nothing set it, and it was served as 0.0. Seven more
gauges were served the same way, so a second test checks that the endpoint
serves no warehouse_ sample at all, and that the MCP agents and status
endpoints derive every status and tool count from what is registered. A third
checks that the Documentation page quotes none of the speed-up figures nothing
in this repo measures, nor the tool and agent counts carried over from
upstream, that no page calls the app production-ready, and that it does not
say a guardrails setting is enabled when that setting falls back.

Runs offline in about a second: no LLM, database, Redis or torch.
"""

import asyncio
import re
from dataclasses import asdict
from pathlib import Path
from types import SimpleNamespace

from src.api.agents.operations.action_tools import OperationsActionTools
from src.api.agents.operations.operations_agent import (
    OperationsCoordinationAgent,
    OperationsQuery,
)
from src.api.routers import mcp
from src.api.services.mcp.adapters.wms_adapter import WMSAdapter
from src.api.services.mcp.tool_discovery import ToolDiscoveryService
from src.api.services.monitoring.metrics import get_metrics_response
from src.retrieval.caching.cache_integration import CachedQueryProcessor

_LOOP = asyncio.new_event_loop()  # own loop, so the result does not depend on test order


def teardown_module():
    _LOOP.close()


# The functions under test do not use `self`, so they are called unbound with
# None: no instance, so nothing connects to anything. (WMSAdapter is abstract
# and cannot be instantiated at all.)
agent = OperationsCoordinationAgent


def test_no_fixed_kpi_numbers():
    workforce = agent._simulate_workforce_data(None)
    kpis = asdict(_LOOP.run_until_complete(OperationsActionTools._generate_current_kpis(None)))
    cache = _LOOP.run_until_complete(
        CachedQueryProcessor._generate_workforce_data(None)
    )["productivity_metrics"]
    wms = _LOOP.run_until_complete(
        WMSAdapter._get_warehouse_metrics(None, date_from="2026-12-01", date_to="2026-12-07")
    )
    sources = {
        "operations_agent workforce": workforce["productivity_metrics"],
        "cache warming workforce": cache,
        "wms get_warehouse_metrics": wms["data"]["metrics"],
        **{f"publish_kpis {k}": v for k, v in kpis.items() if isinstance(v, dict)},
    }
    numbers = {f"{src}: {key}": value for src, values in sources.items()
               for key, value in values.items() if value is not None and key != "reason"}
    assert numbers == {}
    assert kpis["note"]
    assert wms["data"]["reason"]
    assert cache["reason"]

    context = agent._build_retrieved_context(None, {"workforce_info": workforce})
    answer = agent._generate_fallback_response(
        None,
        OperationsQuery(intent="workforce", entities={}, context={}, user_query="pick accuracy?"),
        {"workforce_info": workforce},
    ).natural_language
    for text in (context, answer):
        assert "Accuracy rate: n/a (no pick-error or labour-hours data recorded)" in text
        assert "None" not in text and "98.5" not in text

    # What GET /api/v1/metrics serves.
    assert b"pick_accuracy" not in get_metrics_response().body


def test_metrics_endpoint_serves_no_unset_gauges():
    # GET /api/v1/metrics returns get_metrics_response(). Nothing in a running app
    # sets a warehouse_ series (only the sample generator does, and nothing starts
    # it), so an unlabelled one is served as its default, 0.0, which looks like a
    # measurement. The system info series was a constant (version 1.0.0 while the
    # app says 0.1.0). Labelled families with no sample print only HELP and TYPE
    # lines: an absent series, which is the honest form.
    body = get_metrics_response().body.decode()
    served = {line.split("{")[0].split(" ")[0]
              for line in body.splitlines() if line.startswith("warehouse_")}
    assert served == set()

    # GET /api/v1/mcp/agents and /api/v1/mcp/status served "operational" for every
    # agent, the framework and four services as literals, and a tool count of 5 for
    # Document, which has no MCP adapter. Register one empty safety adapter, leave
    # discovery stopped: only safety may claim an adapter, nothing a tool or a running
    # service.
    discovery = ToolDiscoveryService()
    _LOOP.run_until_complete(discovery.register_discovery_source(
        "safety_action_tools", SimpleNamespace(tools={}), "mcp_adapter"))
    saved, mcp._mcp_services = mcp._mcp_services, {
        "tool_discovery": discovery, "tool_binding": None, "tool_routing": None, "tool_validation": None}
    try:
        agents = _LOOP.run_until_complete(mcp.get_mcp_agents())["agents"]
        status = _LOOP.run_until_complete(mcp.get_mcp_status())
    finally:
        mcp._mcp_services = saved
    assert agents["safety"]["status"] == "MCP-style adapter registered" and agents["safety"]["mcp_enabled"]
    assert {n for n, a in agents.items() if a["status"] != "no MCP-style adapter"} == {"safety"}
    assert [n for n, a in agents.items() if n != "safety" and a["mcp_enabled"]] == []
    assert [n for n, a in agents.items() if a.get("tool_count")] == []
    assert status["status"] == "stopped"
    assert status["services"] == {"tool_discovery": "initialised", "tool_binding": "not initialised",
                                  "tool_routing": "not initialised", "tool_validation": "not initialised"}


def test_documentation_quotes_no_unmeasured_figures():
    # Speed-up figures carried over from upstream; nothing in this repo measures them.
    # Tool and agent counts also came from upstream, and nothing kept them in step with
    # the code: the planner routes to six agents, not five, and of the per-agent tool
    # counts only forecasting's matched what the app registers over MCP.
    pages = Path(__file__).resolve().parent.parent / "src/ui/web/src/pages"
    page = (pages / "Documentation.tsx").read_text()
    figures = ["by 95%", "50-90%", "50-80%", "95% reduction", "100-200ms",
               "34+", "5 Agents", "5 Specialized Agents",
               "8 tools for", "7 tools for", "6 tools for", "5 tools for",
               # the forecast is a 30-day heuristic, and there is no OCR or vision model
               "Demand forecasting with 4 scikit-learn models", "70B vision model"]
    assert [f for f in figures if f in page] == []
    # "Production Ready" chips and banners came from upstream too. The README's own
    # limits say SQLite is wrong for concurrent production load. Checked on every page.
    claims = {p.name: re.findall(r"production[- ](?:ready|grade)", p.read_text(), re.I)
              for p in sorted(pages.glob("*.tsx"))}
    assert {name: found for name, found in claims.items() if found} == {}
    # The guardrails SDK looks for its config in src/data/config/guardrails, which does
    # not exist, so USE_NEMO_GUARDRAILS_SDK=true falls back to pattern matching.
    if not (pages.parents[3] / "data/config/guardrails").exists():
        assert "Enabled via <code>USE_NEMO_GUARDRAILS_SDK" not in page
    # So the guardrails that run by default are pattern rules, and the hybrid retriever's
    # ChromaDB step is a placeholder that returns nothing: no headline chip or stack row
    # names NeMo Guardrails or hybrid RAG as what runs.
    readme = (pages.parents[4] / "README.md").read_text()
    assert [c for c in ('<Chip label="NeMo Guardrails"', '<Chip label="Hybrid RAG"') if c in page] == []
    assert "| **NeMo Guardrails** (open source) |" not in readme
    # Nothing queries ChromaDB yet, so no step or diagram shows retrieval reading vectors.
    assert "ChromaDB (semantic)" not in readme
    assert "SQLite + vectors" not in (pages / "Overview.tsx").read_text()
    assert "semantic search (ChromaDB)" not in readme and "cuVS" not in page
    # Pattern rules check /api/v1/chat only; the reasoning routes have no guardrail call.
    assert "every user input and AI response" not in page and "routing, guardrails and web console" not in readme
    # The Documentation page shows the upstream diagram; it must not call it this build.
    assert "The diagram above shows the complete system architecture" not in page
    # Start Here's sparklines were fixed arrays drawn as if they were live trends.
    assert "spark:" not in (pages / "Overview.tsx").read_text()
