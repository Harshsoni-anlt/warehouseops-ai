# SPDX-License-Identifier: Apache-2.0
"""The forecasting metrics a fresh install shows must be computed, not made up.

The demo seed used to write random MAPE and accuracy for six models, two of
which nothing trains, and the metrics endpoint filled any gap with fixed
numbers. These tests seed a temporary database the way a fresh install does and
compare what it stored with what the Train button computes from the same rows.
"""

import asyncio
import importlib.util
import sqlite3
from collections import defaultdict
from pathlib import Path

import numpy as np
import pytest

REPO = Path(__file__).resolve().parents[1]
TRAINED = {"Linear Regression", "Ridge Regression", "Random Forest", "Gradient Boosting"}


_LOOP = asyncio.new_event_loop()  # own loop, so the result does not depend on test order


def run(coro):
    return _LOOP.run_until_complete(coro)


@pytest.fixture()
def db(tmp_path, monkeypatch):
    path = tmp_path / "wh.db"
    monkeypatch.setenv("WAREHOUSE_DB_PATH", str(path))

    import src.retrieval.structured.sql_retriever as sr

    sr._sql_retriever = None
    sr.SQLRetriever._instance = None
    sr.SQLRetriever._initialized = False
    run(sr.get_sql_retriever())  # bootstraps the schema
    run(sr.close_sql_retriever())

    spec = importlib.util.spec_from_file_location(
        "seed_demo_data", REPO / "scripts" / "setup" / "seed_demo_data.py")
    seed = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(seed)  # reads WAREHOUSE_DB_PATH at import
    seed.main()

    sr._sql_retriever = None
    sr.SQLRetriever._instance = None
    sr.SQLRetriever._initialized = False
    yield path
    run(sr.close_sql_retriever())


def _history(path, after_id=0):
    con = sqlite3.connect(path)
    rows = con.execute(
        "SELECT id, model_name, accuracy_score, mape_score, rmse_score "
        "FROM model_training_history WHERE id > ?", (after_id,)).fetchall()
    con.close()
    return rows


def _service():
    from src.api.routers.advanced_forecasting import AdvancedForecastingService
    from src.api.services.database import get_database_connection

    svc = AdvancedForecastingService()
    svc.pg_conn = svc.db_pool = run(get_database_connection())
    svc.redis_client = None
    return svc


def test_seeded_mape_is_what_the_train_button_computes(db):
    seeded = _history(db)
    assert {r[1] for r in seeded} == TRAINED  # no XGBoost or Prophet rows
    assert all(r[4] is None for r in seeded)  # no RMSE was computed, so none is stored

    con = sqlite3.connect(db)
    assert con.execute("SELECT COUNT(*) FROM model_predictions").fetchone()[0] == 0

    # Recompute Linear Regression's hold-out MAPE without the repo's code: a
    # straight line through the first 80% of each SKU's days, scored on the rest.
    series = defaultdict(list)
    for sku, qty in con.execute(
            "SELECT sku, SUM(quantity) FROM inventory_movements WHERE movement_type = 'outbound' "
            "GROUP BY sku, DATE(timestamp) ORDER BY sku, DATE(timestamp)"):
        series[sku].append(float(qty))
    con.close()
    mapes = []
    for ys in series.values():
        y = np.array(ys)
        x = np.arange(len(y))
        split = int(len(y) * 0.8)
        pred = np.polyval(np.polyfit(x[:split], y[:split], 1), x[split:])
        mapes.append(np.mean(np.abs((y[split:] - pred) / y[split:])) * 100)
    seeded_lr_mape = next(r[3] for r in seeded if r[1] == "Linear Regression")
    assert seeded_lr_mape == pytest.approx(np.mean(mapes), abs=0.01)

    from src.api.routers.training import run_training_script

    assert run(run_training_script())["success"]
    trained = {r[1]: r[2:4] for r in _history(db, after_id=max(r[0] for r in seeded))}
    assert {r[1]: r[2:4] for r in seeded} == trained


def test_no_metrics_when_nothing_is_trained(db):
    con = sqlite3.connect(db)
    con.execute("DELETE FROM model_training_history")
    con.commit()
    con.close()

    svc = _service()
    assert run(svc.get_model_performance_metrics()) == []
    assert run(svc.get_business_intelligence_summary()).forecast_accuracy is None


def test_real_time_forecast_is_repeatable(db):
    svc = _service()
    first = run(svc.get_real_time_forecast("FRI001", 7))
    again = run(svc.get_real_time_forecast("FRI001", 7))
    assert first["predictions"] == again["predictions"]
