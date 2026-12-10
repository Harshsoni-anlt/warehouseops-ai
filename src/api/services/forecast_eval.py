# SPDX-License-Identifier: Apache-2.0
"""Hold-out evaluation used by the Train button and by the demo seed.

Each SKU's daily outbound demand is split by time. Every model is fitted on the
first 80% of the series against the day index and scored on the last 20%.
"""

import numpy as np

# Daily outbound demand per SKU, oldest day first. Rows are (sku, d, qty).
OUTBOUND_DAILY_SQL = (
    "SELECT sku, DATE(timestamp) AS d, SUM(quantity) AS qty "
    "FROM inventory_movements WHERE movement_type = 'outbound' "
    "GROUP BY sku, DATE(timestamp) ORDER BY sku, d"
)

MIN_POINTS = 20


def _mape(actual, pred):
    mask = actual != 0
    return float(np.mean(np.abs((actual[mask] - pred[mask]) / actual[mask])) * 100) if mask.any() else 0.0


def evaluate_models(series):
    """Score each model on the held-out tail of every series.

    ``series`` maps sku -> list of daily quantities, oldest first. Returns
    {model_name: (accuracy, mape, n_series, n_train_points)}, averaged over the
    series with at least MIN_POINTS days. A model with no such series is left
    out rather than given a score.
    """
    from sklearn.ensemble import GradientBoostingRegressor, RandomForestRegressor
    from sklearn.linear_model import LinearRegression, Ridge

    models = {
        "Linear Regression": LinearRegression(),
        "Ridge Regression": Ridge(alpha=1.0),
        "Random Forest": RandomForestRegressor(n_estimators=40, random_state=0),
        "Gradient Boosting": GradientBoostingRegressor(random_state=0),
    }
    out = {}
    for name, model in models.items():
        mapes, n_train = [], 0
        for ys in series.values():
            if len(ys) < MIN_POINTS:
                continue
            X = np.arange(len(ys)).reshape(-1, 1)
            y = np.array(ys, dtype=float)
            split = int(len(ys) * 0.8)
            model.fit(X[:split], y[:split])
            mapes.append(_mape(y[split:], model.predict(X[split:])))
            n_train += split
        if mapes:
            accs = [max(0.0, 1 - mp / 100) for mp in mapes]
            out[name] = (float(np.mean(accs)), float(np.mean(mapes)), len(mapes), n_train)
    return out
