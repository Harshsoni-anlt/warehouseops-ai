# WarehouseOps AI

**A multi-agent warehouse operations assistant that runs on your own laptop: you ask about stock, equipment and safety in plain language, and it answers from a local SQLite database using a Groq API key or a local Ollama model.**

[![License: Apache 2.0](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](https://opensource.org/licenses/Apache-2.0)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)

![WarehouseOps AI walkthrough](docs/demo.gif)

*Recorded in December 2026 from the current app on seeded demo data with no model key, so the assistant and document extraction are not shown.*

> Built on an Apache-2.0 multi-agent warehouse reference architecture published
> by NVIDIA — the kind of reference implementation that exists to be built on.
> The infrastructure layer is entirely replaced and a large amount is new or
> rewritten; see [What I changed](#what-i-changed). Upstream attribution is in
> [NOTICE](NOTICE).

## Run it

You need Python 3.11 or newer and Node 18.17 or newer (20 is what the console is developed on).

```bash
git clone https://github.com/Harshsoni-anlt/warehouseops-ai.git
cd warehouseops-ai
./run.sh
```

The first run creates a virtualenv, installs dependencies, writes a `.env`, and creates and seeds the SQLite database: 16 inventory items, 12 equipment assets, 180 days of stock movements, 40 tasks and 14 safety incidents. It takes a few minutes. After that the API is at http://localhost:8000/docs.

In a second terminal, start the console:

```bash
./run_frontend.sh
```

1. Open http://localhost:3001. It opens on the sample warehouse.
2. With no key, the pages that read the database work. The assistant and document extraction need a Groq key, or a local Ollama model (see "No API key?" under [Quick start](#quick-start)).
3. Add a [Groq API key](https://console.groq.com/keys) to `.env` as `GROQ_API_KEY=gsk_...`, restart `./run.sh`, and ask *"Which items are below reorder point?"*. The chat shows which agent answered and the terms that routed the question there.
4. Upload a CSV on the Import Data screen. Switch on "Replace existing ... first" to clear the sample rows for that dataset. Left off, your rows are added to the sample ones.

The code also runs against a local Ollama model with `LLM_PROVIDER=ollama`. That setup, more detail and a `curl` example are in [Quick start](#quick-start).

## Limits

- Routing is rule-based keyword scoring. 29 test cases pin it, 4 of them substring traps such as "bolts" matching `bol`. A question that scores below the threshold on every rule is treated as general chat.
- The tests check routing, SQL translation, vector search and that the inventory agent reports a missing item as missing. Nothing in the repo measures answer quality or response time.
- SQLite is one file with one writer. That suits one person on a laptop and is wrong for concurrent load. More in [Known limitations](#known-limitations).
- With the default `LLM_PROVIDER=groq`, Groq's API receives your question, the database rows fetched to answer it, and the first 6,000 characters of each uploaded document's text. `LLM_PROVIDER=ollama` sends these calls to a local Ollama server instead.
- Both servers listen on all network interfaces and the console signs in with a default account, so run it on a network you trust.

---

## What it actually does

Ask it operational questions in plain language — *"Which items are below reorder point?"*, *"Where are the Acme Steel Bolts stored?"*, *"Which forklifts are in maintenance?"* — and a planner routes the request to specialist agents that query the live database; stock answers come from its rows, not the model.

Then **upload your own CSV** and it answers from your rows, added to the sample ones or replacing them if you switch that on.

| | |
|---|---|
| **Ask in plain language** | A LangGraph planner classifies the question and routes it to the inventory, equipment, operations, safety, forecasting or document agent. The chat shows which agent answered and which terms triggered the routing. |
| **Answers are grounded** | Stock answers come from SQL rows, not from the model. If an item isn't there, it says so instead of inventing a quantity. |
| **Bring your own data** | Upload a CSV of inventory, stock movements or equipment. Your rows are added to the sample data, or replace it for that dataset if you switch that on. |
| **Read documents** | Drop in an invoice or a filing — text extraction plus an LLM pulls vendor, dates, totals and line items into a table. |
| **Forecast demand** | Train scikit-learn models on movement history, compare MAPE across model types, get reorder recommendations. |
| **MCP-style tools** | 19 agent actions exposed as discoverable MCP-style tools, run in-process (nothing speaks the MCP wire protocol), with a dashboard to search and execute them. |

## What I changed

The reference architecture assumed a GPU cluster, a managed vector database,
TimescaleDB and a paid inference endpoint — so nobody without that stack could
run it. The components that needed proprietary or GPU infrastructure were
removed before this repository's first commit (so its history cannot give a file
count, and I don't claim one) and the whole infrastructure layer was replaced.
Everything below is my work:

**Infrastructure, swapped behind the existing interfaces**
- Inference → Groq's hosted API, or a local Ollama server
- Embeddings → `sentence-transformers` on CPU
- Vector store → ChromaDB, persisted to disk; retrieval does not query it yet (the hybrid retriever's vector step returns no results)
- Database → SQLite, including a translation shim for the PostgreSQL idioms the
  original queries used (`$n` placeholders, `NOW()`, `::casts`, `ILIKE`,
  `INTERVAL`, `EXTRACT`, and `STDDEV`/`VARIANCE` registered as SQLite aggregates)
- Forecast training → scikit-learn on CPU, with a real chronological split

**Bugs found and fixed while making it actually work**
- The intent classifier matched keywords as *substrings*, so `"Acme Steel Bolts"`
  matched `bol` (bill of lading) and every stock question was answered by the
  document agent. Replaced with whole-word weighted scoring; 29 regression tests
  pin the traps.
- Asking *"show me recent safety incidents"* matched the word "incident", fell
  into the reporting branch, and **filed a new incident describing the question**.
  A read query writing to the database. Added a read intent and a read-only
  incident tool.
- The MCP-style tool registry keyed tools on a fresh UUID per discovery pass, so the 18 tools
  registered at the time had grown to 90 duplicate entries (`git show 84e10cf`).
  There are 19 now; `tests/test_mcp_tool_count.py` counts them.
- `GET /document/status` read the database while the pipeline wrote only a JSON
  file, so a finished document reported "Preprocessing 0%" indefinitely.
- A duplicated flex container meant every page rendered in a ~60%-wide column.
- Documents with no extractable text were scored 4.2/5 and auto-approved. They
  are now flagged for review, and the API response says why.

**New**
- A dedicated inventory agent that answers from SQL rows rather than the model
- An Import Data screen so you can load your own CSVs
- Routing transparency in the chat — which agent answered, and which terms
  triggered it
- 55 tests where there were none for this layer

## Why this exists

Enterprise "agentic operations" demos usually assume a GPU cluster, a managed vector database and a paid inference endpoint. This project rebuilds the same architecture so it runs on a laptop for ₹0:

| Concern | Typical enterprise stack | Here |
|---|---|---|
| Chat LLM | Paid, hosted inference | **Groq**, or **local Ollama** |
| Embeddings | Hosted embedding API | **sentence-transformers** (local, CPU) |
| Vector store | Managed vector DB server | **ChromaDB** (local, persistent); retrieval does not query it yet |
| Relational data | PostgreSQL / TimescaleDB | **SQLite** (single file, auto-seeded) |
| Forecasting | GPU training cluster | **scikit-learn** on CPU |
| Orchestration | Same | **LangGraph** planner + MCP-style tool discovery |
| Guardrails | Hosted guardrails API or framework | **Pattern rules** check chat messages and answers; the NeMo Guardrails SDK is optional (`USE_NEMO_GUARDRAILS_SDK`, off by default) and currently falls back to them |

Every backend was swapped behind a stable interface, so the multi-agent design, tool routing and web console are unchanged; only the infrastructure got cheaper.

## Architecture

```
        React console  ──HTTP──▶  FastAPI
                                     │
                             LangGraph planner
                                     │
                     ┌───────────────┼───────────────┐
         MCP-style tool discovery + pattern-rule guardrails + memory
                                     │
   ┌──────────┬──────────┬──────────┬──────────┬──────────┐
 Inventory  Equipment   Safety   Forecasting  Document   … agents
   │            │          │          │           │
   └─────────────── SQLite (structured retrieval) ───────────────┘
                                     │
                        Groq / Ollama  ·  local embeddings
```

- **Planner** — a LangGraph state machine picks the agent and composes the answer. Routing is rule-based and scored (`src/api/graphs/intent_rules.py`), with the matched terms surfaced in the UI so you can see *why* a question went where it did.
- **Agents** — inventory, equipment, operations, safety, forecasting and document extraction, each with its own tools and data.
- **Retrieval** — SQL lookups against SQLite. ChromaDB is set up, but retrieval does not query it yet.
- **Guardrails & memory** — pattern-rule checks on chat messages and answers, plus conversation memory.

---

## Quick start

> **Runs on your machine, not a hosted demo.** Two commands, plus a Groq API key or a local Ollama model for the assistant.

**You need:** Python 3.11+ and Node 18.17+.
**Optional:** a [Groq API key](https://console.groq.com/keys), or a local Ollama model ("No API key?" below). Without either, the pages that read the database work; the assistant and document extraction need one of them.

```bash
git clone https://github.com/Harshsoni-anlt/warehouseops-ai.git
cd warehouseops-ai

./run.sh            # backend  → http://localhost:8000/docs
```

`run.sh` creates a virtualenv, installs dependencies, writes a `.env` with a
random JWT secret, and **creates and seeds the SQLite database** — 16 inventory
SKUs, 12 equipment assets, ~3,300 stock movements across 180 days, 40 tasks, 14
safety incidents and equipment telemetry, so no page is empty. First run takes a
few minutes (it downloads PyTorch); after that it starts in seconds.

To enable the assistant, add your key to `.env` (or use Ollama, below):

```bash
GROQ_API_KEY=gsk_your_key_here
```

In a second terminal:

```bash
./run_frontend.sh   # console → http://localhost:3001
```

Or ask a question straight from the API:

```bash
curl -s -X POST localhost:8000/api/v1/chat \
  -H "Content-Type: application/json" \
  -d '{"message":"Which items are below reorder point?"}'
```

**No API key?** Set `LLM_PROVIDER=ollama` and `LLM_MODEL=qwen2.5:7b-instruct`
in `.env`, then run `ollama pull qwen2.5:7b-instruct`, a one-off download of the
chat model. The assistant's calls then go to that local server. The app still
goes online:

- The console loads its fonts from Google when it opens.
- The embedding model is downloaded from Hugging Face on the first run, and each
  later run of the API looks it up there again when it first needs it, unless
  you start the API with `HF_HUB_OFFLINE=1`.
- `GUARDRAILS_USE_API=true`, off by default, sends each chat message and answer
  to Groq for a safety check, whatever `LLM_PROVIDER` says.

Stuck? See [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md).

---

## Use your own warehouse data

The demo ships with realistic sample data, but it isn't locked to it. Use the
**Import Data** screen in the console, or the API:

```bash
# See the datasets and the exact columns expected
curl localhost:8000/api/v1/data/templates

# Download a ready-to-fill CSV template
curl -O localhost:8000/api/v1/data/template/inventory

# Upload it (add ?replace=true to clear the sample data first)
curl -F "file=@my_inventory.csv" localhost:8000/api/v1/data/import/inventory
```

| Dataset | Required columns | What it unlocks |
|---|---|---|
| `inventory` | `sku`, `name`, `quantity` (+ `location`, `reorder_point`) | Stock questions, reorder alerts |
| `movements` | `sku`, `movement_type`, `quantity`, `timestamp` | **Demand forecasting** — aim for 90+ days of `outbound` rows |
| `equipment` | `asset_id`, `type` (+ `model`, `zone`, `status`, `owner_user`) | Asset status, telemetry, maintenance |

Extra columns are ignored, so a full WMS export works as-is. Re-importing the
same SKU updates it rather than duplicating.

---

## Testing

```bash
source .venv/bin/activate          # the virtualenv run.sh created
pip install -r requirements.txt    # pytest is in here
pytest
```

Covers the SQLite retrieval layer (including the PostgreSQL-idiom translation
shim), the ChromaDB vector retriever, agent routing, the inventory agent
against a real database file, the demo's forecasting metrics, and that the
pick accuracy and the rate and KPI figures four unwired stubs hard-coded are
now None. The metrics endpoint (`GET /api/v1/metrics`) no longer serves a
value for any gauge that nothing sets; it used to serve a pick accuracy and
seven others (active users, safety score, compliance checks passed, failed
and pending, PPE compliance, training completion) as 0.0. The Documentation
page no longer quotes speed-up figures that nothing here measures, or the
tool and agent counts carried over from upstream.

These counts can be checked:

| Claim | Command | Reports |
|---|---|---|
| 55 tests in all | `pytest --collect-only -q` | a count per test file: 3 + 29 + 8 + 1 + 3 + 1 + 1 + 1 + 6 + 2 |
| 29 routing regression tests | `pytest --collect-only -q tests/test_intent_routing.py` | `tests/test_intent_routing.py: 29` |
| 19 MCP-style tools | `pytest tests/test_mcp_tool_count.py -s` | the 19 names, by adapter |
| A PDF with no text, or with no fields found, is flagged for review, and a PDF with no text says why | `pytest tests/test_scanned_pdf.py` | one test: the function the upload route schedules, run on a PDF with no text (the stored result, the document list and the document agent's status answer must give the reason) and on the synthetic sample invoice with its LLM call failing, with no key |
| The demo's MAPE is the Train button's hold-out MAPE | `pytest tests/test_demo_mape.py` | three tests: seeded scores match a Train run on the same rows, nothing is shown before training, the forecast repeats |
| Four unwired stubs no longer hard-code pick accuracy, pick and pack rates or KPI figures, the metrics endpoint serves no value for a gauge that nothing sets, and the MCP-style Tools page shows no status or tool count that nothing computed | `pytest tests/test_no_made_up_kpis.py` | three tests: the 20 figures those stubs hard-coded (98.5%, 99.5%, 0.98 and others) are None, and the legacy operations agent's fallback answer and model context show n/a with the reason. `GET /api/v1/metrics` serves no `warehouse_` sample. With one empty adapter registered and discovery stopped, `GET /api/v1/mcp/agents` reports an adapter for that agent only and a tool for none, and `GET /api/v1/mcp/status` reports no running service. The Documentation page quotes none of the five speed-up and latency figures it carried over from upstream, nor its old tool and agent counts, nor the old forecasting and vision-model rows, no console page calls the app production-ready, and it does not say `USE_NEMO_GUARDRAILS_SDK` enables the SDK while the SDK falls back. Headcounts in two of the stubs are still fixed. |

The tool count reads the adapter source; it does not start the app.

Most test files import the app and its dependencies, FastAPI and ChromaDB among
them, so install the full `requirements.txt` first, as above. A virtualenv with
only pytest stops at collection.

The routing tests exist because of a real bug worth knowing about: the original
classifier matched keywords as *substrings*, so `"Acme Steel Bolts"` matched
`bol` (bill of lading) and `"reorder point"` matched `po` (purchase order).
Inventory questions were being answered by the document agent. The suite pins
those exact traps.

## Project layout

```
src/api/            FastAPI app, routers, agents, services (LLM, guardrails, memory, MCP)
src/api/graphs/     LangGraph planner + intent routing rules
src/retrieval/      structured (SQLite) retrieval; the vector (ChromaDB) step is a placeholder
src/ui/web/         React + TypeScript console
data/sqlite/        schema, applied on first run
scripts/setup/      init_local_db.py and helpers
tests/              routing, retrieval and agent tests
docs/               troubleshooting, roadmap
```

## Known limitations

Stated plainly, because a demo that hides these isn't worth much:

- **Scanned/image-only PDFs won't extract.** There's no OCR in this build. The app flags the file for review, scores it 1.0 and says why: the PDF has no text layer. `data/sample/test_documents/test_invoice.pdf` is a blank one-page PDF with no text layer, which shows the no-text reason. Next to it, `SYNTHETIC_invoice_text_layer.pdf` is a made-up invoice with a text layer, written by `scripts/tools/make_synthetic_invoice.py`. With a Groq key or a local Ollama model the LLM pulls its fields; with neither, the result says the text was read but no fields were identified.
- **SQLite is single-writer.** Fine for a laptop, wrong for concurrent production load.
- **The forecast is a heuristic.** It is the average of the last 30 days that had outbound demand, times 1.2 if the latest day is in June to August or 0.8 if it is a weekend, flat across the horizon. The interval is ±1.96 standard deviations of those 30 days.
- **The MAPE shown is for the four scikit-learn models, not that forecast.** It is hold-out MAPE on the last 20% of each SKU's history, computed by the code the Train button runs. On a fresh install that history is synthetic data from a fixed random seed: seeding again on the same day gives the same numbers; another day can give different ones.
- **Guardrails are configured but lightly tested.**
- **The first chat after startup is slow** — the local embedding model loads on first use.
- **A database made by an earlier version keeps the sample's old inventory rows.** The new rows sit beside them with no stock history, so the Forecasting page lists only the old codes and a forecast for a new one finds no data. Stop the backend, delete `data/warehouse.db` (and its `-wal` and `-shm` files, if present) and start again with `./run.sh` to reseed ([Resetting](docs/TROUBLESHOOTING.md#resetting)).

## Roadmap

See [docs/ROADMAP.md](docs/ROADMAP.md) for what's being built next and why.
Issues and PRs welcome — if you run this against your own warehouse data, I'd
genuinely like to hear what broke.

⭐ **If this is useful, star the repo.** It's the clearest signal that the work
is worth continuing.

## License

Apache License 2.0 — see [LICENSE](LICENSE). This project is an adaptation of an
open-source reference architecture; attribution to the original authors is
recorded in [NOTICE](NOTICE), and third-party licenses in
[LICENSE-3rd-party.txt](LICENSE-3rd-party.txt).
