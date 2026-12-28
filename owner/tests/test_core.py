"""Testy podstawowe: python -m pytest tests  (lub python tests/test_core.py)"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import numpy as np, pandas as pd
import scan
from app.analysis import indicators, sentiment, signal


def mk(seed=1, drift=40, n=300):
    np.random.seed(seed); c = 100 + np.cumsum(np.random.randn(n) * 1.2) + np.linspace(0, drift, n)
    return pd.DataFrame({"Open": c, "High": c + 1, "Low": c - 1, "Close": c, "Volume": np.random.randint(1e6, 3e6, n)}, index=pd.date_range("2025-06-01", periods=n))


def test_indicators_bounds():
    d = indicators(mk())
    assert d.RSI.dropna().between(0, 100).all() and d.SMA200.notna().iloc[-1]


def test_missing_data_not_zero():
    r = scan.row("X", mk(), {"index": "ETF", "etf": True}, 0.0)
    assert r["etf"] and r["extra"] is False and scan.n(float("nan")) is None and scan.pct(None) is None


def test_verdict_conflict_and_completeness():
    r = scan.row("X", mk(2, 40), {"index": "S&P 500"}, 0.05)
    r.update(news_n=4, news_sent=3.0, st={"bull": 18, "bear": 4, "pct": 82}, fund={"rec": "buy", "target": r["price"] * 1.2}, reddit=None, earnings_days=None, score=-3)
    scan.verdict(r, ("Byczy", 0.5))
    assert r["conf"] == "sprzeczne" and r["lv"] <= 2 and r["compl"] == 87
    r2 = scan.row("Y", mk(2, 40), {"index": "S&P 500"}, 0.05); r2.update(reddit=None, earnings_days=None); scan.verdict(r2, ("Mieszany", 0.0))
    assert r2["compl"] == 48  # tylko technika + rynek (55 z 115 punktów wag)


def test_signal_eval_conservative():
    idx = pd.date_range("2026-01-05", periods=3)
    after = pd.DataFrame({"Open": [100, 101, 102], "High": [103, 104, 104], "Low": [99, 98, 101], "Close": [101, 102, 103]}, index=idx)
    s = {"s": 95.0, "t1": 110.0}
    scan.eval_one(s, after, None)
    assert s["ex"] is None
    after2 = after.copy(); after2.loc[idx[1], ["High", "Low"]] = [112, 94]
    s3 = {"s": 95.0, "t1": 110.0}; a3 = after.copy(); a3.loc[idx[2], "High"] = 111; scan.eval_one(s3, a3, None); assert s3["ex"] == "t1"
    s2 = {"s": 95.0, "t1": 110.0}; scan.eval_one(s2, after2, None)
    assert s2["ex"] == "amb"  # stop i cel w jednej świecy – nie zakładamy kolejności


def test_sentiment():
    assert sentiment("X beats estimates, raises guidance") > 0 > sentiment("X misses estimates amid class action")


def test_momentum_sector_and_risk_flags():
    base = {"score": 3, "above200": True, "cf": [6, 6, []], "price": 100, "rsi": 50, "change_pct": 1, "atr_pct": 7.0, "sector": "IT"}
    a = dict(base, mom_pct=90, mom=40.0, sec_rs=5.0, fund={"short": 20.0, "beta": 2.1, "rec": None})
    scan.VIX[0] = 30.0
    scan.verdict(a, ("Byczy", 0.5)); scan.VIX[0] = None
    assert "momentum" in a["comps"] and "sector" in a["comps"] and a["conf"] == "niska"   # nie zawyżają „zgodności źródeł”
    fl = " ".join(a["flags"]); assert "krótkiej sprzedaży" in fl and "Beta 2.1" in fl and "ATR" in fl and "VIX 30" in fl
    lo = dict(base, mom_pct=5, mom=-30.0); scan.verdict(lo, ("Byczy", 0.5))
    hi = dict(base, mom_pct=95, mom=60.0); scan.verdict(hi, ("Byczy", 0.5))
    assert hi["vscore"] > lo["vscore"]


def test_nan_never_blocks_publication():
    import json, os, tempfile
    import numpy as np, pandas as pd
    from app.analysis import mc_long
    bad = []
    o = scan.clean({"a": float("nan"), "b": [1.0, float("inf"), {"c": np.float64("nan")}], "d": np.int64(3), "e": "x", "f": None, "g": True}, "", bad)
    assert o == {"a": None, "b": [1.0, None, {"c": None}], "d": 3, "e": "x", "f": None, "g": True} and len(bad) == 3
    cwd = os.getcwd()
    with tempfile.TemporaryDirectory() as td:
        os.chdir(td)
        try:
            assert scan.save("x.json", {"v": float("nan")}) == 1 and json.load(open("docs/x.json")) == {"v": None}
        finally:
            os.chdir(cwd)
    i = pd.bdate_range("2026-01-01", periods=100)
    c = np.linspace(10, 12, 100); c[50] = 0
    d = pd.DataFrame({"Open": c, "High": c * 1.01, "Low": c * .99, "Close": c, "Volume": 1000.0}, index=i)
    assert mc_long(d) is None                                   # zero w cenie: brak symulacji zamiast NaN
    d.iloc[-1, d.columns.get_loc("High")] = np.nan
    f = scan.ohlc(d); assert len(f) == 99 and f.isna().sum().sum() == 0 and np.isfinite(mc_long(f)["q"]).all()
    d.iloc[-1, d.columns.get_loc("Close")] = np.nan
    assert np.isfinite(scan.ret_n(d)) and scan.ret_n(d.head(10)) is None


def test_fx_falls_back_to_nbp():
    import pandas as pd
    i = pd.bdate_range("2026-12-21", periods=3)
    d = pd.concat({"EURPLN=X": pd.DataFrame({"Close": [4.2, 4.21, 4.22]}, index=i), "USDPLN=X": pd.DataFrame({"Close": [float("nan")] * 3}, index=i)}, axis=1)
    a, b = scan.dl, scan.nbp_rates
    scan.dl, scan.nbp_rates = (lambda *x: d), (lambda: {"USD": (3.6123, "2026-12-24")})
    try:
        f = scan.fx_rates()
    finally:
        scan.dl, scan.nbp_rates = a, b
    assert f["EUR"]["r"] == 4.22 and f["USD"] == {"r": 3.6123, "d": "2026-12-24", "src": "NBP (kurs średni, tabela A)"} and "GBP" not in f


if __name__ == "__main__":
    for k, v in list(globals().items()):
        if k.startswith("test_"):
            v(); print("ok", k)


def test_notify_rules():
    rules = scan.parse_rules("AAPL >= 200  # cena\nNVDA <= 100\nsignal NVDA TSLA\nearnings MSFT\nzły wiersz\nX >= abc")
    assert len(rules) == 5
    rows = {"AAPL": {"price": 205, "lv": 2, "earnings_days": None}, "NVDA": {"price": 120, "lv": 2, "earnings_days": None}, "TSLA": {"price": 1, "lv": 3, "earnings_days": None}, "MSFT": {"price": 1, "lv": 2, "earnings_days": 2}}
    m1, s1 = scan.eval_rules(rules, rows, {}, now=1e9)
    assert any("AAPL" in m for m in m1) and any("MSFT" in m for m in m1) and not any("nowy sygnał" in m for m in m1)  # pierwszy odczyt sygnału: tylko zapamiętaj
    m2, s2 = scan.eval_rules(rules, rows, s1, now=1e9 + 60)
    assert m2 == []  # brak duplikatów
    rows["AAPL"]["price"] = 190; _, s3 = scan.eval_rules(rules, rows, s2, now=1e9 + 120)   # warunek ustąpił -> reguła uzbrojona
    rows["AAPL"]["price"] = 210; rows["NVDA"]["lv"] = 3
    m4, _ = scan.eval_rules(rules, rows, s3, now=1e9 + 180)
    assert any("AAPL" in m for m in m4) and any("NVDA: nowy sygnał" in m for m in m4)
    assert "AAPL" not in str(s1)  # stan nie ujawnia symboli


def test_forward_bars_and_summary():
    idx = pd.date_range("2026-01-05", periods=25)
    after = pd.DataFrame({"Open": 100.0, "High": 101.0, "Low": 99.0, "Close": [100 + i * .2 for i in range(25)], "Volume": 1000}, index=idx).head(20)
    s = {"s": 90.0, "t1": 130.0, "ts": 1}; scan.eval_one(s, after, after)
    assert len(s["fb"]) == 20 and "r20" in s and "b20" in s
    o = scan.summarize([s]); assert o["n20"] == 1 and o["ev"] == 1


if __name__ == "__main__":
    test_notify_rules(); test_forward_bars_and_summary(); print("ok extra")


def test_eu_universe_and_rows():
    import io
    from app.universe import parse_eu_html
    dax = "<table><tr><th>Company</th><th>Ticker</th><th>Sector</th></tr>" + "".join(f"<tr><td>Firma {i}</td><td>AB{i}</td><td>Industrials</td></tr>" for i in range(20)) + "</table>"
    assert parse_eu_html(dax, ".DE")[0][0] == "AB0.DE" and len(parse_eu_html(dax, ".DE")) == 20
    ftse = "<table><tr><th>Company</th><th>EPIC</th></tr><tr><td>BT</td><td>BT.A</td></tr><tr><td>Rolls</td><td>RR.</td></tr>" + "".join(f"<tr><td>X{i}</td><td>X{i}</td></tr>" for i in range(18)) + "</table>"
    syms = [x[0] for x in parse_eu_html(ftse, ".L")]
    assert "BT-A.L" in syms and "RR.L" in syms
    assert parse_eu_html("<table><tr><th>Ticker</th></tr><tr><td>A</td></tr></table>", ".DE") == []   # za krótka tabela = odrzucona (użyj zapasowej listy)
    r = scan.row("SAP.DE", mk(), {"index": "DAX", "mkt": "DE", "cur": "EUR", "exch": "XETRA"}, None, uf=1.08)
    assert r["mkt"] == "DE" and r["cur"] == "EUR" and r["rs"] is None   # brak benchmarku => brak siły względnej, nie podstawiamy S&P
    r2 = scan.row("X", mk(), {"index": "S&P 500"}, 0.05); assert r2["cur"] == "USD" and r2["mkt"] == "US" and r2["rs"] is not None
    assert abs(scan.row("X", mk(), {"index": "S&P 500"}, 0.05, uf=1.0)["dvol"] * 2 - scan.row("X", mk(), {"index": "S&P 500"}, 0.05, uf=2.0)["dvol"]) < 0.2


if __name__ == "__main__":
    test_eu_universe_and_rows(); print("ok eu")


def test_long_term():
    e = {"m": {"roe": 28, "om": 30, "pm": 24, "fcf": 120, "rev": 800, "revg": 15, "pe": 18, "fpe": 16, "evebitda": 11, "de": 40, "cr": 2.1, "dr": 2.0, "payout": 40, "target": 130, "eps": 5},
         "y": {"rev": [["2022", 500], ["2023", 600], ["2024", 720], ["2025", 800]]}}
    r = {"price": 100, "above200": True, "hi52_pct": -4}
    lt = scan.long_term(r, e)
    assert lt["s"] >= 75 and lt["l"] == "Silne" and lt["a"] == "Gromadź" and lt["cov"] == 100 and not lt["fl"]
    bad = scan.long_term({"price": 10, "above200": False, "hi52_pct": -45}, {"m": {"roe": -5, "om": -3, "pm": -8, "fcf": -20, "rev": 100, "revg": -10, "pe": None, "de": 300, "cr": 0.7, "eps": -1}})
    assert bad["s"] < 40 and bad["a"] == "Unikaj" and "ujemny free cash flow" in bad["fl"]
    assert scan.long_term(r, {"m": {"pe": 20}}) is None and scan.long_term(r, None) is None   # za mało danych = brak oceny, nie zero


if __name__ == "__main__":
    test_long_term(); print("ok lt")


def test_plan_percentages_and_state():
    from app.analysis import extra, plan
    d = extra(indicators(mk(2, 40)))
    d.iloc[-1, d.columns.get_loc("ADX")] = 30; d.iloc[-1, d.columns.get_loc("VOL_RATIO")] = 2.0
    atr = float(d.ATR.iloc[-1]); px = float(d.Close.iloc[-1])
    d.iloc[-1, d.columns.get_loc("HH20")] = px - 2.0 * atr          # cena 2 ATR nad poziomem wybicia -> za późno na wejście teraz
    p = plan(d, {"score": 2}, 0.0)
    assert p["setup"] == "Wybicie" and p["state"] == "czekaj" and p["pull"] and p["alt"]["entry"] == p["pull"] and p["alt"]["stop"] < p["pull"]
    assert abs(p["up1"] - 2.25 * p["atr_pct"]) < 0.15 and abs(p["up2"] - 4.5 * p["atr_pct"]) < 0.3 and p["dn"] < 0 and p["rng10"] > p["atr_pct"]
    d.iloc[-1, d.columns.get_loc("HH20")] = px - 0.3 * atr
    p2 = plan(d, {"score": 2}, 0.0)
    assert p2["state"] == "teraz" and p2["zlo"] <= p2["zhi"] and "alt" not in p2


if __name__ == "__main__":
    test_plan_percentages_and_state(); print("ok plan%")


def test_confirmations_and_mc():
    import numpy as np
    from app.analysis import confirmations, extra, mc_long, mc_paths, mc_scenarios, mc_trade, plan
    d = extra(indicators(mk(2, 40)))
    ok, av, items = confirmations(d, 0.05)
    assert 0 <= ok <= av == len(items) >= 5
    p = {"entry": float(d.Close.iloc[-1]), "stop": float(d.Close.iloc[-1]) * 0.96, "t1": float(d.Close.iloc[-1]) * 1.06, "t2": float(d.Close.iloc[-1]) * 1.12}
    m = mc_trade(d, p, 10, 3000, 0.0, 1, fan=True)
    assert abs(m["pt"] + m["ps"] + m["pa"] + m["pn"] - 100) <= 2                      # rozłączne wyniki sumują się do 100%
    assert m["q"] == sorted(m["q"]) and all(m["fan"][i][-1] <= m["fan"][i + 1][-1] for i in range(4))
    assert m == mc_trade(d, p, 10, 3000, 0.0, 1, fan=True)                           # powtarzalność (ziarno)
    up = mc_trade(d, p, 10, 3000, 0.004, 1); dn = mc_trade(d, p, 10, 3000, -0.004, 1)
    assert up["pt"] > m["pt"] > dn["pt"] and up["er"] > dn["er"]                      # dryf zmienia wynik w oczekiwanym kierunku
    wide = dict(p, stop=p["entry"] * 0.9, t1=p["entry"] * 1.1)
    assert mc_trade(d, wide, 10, 2000, 0.0, 1)["pn"] > m["pn"]                       # szersze poziomy => częściej "żadne"
    sc = mc_scenarios(d, p, 3)
    assert set(sc["sc"]) == {"neutral", "trend", "reversal"} and len(sc["fan"]) == 5 and sc["sc"]["trend"]["mu"] > 0 > sc["sc"]["reversal"]["mu"]
    l = mc_long(d, seed=1); assert l["q"] == sorted(l["q"]) and 0 <= l["pu"] <= 100
    assert mc_paths(d.head(30), 10, 100) is None and mc_scenarios(d, None) is None   # brak danych/planu = brak symulacji
    flat = d.copy(); flat.iloc[-1, flat.columns.get_loc("Close")] = flat.Close.iloc[-1]
    # bramka niepewnych sygnałów: dobre newsy/analitycy nie przebiją braku potwierdzeń technicznych
    r = scan.row("X", mk(2, 40), {"index": "S&P 500"}, 0.05); r.update(cf=[1, 6, []], score=3, news_n=3, news_sent=4.0, st=None, fund=None, reddit=None, earnings_days=None, above200=True)
    scan.verdict(r, ("Byczy", 0.5)); assert r["lv"] <= 2 and any("potwierdzeń" in f for f in r["flags"])


def test_data_quality_gate_and_cache_fallback():
    import pandas as pd
    d = pd.DataFrame({"Close": [100.0] * 8 + [160.0], "Volume": [1000] * 9})
    assert any(sev for _, sev in scan.qual(d))                       # skok >35% = możliwy split/błąd danych
    z = pd.DataFrame({"Close": [100.0] * 9, "Volume": [0] * 9})
    assert any("obrotu" in m for m, _ in scan.qual(z))
    ok = pd.DataFrame({"Close": [100.0, 101, 102, 101, 103, 104], "Volume": [10] * 6})
    assert scan.qual(ok) == []
    base = {"score": 3, "above200": True, "cf": [6, 6, []], "price": 100, "rsi": 50, "change_pct": 1}
    a = dict(base); scan.verdict(a, ("Byczy", 0.5)); assert a["lv"] == 3
    b = dict(base, dq=["Notowania nieaktualne"], dqs=True); scan.verdict(b, ("Byczy", 0.5))
    assert b["lv"] == 2 and "Notowania nieaktualne" in b["flags"]    # poważna uwaga jakości blokuje kupno
    now = 1000000.0
    assert scan.news_stats([{"sent": 1, "ts": now - 3600}, {"sent": 2, "ts": now - 100 * 3600}], now) == (2, 2.0)


if __name__ == "__main__":
    test_confirmations_and_mc(); print("ok mc")
    test_data_quality_gate_and_cache_fallback(); print("ok dq")
    test_momentum_sector_and_risk_flags(); print("ok mom")
    test_nan_never_blocks_publication(); print("ok nan")
    test_fx_falls_back_to_nbp(); print("ok fx")


def test_conviction_needs_independent_sources():
    import time
    good = {"symbol": "X", "etf": False, "lv": 3, "plan": {"state": "teraz"}, "above50": True, "above200": True, "news_n": 4, "news_sent": 2.0, "earnings_days": None, "capu": 5e9, "lt": {"s": 72, "up": 18.0, "an": 12}}
    e = {"x": {"r90": 3.0, "gu": 4, "gd": 1, "ed": time.strftime("%Y-%m-%d", time.gmtime(time.time() + 40 * 86400))}}
    ok = ("Byczy", 0.5)
    c = scan.conviction(good, e, ok); assert c["ok"] and c["p"] == c["n"] == 10
    bad = lambda **k: scan.conviction({**good, **k}, e, ok)["ok"]
    assert not bad(above200=False) and not bad(news_sent=-1.0) and not bad(earnings_days=3) and not bad(plan=None) and not bad(dqs=True)
    assert not bad(capu=2.8e8) and not bad(capu=None)                                  # mała spółka albo nieznana wielkość
    assert scan.conviction({**good, "capu": None}, e, ok)["miss"] == ["dane o wielkości spółki"]
    assert scan.cap_usd({"mcap": 2e9, "cur": "GBp"}, {"GBP": 1.3}) == 2.6e9 and scan.cap_usd({"mcap": 5e9}, {}) == 5e9 and scan.cap_usd({"mcap": 5e9, "cur": "XYZ"}, {}) is None
    assert not scan.conviction(good, e, ("Niedźwiedzi", -0.5))["ok"]
    assert not scan.conviction(good, {}, ok)["ok"]                                   # brak danych nie jest zgodą
    assert not scan.conviction(good, {"x": {**e["x"], "r90": -4.0}}, ok)["ok"]        # cięte prognozy blokują kupno
    assert scan.conviction({**good, "news_n": 0, "news_sent": None}, e, ok)["ok"]      # 3 z 4 źródeł zewnętrznych wystarczą
    assert scan.conviction({**good, "etf": True}, e, ok) is None and scan.conviction({**good, "lt": None}, e, ok) is None


def test_candidates_and_partial_data_merge():
    F = {"A": {"lts": 80}, "B": {"lts": 70}, "C": {"lts": 40}, "D": {"lts": 90}}
    P = [{"symbol": s, "lv": lv, "above50": True, "above200": a, "plan": pl, "vscore": v} for s, lv, a, pl, v in (("A", 2, True, None, .5), ("B", 3, True, {"q": 1}, .7), ("C", 4, True, {"q": 1}, 2), ("D", 3, False, {"q": 1}, 1))]
    assert scan.candidates(P, F) == ["B", "A"] and scan.candidates([], F) == []
    e = {"x": {"ts": 1.0, "ed": "2027-02-01", "r90": 3.0}}
    scan.merge_x(e, {"ts": 9.0, "sur": []}); assert e["x"]["ed"] == "2027-02-01" and e["x"]["ts"] == 1.0   # niepełna odpowiedź nie kasuje danych
    scan.merge_x(e, {"ts": 9.0, "ed": "2027-05-01"}); assert e["x"]["ed"] == "2027-05-01" and e["x"]["r90"] == 3.0 and e["x"]["ts"] == 9.0
    assert scan.days_to(None) is None and scan.days_to("x") is None


if __name__ == "__main__":
    test_candidates_and_partial_data_merge(); print("ok candidates")
    test_conviction_needs_independent_sources(); print("ok conviction")
