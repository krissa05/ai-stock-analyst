"""The live record: what is saved, what is refused, and how it is scored."""
import json
from datetime import datetime, timezone

import pandas as pd
import pytest

from api import index
from api.quant import market
from research import live
from tests.test_api import FakeYahoo, client, fake_prices  # noqa: F401  (client is a fixture)

EVENING = datetime(2026, 12, 15, 22, 30, tzinfo=timezone.utc)  # prices in the fixture end on 15 December


def test_latest_day_is_saved_once(client):
    rows, failed = live.new_predictions(["TCS.NS", "AAPL"], set(), EVENING)
    assert not failed and [r["ticker"] for r in rows] == ["TCS.NS", "AAPL"]
    assert all(r["as_of"] == "2026-12-15" and r["low_pct"] < 0 < r["high_pct"] for r in rows)
    shown = client.get("/api/predict/TCS.NS").json()
    assert rows[0]["prob_up"] == shown["prob_up"] and rows[0]["low_pct"] == shown["range"]["low_pct"]
    assert live.new_predictions(["TCS.NS"], {("2026-12-15", "TCS.NS")}, EVENING) == ([], [])


def test_an_open_market_or_old_price_is_not_saved(client):
    midday = datetime(2026, 12, 15, 15, 0, tzinfo=timezone.utc)  # India has closed, the US has not
    rows, _ = live.new_predictions(["TCS.NS", "AAPL"], set(), midday)
    assert [r["ticker"] for r in rows] == ["TCS.NS"]
    rows, failed = live.new_predictions(["TCS.NS"], set(), datetime(2026, 12, 28, 22, 30, tzinfo=timezone.utc))
    assert not rows and len(failed) == 1


def test_scored_at_the_tenth_trading_day_and_not_before(client, monkeypatch):
    df = fake_prices(40)
    df["Close"] = 100.0
    df.iloc[-1, df.columns.get_loc("Close")] = 104.0
    monkeypatch.setattr(market, "daily", lambda t, p: df)
    day = lambda i: df.index[i].strftime("%Y-%m-%d")
    made = [dict(as_of=day(i), ticker="TCS.NS", low_pct="-3.0", high_pct=high) for i, high in ((-11, "3.9"), (-10, "5.0"))]
    rows = live.new_results(made, set(), EVENING)
    assert len(rows) == 1  # the second one has only nine days behind it
    assert rows[0] | {"scored_on": 0} == dict(as_of=day(-11), ticker="TCS.NS", scored_on=0, move_pct=4.0, up=1, inside=0)
    assert live.new_results(made, {(day(-11), "TCS.NS")}, EVENING) == []


def test_running_twice_adds_nothing(client, tmp_path, monkeypatch):
    monkeypatch.setattr(live, "TICKERS", ["TCS.NS", "AAPL"])
    monkeypatch.setattr(live, "searchable", lambda: ["TCS.NS"])

    class Now(datetime):
        @classmethod
        def now(cls, tz=None):
            return EVENING
    monkeypatch.setattr(live, "datetime", Now)
    assert live.main(tmp_path) and live.main(tmp_path)
    assert len(live.read(tmp_path / "predictions.csv")) == 2
    s = json.loads((tmp_path / "summary.json").read_text())
    assert (s["predictions"], s["scored"], s["first_day"]) == (2, 0, "2026-12-15")
    assert json.loads((tmp_path / "companies.json").read_text())["TCS.NS"]["trailingPE"] == 20


@pytest.mark.parametrize("asked, shown", [("WAAREE.NS", "WAAREEENER.NS"), ("waaree", "WAAREEENER.NS"), ("ZOMATO.NS", "ETERNAL.NS")])
def test_old_symbols_open_the_right_company_with_a_chart(client, asked, shown):
    assert client.post("/api/analyze", json={"ticker": asked}).json()["ticker"] == shown
    assert client.get(f"/api/chart/{asked}").json()["ticker"] == shown


def test_chart_follows_the_analysis_to_the_other_exchange(client):
    FakeYahoo.missing = {"ABCD.NS"}
    assert client.post("/api/analyze", json={"ticker": "ABCD.NS"}).json()["ticker"] == "ABCD.BO"
    d = client.get("/api/chart/ABCD.NS").json()
    assert d["ticker"] == "ABCD.BO" and len(d["dates"]) == 252


def test_indian_symbol_never_opens_a_us_company(client):
    FakeYahoo.missing = {"ABCD.NS", "ABCD.BO"}
    assert client.post("/api/analyze", json={"ticker": "ABCD.NS"}).status_code == 400


def test_weekly_copy_is_used_when_yahoo_sends_no_company_data(client, monkeypatch):
    class NoCompany(FakeYahoo):
        def __init__(self, ticker):
            super().__init__(ticker)
            self.info = {}
    monkeypatch.setattr(market.yf, "Ticker", NoCompany)
    copy = {"TCS.NS": {"longName": "Tata Consultancy", "trailingPE": 20, "priceToBook": 2, "returnOnEquity": .3, "debtToEquity": 44,
                       "profitMargins": .2, "as_of": "2026-12-14"}}
    monkeypatch.setattr(market, "live_data", lambda name: copy)
    d = client.post("/api/analyze", json={"ticker": "TCS.NS"}).json()
    assert (d["name"], d["fund_score"], d["fund_date"]) == ("Tata Consultancy", 5, "2026-12-14")  # 44% debt counts as low


def test_live_record_route(client, monkeypatch):
    monkeypatch.setattr(market, "live_data", lambda name: {"predictions": 70})
    assert client.get("/api/live-record").json() == {"predictions": 70}
