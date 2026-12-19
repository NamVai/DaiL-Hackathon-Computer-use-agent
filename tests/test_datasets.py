"""Dummy analysis datasets fixture tests (~/Documents/data)."""

import csv

from sandbox_docker import seed_fixtures


def test_seed_datasets_creates_analysis_files(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    seed_fixtures.seed()
    docs = tmp_path / "Documents" / "data"
    assert (docs / "match_results.csv").exists()
    assert (docs / "sales_2024.csv").exists()
    assert (docs / "README.txt").exists()

    with (docs / "match_results.csv").open(encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) >= 30
    assert {"date", "competition", "home_team", "away_team", "home_goals", "away_goals", "attendance"} <= set(rows[0])
    assert all(int(r["home_goals"]) >= 0 for r in rows)

    with (docs / "sales_2024.csv").open(encoding="utf-8") as fh:
        sales = list(csv.DictReader(fh))
    assert len(sales) == 36
    assert {"month", "region", "orders", "revenue_usd"} <= set(sales[0])

    first = (docs / "match_results.csv").read_text(encoding="utf-8")
    seed_fixtures.seed()
    assert (docs / "match_results.csv").read_text(encoding="utf-8") == first
