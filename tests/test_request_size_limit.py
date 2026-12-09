# SPDX-License-Identifier: Apache-2.0
"""The API refuses a request body over MAX_REQUEST_SIZE with a 413.

Both requests go to a GET-only route, so a body that passes the size check
gets a 405 and no handler runs.
"""

from fastapi.testclient import TestClient

from src.api.app import MAX_REQUEST_SIZE, app

client = TestClient(app)


def test_body_over_the_limit_is_refused_with_413():
    at_limit = client.post("/api/v1/health/simple", content=b"x" * MAX_REQUEST_SIZE)
    over_limit = client.post("/api/v1/health/simple", content=b"x" * (MAX_REQUEST_SIZE + 1))
    assert at_limit.status_code == 405
    assert over_limit.status_code == 413
