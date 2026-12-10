# Scripts

What is in `scripts/` and what each file does.

| File | What it does |
|---|---|
| `setup/init_local_db.py` | Creates the SQLite database (`data/warehouse.db`, or the path in `WAREHOUSE_DB_PATH`), applies `data/sqlite/schema.sql`, creates the `admin` and `operator` users, then runs the demo seed. `run.sh` calls it on the first run. |
| `setup/seed_demo_data.py` | Clears and refills the demo tables: 180 days of stock movements, tasks, safety incidents, equipment telemetry, assignments and maintenance, and one training run of the forecasting models (see below). Running it again deletes every row in those tables, including imported data, and reseeds. |
| `setup/check_node_version.sh` | Checks that Node.js and npm meet the frontend's minimum versions. |
| `setup/cleanup_for_testing.sh` | Stops the frontend and backend. Deletes `env/` (not the `.venv` that run.sh creates) and Python caches; its closing hint names a notebook that is not in the repo. It asks before it starts. |
| `start_server.sh` | Starts the FastAPI server from the project's `.venv` on port 8001 (or `PORT`), killing any process already on that port. |
| `view_logs.sh` | Follows `/tmp/backend.log`, optionally filtered to `llm`, `error` or `chat` lines. Nothing in the repo writes that file; redirect the server's output there first. |
| `tools/audit_requirements.py` | Checks that every package in `requirements.txt` is imported, and that every import is listed. Needs `pip install stdlib-list` on Python 3.10+. |
| `tools/make_synthetic_invoice.py` | Writes `data/sample/test_documents/SYNTHETIC_invoice_text_layer.pdf`, a made-up one-page invoice with a text layer. Standard library only; the same bytes on every run. |
| `tools/build-and-tag.sh` | Builds the Docker image and tags it with the version, `latest` and the git SHA. |

User passwords come from `DEFAULT_ADMIN_PASSWORD` and `DEFAULT_USER_PASSWORD`. Both default to `changeme`, which is for local use only.

## 🤖 Forecasting

There are no separate forecasting scripts. Training runs inside the API: Start Training on the
Forecasting page, or `POST /api/v1/training/start`. It fits four scikit-learn models (Linear
Regression, Ridge Regression, Random Forest, Gradient Boosting) to each SKU's daily outbound
demand against the day index, and scores them on the last 20% of that history. The code is
`src/api/services/forecast_eval.py`. `scripts/setup/seed_demo_data.py` runs the same evaluation
once on the demo data.
