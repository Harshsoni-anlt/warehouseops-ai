# SPDX-License-Identifier: Apache-2.0
"""A new database's sample SKU codes name the product type, not a snack brand."""

import re
import sqlite3
from pathlib import Path

SCHEMA = (Path(__file__).resolve().parents[1] / "data" / "sqlite" / "schema.sql").read_text()
NEW = {"PCH001", "PCH002", "PCH003", "PCH004", "TCH001", "TCH002", "TCH003", "TCH004",
       "CSN001", "CSN002", "CCH001", "CCH002", "MGC001", "MGC002", "PPC001", "PPC002"}


def test_a_new_database_has_only_the_new_codes(tmp_path):
    con = sqlite3.connect(tmp_path / "warehouse.db")
    con.executescript(SCHEMA)
    assert {r[0] for r in con.execute("SELECT sku FROM inventory_items")} == NEW
    assert not re.search(r"\b(LAY|DOR|CHE|TOS|FRI|RUF|SUN|POP)\d{3}\b", SCHEMA)
