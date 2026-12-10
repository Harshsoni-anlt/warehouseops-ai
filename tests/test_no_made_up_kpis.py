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
serves no warehouse_ sample at all, and a third that the Documentation page
quotes none of the speed-up figures nothing in this repo measures, nor the
tool and agent counts carried over from upstream.

Runs offline in about a second: no LLM, database, Redis or torch.
"""

import asyncio
from dataclasses import asdict
from pathlib import Path

from src.api.agents.operations.action_tools import OperationsActionTools
from src.api.agents.operations.operations_agent import (
    OperationsCoordinationAgent,
    OperationsQuery,
)
from src.api.services.mcp.adapters.wms_adapter import WMSAdapter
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


def test_documentation_quotes_no_unmeasured_figures():
    # Speed-up figures carried over from upstream; nothing in this repo measures them.
    # Tool and agent counts also came from upstream, and nothing kept them in step with
    # the code: the planner routes to six agents, not five, and of the per-agent tool
    # counts only forecasting's matched what the app registers over MCP.
    page = (Path(__file__).resolve().parent.parent
            / "src/ui/web/src/pages/Documentation.tsx").read_text()
    figures = ["by 95%", "50-90%", "50-80%", "95% reduction", "100-200ms",
               "34+", "5 Agents", "5 Specialized Agents",
               "8 tools for", "7 tools for", "6 tools for", "5 tools for"]
    assert [f for f in figures if f in page] == []
