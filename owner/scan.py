"""Skan całego rynku akcji USA -> docs/results.json + docs/h/*.json (historia do wykresów).
Źródła: Yahoo Finance (ceny, newsy, konsensus analityków), Google News RSS, ApeWisdom (Reddit),
StockTwits, CNN Fear & Greed. Tylko informacyjnie – to nie jest porada inwestycyjna."""
import hashlib, json, math, os, re, time, zlib
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path

import requests
import yfinance as yf

import alerty
import paper

from app.analysis import confirmations, extra, indicators, mc_long, mc_scenarios, plan, sentiment, signal
from app.universe import UA, get_universe

T0 = time.time()
NAME = {}
FUND_N, NEWS_N = 120, 150  # ile symboli odświeżamy na skan (rotacyjnie, z archiwum poprzednich skanów)
CORE = ("S&P 500", "NASDAQ-100", "DAX", "FTSE 100", "WIG20")  # w pierwszej kolejności: dane finansowe i historia 5-letnia
CHUNK = 100
ST_FAIL = [0]
PL_BENCH = ("WIG20.WA", "ETFBW20TR.WA")   # indeks, a gdy Yahoo go nie podaje – ETF Beta na WIG20TR
VIX = [None]   # ostatni odczyt VIX (ustawiany w main) – ostrzeżenie o zmienności rynku
elapsed = lambda: (time.time() - T0) / 60


def n(x, d=2):
    try:
        x = float(x)
        return round(x, d) if math.isfinite(x) else None
    except Exception:
        return None


def clean(o, path="", bad=None):
    """Zamienia NaN/inf na null (strona wymaga poprawnego JSON) i zbiera ścieżki błędnych pól do logu."""
    if isinstance(o, dict):
        return {k: clean(v, f"{path}.{k}", bad) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [clean(v, f"{path}[{i}]" if i < 6 else f"{path}[…]", bad) for i, v in enumerate(o)]
    if hasattr(o, "item") and not isinstance(o, (str, bytes)):
        o = o.item()
    if isinstance(o, float) and not math.isfinite(o):
        if bad is not None:
            bad.append(path)
        return None
    return o


def save(name, obj):
    """Jedyna droga zapisu plików strony: jedna błędna liczba nie może zatrzymać całego skanu (awaria 8–24.12.2026)."""
    bad = []
    txt = json.dumps(clean(obj, "", bad), separators=(",", ":"), allow_nan=False)
    Path("docs").mkdir(exist_ok=True)
    tmp = Path(f"docs/{name}.tmp")
    tmp.write_text(txt)
    tmp.replace(f"docs/{name}")
    if bad:
        print(f"[jakość] {name}: {len(bad)} wartości NaN/inf zamieniono na null, np. {bad[:5]}")
    return len(bad)


def ohlc(df):
    """Tylko pełne świece z dodatnimi cenami: brak O/H/L uzupełniany ceną zamknięcia, zera i ujemne ceny odrzucane."""
    df = df.dropna(subset=["Close"])
    df = df[df.Close > 0].copy()
    for k in ("Open", "High", "Low"):
        df[k] = df[k].where(df[k] > 0).fillna(df.Close)
    df["Volume"] = df["Volume"].fillna(0)
    return df


def ret_n(df, k=64):
    """Zwrot z ostatnich k-1 sesji albo None (nigdy NaN)."""
    c = df.Close.dropna()
    return float(c.iloc[-1] / c.iloc[-k] - 1) if len(c) >= k and c.iloc[-k] > 0 else None


def dl(chunk, period):
    for _ in range(2):
        try:
            d = yf.download(chunk, period=period, interval="1d", group_by="ticker", auto_adjust=True, threads=True, progress=False)
            if len(d):
                return d
        except Exception as e:
            print("download:", e)
        time.sleep(5)


def qual(df):
    """Kontrola jakości notowań: lista (uwaga, czy poważna). Poważne uwagi blokują rekomendację kupna."""
    out = []
    try:
        ch = df.Close.pct_change().tail(5).abs()
        if len(ch) and float(ch.max()) > 0.35:
            out.append(("Skok ceny >35% w jednej sesji – możliwy split lub błąd danych, zweryfikuj w XTB", True))
        if float(df.Volume.tail(5).sum()) == 0:
            out.append(("Brak obrotu w ostatnich 5 sesjach – instrument nieaktywny lub wstrzymany", True))
    except Exception:
        pass
    return out


def news_stats(ns, now=None):
    now = now or time.time()
    return len(ns), round(sum(a["sent"] * (1 if now - a["ts"] < 72 * 3600 else .5) for a in ns), 1)


def write_hist(sym, df):
    fn = re.sub(r"[^A-Za-z0-9-]", "", sym)
    Path("docs/h").mkdir(parents=True, exist_ok=True)
    vol = [int(v / 1000) if math.isfinite(v) else 0 for v in df.Volume]
    Path(f"docs/h/{fn}.json").write_text(json.dumps(
        {"t": [int(x.timestamp() // 86400) for x in df.index], "c": [n(x) for x in df.Close], "v": vol, "o": [n(x) for x in df.Open], "h": [n(x) for x in df.High], "l": [n(x) for x in df.Low]}, separators=(",", ":")))


def row(sym, df, meta, spy3m, uf=1.0):
    df = extra(indicators(df))
    r, p = df.iloc[-1], df.iloc[-2]
    k = min(63, len(df) - 1)
    ret3m = float(r.Close / df.Close.iloc[-1 - k] - 1)
    sig = signal(df)
    rel = None if spy3m is None else ret3m - spy3m  # benchmark regionalny (USA: SPY, DE: DAX, UK: FTSE 100, PL: WIG20)
    cu = meta.get("cur") or "USD"
    pl = plan(df, sig, rel or 0.0)
    ok, av, items = confirmations(df, rel)
    seed = zlib.crc32(sym.encode()) & 0xFFFFFFFF
    return {"mkt": meta.get("mkt", "US"), "cur": cu, "symbol": sym, "name": meta.get("name", ""), "index": meta["index"], "n100": meta.get("n100", False), "etf": meta.get("etf", False), "extra": meta.get("extra", False), "exch": meta.get("exch", ""),
            "sector": meta.get("sector", ""), "price": n(r.Close), "change_pct": n((r.Close / p.Close - 1) * 100),
            "week_pct": n((r.Close / df.Close.iloc[-6] - 1) * 100), "month_pct": n((r.Close / df.Close.iloc[-22] - 1) * 100),
            "rsi": n(r.RSI, 1), "adx": n(r.ADX, 1), "vol_ratio": n(r.VOL_RATIO), "avg_vol": int(df.Volume.tail(20).mean()),
            "dvol": n((df.Close * df.Volume).tail(20).mean() / 1e6 * uf, 1), "atr_pct": n(r.ATR / r.Close * 100),
            "rs": n(rel * 100, 1) if rel is not None else None, "hi52_pct": n((r.Close / df.High.tail(252).max() - 1) * 100, 1),
            "above50": bool(r.Close > r.SMA50), "above200": bool(r.Close > r.SMA200) if r.SMA200 == r.SMA200 else None,
            "mom": n((df.Close.iloc[-22] / df.Close.iloc[0] - 1) * 100, 1) if len(df) >= 200 else None, "sma20": n(r.SMA20), "sma50": n(r.SMA50), "sma200": n(r.SMA200), "bar": [df.index[-1].strftime("%Y-%m-%d"), n(r.Open), n(r.High), n(r.Low), n(r.Close), int(r.Volume)], **sig, "plan": pl, "cf": [ok, av, [[a_, b_] for a_, b_ in items]], "mc": mc_scenarios(df, pl, seed), "mcl": mc_long(df, seed=seed) if len(df) >= 200 else None}


# ---------- źródła informacji ----------
def gnews(q, k=6, loc=("en-US", "US", "US:en")):
    out = []
    try:
        x = requests.get("https://news.google.com/rss/search", params={"q": q, "hl": loc[0], "gl": loc[1], "ceid": loc[2]}, headers=UA, timeout=15).text
        for it in ET.fromstring(x).iter("item"):
            title, src = it.findtext("title", ""), it.findtext("source", "")
            if src and title.endswith(" - " + src):
                title = title[:-len(src) - 3]
            out.append({"title": title, "url": it.findtext("link", ""), "src": src or "Google News",
                        "ts": int(parsedate_to_datetime(it.findtext("pubDate")).timestamp()), "sent": sentiment(title)})
            if len(out) >= k:
                break
    except Exception:
        pass
    return out


def ynews(sym, k=6):
    out = []
    try:
        for it in (yf.Ticker(sym).news or [])[:k]:
            c = it.get("content", it)
            t = c.get("title", "")
            ts = int(datetime.fromisoformat(c["pubDate"].replace("Z", "+00:00")).timestamp()) if c.get("pubDate") else 0
            out.append({"title": t, "url": (c.get("canonicalUrl") or {}).get("url") or c.get("link", ""),
                        "src": "Yahoo · " + ((c.get("provider") or {}).get("displayName") or c.get("publisher", "")), "ts": ts, "sent": sentiment(t)})
    except Exception:
        pass
    return out


PL_LOC = ("pl", "PL", "PL:pl")
CATALYST = "(upgrade OR downgrade OR guidance OR earnings OR lawsuit OR acquisition OR FDA OR contract OR investigation)"


def fetch_news(sym):
    """Newsy spółki: Yahoo + Google News (nazwa/symbol) + zapytanie o katalizatory (analitycy, wyniki, sprawy prawne, M&A); dla GPW także po polsku."""
    nm = NAME.get(sym)
    base = f'"{nm}" stock when:7d' if "." in sym and nm else f"{sym} stock when:7d"
    cat = f'{f"{chr(34)}{nm}{chr(34)}" if "." in sym and nm else sym} {CATALYST} when:7d'
    extra = gnews(f'"{nm}" akcje OR notowania when:7d', 5, PL_LOC) if sym.endswith(".WA") and nm else []
    items, seen = [], set()
    for a in sorted(ynews(sym) + gnews(base) + gnews(cat, 5) + extra, key=lambda a: -a["ts"]):
        key = re.sub(r"\W", "", a["title"].lower())[:40]
        if key and key not in seen and (not a["ts"] or time.time() - a["ts"] < 10 * 86400):
            seen.add(key)
            items.append(a)
    return sym, items[:10]


RSS_FEEDS = [("CNBC", "https://www.cnbc.com/id/100003114/device/rss/rss.html"), ("MarketWatch", "https://feeds.content.dowjones.io/public/rss/mw_topstories"),
             ("Yahoo Finance", "https://finance.yahoo.com/news/rssindex"), ("Nasdaq", "https://www.nasdaq.com/feed/rssoutbound?category=Markets"),
             ("Seeking Alpha", "https://seekingalpha.com/market_currents.xml"), ("Bankier.pl", "https://www.bankier.pl/rss/wiadomosci.xml")]


def rss_feed(item, k=6):
    name, url = item
    out = []
    try:
        r = requests.get(url, headers=UA, timeout=15)
        r.raise_for_status()
        for it in ET.fromstring(r.content).iter("item"):
            t = (it.findtext("title") or "").strip()
            try:
                ts = int(parsedate_to_datetime(it.findtext("pubDate")).timestamp())
            except Exception:
                ts = int(time.time())
            if t and time.time() - ts < 3 * 86400:
                out.append({"title": t, "url": it.findtext("link", ""), "src": name, "ts": ts, "sent": sentiment(t)})
            if len(out) >= k:
                break
    except Exception:
        pass
    return name, out


def market_feed():
    """Newsy rynkowe z kilku źródeł; zwraca (lista, {źródło: liczba}) – panel pokazuje, które źródła zadziałały."""
    with ThreadPoolExecutor(6) as ex:
        res = list(ex.map(rss_feed, RSS_FEEDS))
    items = [a for _, xs in res for a in xs] + ynews("SPY", 5) + gnews("stock market Wall Street when:2d", 6) + gnews("Federal Reserve economy when:3d", 4)
    cnt = {n_: len(xs) for n_, xs in res}
    seen, out = set(), []
    for a in sorted(items, key=lambda a: -a["ts"]):
        key = re.sub(r"\W", "", a["title"].lower())[:40]
        if key and key not in seen:
            seen.add(key); out.append(a)
    return out[:24], cnt


def stocktwits(sym):
    if ST_FAIL[0] >= 3:
        return sym, None
    try:
        r = requests.get(f"https://api.stocktwits.com/api/2/streams/symbol/{sym}.json", headers=UA, timeout=15)
        if r.status_code != 200:
            ST_FAIL[0] += 1
            return sym, None
        ST_FAIL[0] = 0
        sent = [((m.get("entities") or {}).get("sentiment") or {}).get("basic") for m in r.json().get("messages", [])]
        b, s = sent.count("Bullish"), sent.count("Bearish")
        return sym, {"bull": b, "bear": s, "pct": round(100 * b / (b + s)) if b + s >= 5 else None}
    except Exception:
        return sym, None


def pct(x):
    return n(x * 100, 1) if x is not None else None


def fund(sym):
    try:
        i = yf.Ticker(sym).info
        g = i.get
        er = g("netExpenseRatio") if g("netExpenseRatio") is not None else (pct(g("annualReportExpenseRatio")))
        return sym, {"rec": g("recommendationKey"), "target": n(g("targetMeanPrice")), "tlow": n(g("targetLowPrice")), "thigh": n(g("targetHighPrice")),
                     "analysts": g("numberOfAnalystOpinions"), "pe": n(g("trailingPE"), 1), "fpe": n(g("forwardPE"), 1), "peg": n(g("trailingPegRatio")),
                     "ps": n(g("priceToSalesTrailing12Months")), "pb": n(g("priceToBook")), "evebitda": n(g("enterpriseToEbitda"), 1), "mcap": g("marketCap"),
                     "rev": g("totalRevenue"), "revg": pct(g("revenueGrowth")), "gm": pct(g("grossMargins")), "om": pct(g("operatingMargins")),
                     "pm": pct(g("profitMargins")), "roe": pct(g("returnOnEquity")), "roa": pct(g("returnOnAssets")), "de": n(g("debtToEquity"), 1),
                     "cr": n(g("currentRatio")), "fcf": g("freeCashflow"), "eps": n(g("trailingEps")), "feps": n(g("forwardEps")),
                     "dr": n(g("dividendRate") if g("dividendRate") is not None else g("trailingAnnualDividendRate")), "exdiv": g("exDividendDate"),
                     "payout": pct(g("payoutRatio")), "short": pct(g("shortPercentOfFloat")), "beta": n(g("beta")), "sector": g("sector") or "",
                     "industry": g("industry") or "", "name": g("longName") or "", "desc": (g("longBusinessSummary") or "")[:300],
                     "emp": g("fullTimeEmployees"), "cur": g("currency"), "qt": g("quoteType"), "cat": g("category"), "aum": g("totalAssets"), "er": n(er, 3)}
    except Exception:
        return sym, None


def statements(sym):
    t = yf.Ticker(sym)

    def ser(df, labels, k, fmt):
        try:
            for lb in labels:
                if df is not None and lb in df.index:
                    s = df.loc[lb].dropna().sort_index().tail(k)
                    return [[d.strftime(fmt), n(v / 1e6, 1)] for d, v in s.items()]
        except Exception:
            pass
        return []

    def get(a):
        try:
            return getattr(t, a)
        except Exception:
            return None
    inc, cf, bs, q = get("income_stmt"), get("cashflow"), get("balance_sheet"), get("quarterly_income_stmt")
    out = {"y": {"rev": ser(inc, ["Total Revenue", "Operating Revenue"], 5, "%Y"), "net": ser(inc, ["Net Income"], 5, "%Y"),
                 "ebitda": ser(inc, ["EBITDA", "Normalized EBITDA"], 5, "%Y"), "fcf": ser(cf, ["Free Cash Flow"], 5, "%Y"),
                 "ocf": ser(cf, ["Operating Cash Flow"], 5, "%Y"), "assets": ser(bs, ["Total Assets"], 5, "%Y"),
                 "debt": ser(bs, ["Total Debt"], 5, "%Y"), "cash": ser(bs, ["Cash And Cash Equivalents"], 5, "%Y")},
           "q": {"rev": ser(q, ["Total Revenue", "Operating Revenue"], 6, "%Y-%m"), "net": ser(q, ["Net Income"], 6, "%Y-%m")}}
    try:
        fd = t.funds_data
        out["etf"] = {"hold": [[str(i), str(r.get("Name", ""))[:30], n(float(r.get("Holding Percent", 0)) * 100, 1)] for i, r in fd.top_holdings.head(10).iterrows()],
                      "sectors": {k: n(v * 100, 1) for k, v in (fd.sector_weightings or {}).items()}}
    except Exception:
        pass
    return out


def fin(sym):
    _, m = fund(sym)
    return sym, {"ts": time.time(), "m": m or {}, **statements(sym)}


def yf_alive():
    """Po pobraniu świec całego rynku Yahoo przestaje podawać dane analityków i daty wyników (401) do końca skanu.
    Jedno zapytanie kontrolne oszczędza setki nieudanych; dane kandydatów pobieramy i tak na początku skanu."""
    try:
        return bool(yf.Ticker("MSFT").calendar.get("Earnings Date"))
    except Exception:
        return False


def merge_x(e, o):
    """Dokłada nowe pola do poprzednich. Znacznik czasu odświeża tylko komplet, żeby niepełna odpowiedź nie zablokowała kolejnej próby."""
    x = {**(e.get("x") or {}), **{k: v for k, v in o.items() if k != "ts"}}
    if "ed" in o or "gu" in o or "r90" in o:
        x["ts"] = o["ts"]
    if len(x) > 0:
        e["x"] = x
    return e


def candidates(prev, fund_, k=90):
    """Kandydaci do kupna z poprzedniego skanu: trend w górę i mocne wyniki finansowe; najpierw z aktywnym sygnałem."""
    ok = [r for r in prev if not r.get("etf") and (r.get("lv") or 0) >= 2 and r.get("above50") and r.get("above200") and ((fund_.get(r["symbol"]) or {}).get("lts") or 0) >= 65]
    return [r["symbol"] for r in sorted(ok, key=lambda r: (-((r.get("lv") or 0) >= 3 and bool(r.get("plan"))), -(r.get("vscore") or 0)))[:k]]


def deep(sym):
    """Oczekiwania rynku dla pozycji portfela i najlepszych kandydatów: rewizje prognoz EPS, niespodzianki wyników,
    zmiany rekomendacji z 90 dni, transakcje insiderów, data wyników. Każde pole osobno – brak jednego nie psuje reszty."""
    t, o = yf.Ticker(sym), {"ts": time.time()}

    def part(f):
        try:
            f()
        except Exception:
            pass

    def trend():
        e = t.eps_trend
        for per in ("+1y", "0y"):
            if per in e.index:
                a, b, c = (float(e.loc[per, k]) for k in ("current", "30daysAgo", "90daysAgo"))
                if math.isfinite(a) and math.isfinite(c) and abs(c) > 0.05:   # przy EPS bliskim zera procent nic nie znaczy
                    o["r90"], o["r30"], o["rper"] = n((a - c) / abs(c) * 100, 1), n((a - b) / abs(b) * 100, 1) if math.isfinite(b) and b else None, per
                    return

    def revs():
        e = t.eps_revisions
        per = "0y" if "0y" in e.index else e.index[0]
        o["up30"], o["dn30"] = int(e.loc[per, "upLast30days"]), int(e.loc[per, "downLast30days"])

    def surprises():
        h = t.earnings_history.dropna(subset=["epsActual", "epsEstimate"]).tail(4)
        o["sur"] = [[str(i)[:10], n(r.epsActual), n(r.epsEstimate)] for i, r in h.iterrows()]

    def grades():
        g = t.upgrades_downgrades
        idx = [d.timestamp() for d in g.index]
        g = g[[time.time() - x < 90 * 86400 for x in idx]]
        a = g["Action"].astype(str).str.lower()
        o["gu"], o["gd"] = int((a == "up").sum()), int((a == "down").sum())

    def insiders():
        i = t.insider_purchases
        lab = i.iloc[:, 0].astype(str)
        v = i[lab.str.startswith("% Net Shares")].iloc[0]["Shares"]
        o["ins"] = n(float(v) * 100, 2)

    def cal():
        c = t.calendar
        for k, name in (("xd", "Ex-Dividend Date"), ("pd", "Dividend Date")):
            if c.get(name):
                o[k] = str(c[name])[:10]
        ed = c.get("Earnings Date")
        o["ed"] = str(ed[0] if isinstance(ed, (list, tuple)) else ed)[:10]
    for f in (trend, revs, surprises, grades, insiders, cal):
        part(f)
    return sym, o


def prev_json(name):
    """Poprzednia wersja pliku z GitHub Pages. 404 = pierwszy skan; inny błąd przerywa skan,
    żeby nie nadpisać archiwum (Pages podmienia całą stronę przy każdym wdrożeniu)."""
    repo = os.getenv("GITHUB_REPOSITORY", "adrianknothe/owner").split("/")
    r = requests.get(f"https://{repo[0]}.github.io/{repo[1]}/{name}", timeout=30)
    if r.status_code == 404:
        return {}
    r.raise_for_status()
    return r.json()


def earnings_days(sym):
    try:
        ed = yf.Ticker(sym).calendar.get("Earnings Date")
        return sym, ((ed[0] if isinstance(ed, (list, tuple)) else ed) - date.today()).days
    except Exception:
        return sym, None


def apewisdom():
    out = {}
    for p in (1, 2, 3):
        try:
            for x in requests.get(f"https://apewisdom.io/api/v1.0/filter/all-stocks/page/{p}", headers=UA, timeout=20).json().get("results", []):
                out[x["ticker"].upper().replace(".", "-")] = {"rank": x["rank"], "mentions": x["mentions"], "prev": x.get("mentions_24h_ago")}
        except Exception as e:
            print("apewisdom:", e)
    return out


def jget(url):
    try:
        return requests.get(url, headers=UA, timeout=20).json()
    except Exception:
        return {}


# ---------- rekomendacja łączona ----------
def verdict(r, mood):
    c, cl = {}, lambda x: round(max(-2, min(2, x)), 2)
    a200 = r["above200"]
    cf = r.get("cf")
    frac = cf[0] / cf[1] if cf and cf[1] else 1.0
    c["tech"] = [cl((r["score"] * 0.4 + (0.3 if a200 else -0.3 if a200 is False else 0)) * (0.6 + 0.4 * frac)), 0.5, f"potwierdzenia {cf[0]}/{cf[1]}" if cf else None]
    if r.get("news_n"):
        c["news"] = [cl(r["news_sent"] / 2), 0.2, f"{r['news_n']} wiadomości, bilans nastroju {r['news_sent']:+.0f}"]
    st = r.get("st")
    if st and st.get("pct") is not None:
        c["social"] = [cl((st["pct"] - 50) / 20), 0.1, f"StockTwits: {st['pct']}% wpisów byczych ({st['bull'] + st['bear']} ocenionych)"]
    f = r.get("fund") or {}
    a = {"strong_buy": 2, "buy": 1, "hold": 0, "underperform": -1, "sell": -2}.get(f.get("rec"))
    if a is not None:
        up = (f["target"] / r["price"] - 1) * 100 if f.get("target") else None
        a += 0.5 if up is not None and up > 15 else -0.5 if up is not None and up < -5 else 0
        c["analyst"] = [cl(a), 0.15, f"konsensus: {f['rec']}" + (f", cena docelowa {f['target']:.2f} ({up:+.0f}%)" if up is not None else "")]
    if r.get("mom_pct") is not None:
        c["momentum"] = [cl((r["mom_pct"] - 50) / 25), 0.10, f"momentum 12-1 m-cy: {r['mom_pct']}. percentyl rynku ({r['mom']:+.0f}%)"]
    if r.get("sec_rs") is not None:
        c["sector"] = [cl(r["sec_rs"] / 8), 0.05, f"sektor {r.get('sector')}: mediana siły względnej 3M {r['sec_rs']:+.1f} pp"]
    c["market"] = [mood[1] * 2, 0.05, f"rynek: {mood[0].lower()}"]
    tot = sum(v[0] * v[1] for v in c.values()) / sum(v[1] for v in c.values())
    nn = [v for k, v in c.items() if k not in ("market", "momentum", "sector")]   # momentum i sektor wynikają z cen – nie są niezależnym źródłem
    agree = sum(1 for v in nn if v[0] * tot > 0 and abs(v[0]) >= 0.3)
    conf = "wysoka" if len(nn) >= 3 and agree >= 3 else "średnia" if len(nn) >= 2 and agree >= 2 else "niska"
    if c["tech"][0] * tot < 0 and abs(c["tech"][0]) >= 0.3:
        conf = "sprzeczne"  # technika przeczy pozostałym sygnałom
    lv = 4 if tot >= 1.2 else 3 if tot >= 0.6 else 2 if tot > -0.6 else 1 if tot > -1.2 else 0
    flags = []
    if conf in ("niska", "sprzeczne"):
        lv = 3 if lv == 4 else 1 if lv == 0 else lv
    if conf == "sprzeczne" and lv >= 3:
        lv = 2; flags.append("Sygnały są sprzeczne – analiza techniczna nie potwierdza newsów/analityków, nie kupuj wbrew trendowi")
    if lv >= 3 and cf and cf[1] >= 4 and frac < 0.5:
        lv = 2
        flags.append(f"Za mało potwierdzeń technicznych ({cf[0]} z {cf[1]}) – sygnał uznany za niepewny")
    if lv >= 3 and r.get("earnings_days") is not None and r["earnings_days"] <= 5:
        lv -= 1; flags.append(f"Wyniki kwartalne za {r['earnings_days']} dni – obniżono ocenę (ryzyko luki)")
    if lv >= 3 and r["rsi"] and r["rsi"] > 78:
        lv -= 1; flags.append("RSI > 78 – spółka wykupiona, obniżono ocenę")
    if lv >= 3 and mood[1] < 0:
        flags.append("Słaby rynek ogólny – zmniejsz wielkość pozycji")
    if f.get("short") is not None and f["short"] > 15:
        flags.append(f"Wysoki udział krótkiej sprzedaży ({f['short']:.0f}% free float) – ryzyko gwałtownych ruchów w obie strony")
    if f.get("beta") is not None and f["beta"] > 1.8:
        flags.append(f"Beta {f['beta']:.1f} – spółka porusza się wyraźnie mocniej niż rynek")
    if r.get("atr_pct") and r["atr_pct"] > 6:
        flags.append(f"Wysoka zmienność dzienna (ATR {r['atr_pct']:.1f}% ceny) – zmniejsz wielkość pozycji")
    if lv >= 3 and VIX[0] is not None and VIX[0] > 25:
        flags.append(f"VIX {VIX[0]:.0f} (>25) – podwyższona zmienność rynku, zmniejsz wielkość pozycji")
    if (r.get("reddit") or {}).get("rank", 999) <= 25:
        flags.append("Wysokie zainteresowanie na Reddit – ryzyko nagłych ruchów (hype)")
    if r.get("dq"):
        flags.extend(r["dq"])
        if r.get("dqs") and lv >= 3:
            lv = 2
    r.update(lv=lv, vscore=round(tot, 2), conf=conf, compl=round(sum(v[1] for v in c.values()) / 1.15 * 100)   # 1,15 = suma wag wszystkich składników
             , flags=flags, comps={k: v[::2] for k, v in c.items()})



COST = 0.001  # założenie: 0,1% na stronę (prowizja + poślizg)
SETUPS = ("Wybicie", "Trend", "Odbicie")


def nbp_rates():
    """Oficjalne średnie kursy NBP (tabela A) – zapas, gdy Yahoo nie poda kursu. Bez kursu USD/PLN portfel nie da się wycenić."""
    try:
        t = requests.get("https://api.nbp.pl/api/exchangerates/tables/A/?format=json", headers=UA, timeout=20).json()[0]
        return {x["code"]: (float(x["mid"]), t["effectiveDate"]) for x in t["rates"]}
    except Exception as e:
        print("nbp:", e)
        return {}


def fx_rates():
    out = {"PLN": {"r": 1.0, "d": None, "src": "—"}}
    pairs = {c: f"{c}PLN=X" for c in ("USD", "EUR", "GBP", "CHF", "CZK", "SEK", "NOK", "DKK")}
    d = dl(list(pairs.values()), "7d")
    for c, t in pairs.items():
        try:
            sr = d[t]["Close"].dropna()
            out[c] = {"r": n(sr.iloc[-1], 4), "d": sr.index[-1].strftime("%Y-%m-%d"), "src": f"Yahoo Finance ({t}, zamknięcie dzienne)"}
        except Exception:
            pass
    miss = [c for c in pairs if not (out.get(c) or {}).get("r")]
    if miss:
        nb = nbp_rates()
        for c in miss:
            if c in nb:
                out[c] = {"r": round(nb[c][0], 4), "d": nb[c][1], "src": "NBP (kurs średni, tabela A)"}
        print(f"Kursy: brak w Yahoo {miss}, z NBP uzupełniono {[c for c in miss if c in out]}")
    print("Kursy do PLN:", {c: (v["r"], v["d"]) for c, v in out.items() if c in ("USD", "EUR", "GBP")})
    return out


def _vol(b):
    v = getattr(b, "Volume", 0)
    return int(v) if v == v else 0


def eval_one(s, after, bench, keep=True):
    """Ocena sygnału na danych dziennych. Wejście: otwarcie NASTĘPNEJ sesji + poślizg (sygnał nie jest dostępny przed zamknięciem).
    Jeśli stop i cel mieszczą się w jednej świecy, kolejność jest nieznana -> 'amb' (nie zakładamy korzystnej)."""
    if len(after) < 1:
        return
    entry = float(after.Open.iloc[0]) * (1 + COST)
    bn = bench.loc[bench.index.intersection(after.index)] if bench is not None else None
    for k in (5, 10, 20):
        if len(after) >= k:
            s[f"r{k}"] = round((float(after.Close.iloc[k - 1]) * (1 - COST) / entry - 1) * 100, 2)
            if bn is not None and len(bn) >= k:
                s[f"b{k}"] = round((float(bn.Close.iloc[k - 1]) / float(bn.Open.iloc[0]) - 1) * 100, 2)
    s["mfe"], s["mae"], s["n"] = round((float(after.High.max()) / entry - 1) * 100, 2), round((float(after.Low.min()) / entry - 1) * 100, 2), len(after)
    if keep:
        s["fb"] = [[round(float(b.Open), 2), round(float(b.High), 2), round(float(b.Low), 2), round(float(b.Close), 2), _vol(b)] for b in after.itertuples()]
    if len(after) >= 10:
        s["g10"] = round((float(after.Close.iloc[9]) / float(after.Open.iloc[0]) - 1) * 100, 2)
    s["ex"] = None
    for _, b in after.iterrows():
        hs, ht = b.Low <= s["s"], b.High >= s["t1"]
        if hs or ht:
            s["ex"] = "amb" if hs and ht else "stop" if hs else "t1"
            break


def archive(S, rows):
    cut = time.time() - 7 * 86400
    recent = {(x["sym"], x["setup"]) for x in S if x["ts"] > cut}
    for r in rows:
        p = r["plan"]
        if r["lv"] >= 3 and p and p.get("state") == "teraz" and (r["symbol"], p["setup"]) not in recent:
            S.append({"sym": r["symbol"], "ts": int(time.time()), "bd": r["bar"][0], "bar": r["bar"][1:], "setup": p["setup"], "px": r["price"], "lv": r["lv"],
                      "vs": r["vscore"], "cf": r["conf"], "cp": r.get("compl"), "comps": {k: v[0] for k, v in (r.get("comps") or {}).items()},
                      "e": p["entry"], "s": p["stop"], "t1": p["t1"], "t2": p["t2"],
                      "pt": (r.get("mc") or {}).get("sc", {}).get("neutral", {}).get("pt"), "mq": [(r.get("mc") or {}).get("sc", {}).get("neutral", {}).get("q", [None] * 5)[i] for i in (0, 4)]})
        if (r.get("strong") or {}).get("ok") and p and p.get("state") == "teraz" and (r["symbol"], "Mocny") not in recent:   # osobny pomiar ostrego filtra
            S.append({"sym": r["symbol"], "ts": int(time.time()), "bd": r["bar"][0], "bar": r["bar"][1:], "setup": "Mocny", "px": r["price"], "lv": r["lv"], "vs": r["vscore"], "cf": r["conf"], "cp": r.get("compl"),
                      "e": p["entry"], "s": p["stop"], "t1": p["t1"], "t2": p["t2"], "k": r["strong"]["p"]})
    todo = [x for x in S if "r20" not in x and x["ts"] < time.time() - 86400]
    syms = sorted({x["sym"] for x in todo} | {"SPY"})
    bars = {}
    for i in range(0, len(syms), 100):
        d = dl(syms[i:i + 100], "3mo")
        for t in syms[i:i + 100]:
            try:
                bars[t] = d[t].dropna(subset=["Close"])
            except Exception:
                pass
    for x in todo:
        df = bars.get(x["sym"])
        if df is not None:
            eval_one(x, df[df.index.strftime("%Y-%m-%d") > x["bd"]].head(20), bars.get("SPY"))
    return S[-3000:]


GIELDY = {"US": "NYSE", "PL": "XWAR", "DE": "XETR", "UK": "LSE"}


def dni_bez_sesji(start=None, days=200):
    """Dni robocze bez sesji i sesje skrócone na giełdach, na których można mieć pozycje (dla kalendarza i terminów zleceń)."""
    import pandas as pd
    import pandas_market_calendars as mcal
    start = pd.Timestamp(start or date.today())
    end, off, half = start + pd.Timedelta(days=days), {}, {}
    for m, name in GIELDY.items():
        c = mcal.get_calendar(name)
        sch = c.schedule(start_date=start, end_date=end)
        ses = {d.strftime("%Y-%m-%d") for d in sch.index}
        off[m] = [d.strftime("%Y-%m-%d") for d in pd.bdate_range(start, end) if d.strftime("%Y-%m-%d") not in ses]
        half[m] = {d.strftime("%Y-%m-%d"): int(r.market_close.timestamp()) for d, r in c.early_closes(sch).iterrows()}
    return {"ts": time.time(), "do": end.strftime("%Y-%m-%d"), "off": off, "half": half}


def days_to(d):
    try:
        return (time.mktime(time.strptime(str(d)[:10], "%Y-%m-%d")) - time.time()) / 86400
    except ValueError:
        return None


MIN_CAP = 2e9   # USD, dolna granica spółki średniej: mniejsze bywają zbyt zmienne i zależne od jednego zdarzenia


def cap_usd(m, usd):
    """Kapitalizacja w USD. Yahoo podaje ją w walucie głównej także tam, gdzie kurs jest w pensach."""
    c = {"GBp": "GBP", "GBX": "GBP"}.get(m.get("cur") or "USD", m.get("cur") or "USD")
    f = 1 if c == "USD" else usd.get(c)
    return m["mcap"] * f if m.get("mcap") and f else None


def conviction(r, e, mood):
    """Ostry filtr kupna: niezależne źródła muszą się zgadzać. Brak danych = warunek niespełniony, nigdy domyślne „tak”.
    Zwraca None dla ETF-ów i spółek daleko od progu, inaczej {ok, p, n, miss, yes}."""
    lt = r.get("lt")
    if r.get("etf") or not lt or (r["lv"] < 3 and lt["s"] < 65):
        return None
    x = (e or {}).get("x") or {}
    ed = r.get("earnings_days")
    if ed is None:
        ed = days_to(x.get("ed"))
    C = [("trend w górę (cena nad średnią z 50 i 200 sesji)", bool(r.get("above50") and r.get("above200"))),
         ("moment wejścia potwierdzony technicznie", bool(r["lv"] >= 3 and r.get("plan"))),
         (f"mocne wyniki finansowe ({lt['s']}/100)", lt["s"] >= 65),
         ("prognozy zysku w górę", (x.get("r90") or 0) > 0),
         ("więcej podwyżek niż obniżek rekomendacji", x.get("gu") is not None and x.get("gd") is not None and x["gu"] >= x["gd"] and x["gu"] > 0),
         ("analitycy widzą ponad 10% potencjału", (lt.get("up") or 0) >= 10 and (lt.get("an") or 0) >= 5),
         ("przewaga dobrych newsów", bool(r.get("news_n")) and (r.get("news_sent") or 0) > 0),
         ("brak raportu wyników w ciągu 5 dni", ed is not None and (ed > 5 or ed < -1)),
         ("rynek nie jest w trendzie spadkowym", mood[1] >= 0),
         ("spółka warta ponad 2 mld USD", (r.get("capu") or 0) >= MIN_CAP)]
    hard = [C[i][1] for i in (0, 1, 2, 7, 8, 9)]   # bez tych sześciu nie ma kupna
    soft = sum(C[i][1] for i in (3, 4, 5, 6))      # z czterech źródeł zewnętrznych co najmniej trzy
    neg = (x.get("r90") or 0) < -2 or (r.get("news_sent") or 0) < 0 or bool(r.get("dqs"))
    unk = {3: x.get("r90") is None, 4: x.get("gu") is None, 5: lt.get("up") is None, 6: not r.get("news_n"), 7: ed is None, 9: r.get("capu") is None}
    NM = {0: "trend w górę", 1: "moment wejścia", 2: "mocne wyniki finansowe", 3: "rosnące prognozy zysku", 4: "podwyżki rekomendacji", 5: "potencjał ponad 10% według analityków", 6: "przewaga dobrych newsów", 7: "bezpieczny odstęp od raportu wyników", 8: "sprzyjający rynek", 9: "wielkość (ponad 2 mld USD)"}
    UN = {3: "dane o prognozach zysku", 4: "dane o rekomendacjach", 5: "cena docelowa", 6: "świeże newsy", 7: "data raportu wyników", 9: "dane o wielkości spółki"}
    miss = [UN[i] if unk.get(i) else NM[i] for i, c in enumerate(C) if not c[1]]
    return {"ok": all(hard) and soft >= 3 and not neg, "p": sum(c[1] for c in C), "n": len(C), "yes": [c[0] for c in C if c[1]], "miss": miss}


def summarize(g):
    o = {"n": len(g), "from": min((x["ts"] for x in g), default=None), "to": max((x["ts"] for x in g), default=None)}
    for k in (5, 10, 20):
        h = [x for x in g if f"r{k}" in x]
        o[f"n{k}"] = len(h)
        if h:
            o[f"w{k}"] = round(100 * sum(x[f"r{k}"] > 0 for x in h) / len(h))
            o[f"a{k}"] = round(sum(x[f"r{k}"] for x in h) / len(h), 2)
            hb = [x for x in h if f"b{k}" in x]
            if hb:
                o[f"x{k}"] = round(sum(x[f"r{k}"] - x[f"b{k}"] for x in hb) / len(hb), 2)
    ev = [x for x in g if "ex" in x]
    o.update(ev=len(ev), t1=sum(x["ex"] == "t1" for x in ev), stop=sum(x["ex"] == "stop" for x in ev), amb=sum(x["ex"] == "amb" for x in ev))
    if ev:
        o["mfe"], o["mae"] = round(sum(x["mfe"] for x in ev) / len(ev), 2), round(sum(x["mae"] for x in ev) / len(ev), 2)
    cv = [x for x in g if "g10" in x and x.get("mq") and x["mq"][0] is not None]
    if cv:
        o["ncov"], o["cov90"] = len(cv), round(100 * sum(x["mq"][0] <= x["g10"] <= x["mq"][1] for x in cv) / len(cv))
    return o


def sig_stats(S):
    return {st: summarize([x for x in S if x["setup"] == st]) for st in SETUPS}


# ---------- powiadomienia poza aplikacją (Telegram) ----------
def hid(k):
    return hashlib.sha1(("owner:" + k).encode()).hexdigest()[:12]  # w publicznym pliku stanu nie ujawniamy symboli


def parse_rules(txt):
    """Reguły z sekretu NOTIFY_RULES, np.:  AAPL >= 200 | NVDA <= 120 | signal NVDA AAPL | earnings MSFT"""
    rules = []
    for line in (txt or "").splitlines():
        t = line.split("#")[0].split()
        try:
            if t and t[0].lower() in ("signal", "earnings"):
                rules += [(t[0].lower(), x.upper()) for x in t[1:]]
            elif len(t) == 3 and t[1] in (">=", "<="):
                rules.append(("price", t[0].upper(), t[1], float(t[2])))
        except ValueError:
            pass
    return rules


def eval_rules(rules, by_sym, state, now=None):
    now = now or time.time()
    st = {"fired": {k: v for k, v in (state.get("fired") or {}).items() if now - v < 30 * 86400}, "lv": dict(state.get("lv") or {})}
    msgs = []
    for r in rules:
        x = by_sym.get(r[1])
        if not x:
            continue
        if r[0] == "price":
            cond = x["price"] >= r[3] if r[2] == ">=" else x["price"] <= r[3]
            key = hid(f"p:{r[1]}{r[2]}{r[3]}")
            if cond and key not in st["fired"]:
                msgs.append(f"{r[1]}: cena {x['price']} {r[2]} {r[3]}"); st["fired"][key] = now
            elif not cond:
                st["fired"].pop(key, None)
        elif r[0] == "signal":
            key = hid("lv:" + r[1]); prev = st["lv"].get(key)
            if prev is not None and prev < 3 <= x["lv"]:
                msgs.append(f"{r[1]}: nowy sygnał kupna ({['Sprzedaj', 'Unikaj', 'Obserwuj', 'Kupno', 'Silne kupno'][x['lv']]})")
            st["lv"][key] = x["lv"]
        elif r[0] == "earnings" and x.get("earnings_days") is not None and 0 <= x["earnings_days"] <= 3:
            key = hid(f"e:{r[1]}:{time.strftime('%Y-%m', time.gmtime(now))}")
            if key not in st["fired"]:
                msgs.append(f"{r[1]}: wyniki kwartalne za {x['earnings_days']} dni"); st["fired"][key] = now
    return msgs, st


def long_term(r, e):
    """Ocena długoterminowa (12–36 mies.) z danych finansowych. Progi bezwzględne, bez korekty branżowej; None gdy za mało danych."""
    m, y = (e or {}).get("m") or {}, (e or {}).get("y") or {}
    if not m:
        return None
    sc = lambda v, lo, hi: None if v is None else max(0.0, min(1.0, (v - lo) / (hi - lo)))
    inv = lambda v: None if v is None else 1 - v
    avg = lambda xs: (sum(x for x in xs if x is not None) / len([x for x in xs if x is not None])) if any(x is not None for x in xs) else None
    rev = y.get("rev") or []
    cagr = ((rev[-1][1] / rev[0][1]) ** (1 / (len(rev) - 1)) - 1) * 100 if len(rev) >= 3 and (rev[0][1] or 0) > 0 and (rev[-1][1] or 0) > 0 else None
    fcfm = m["fcf"] / m["rev"] * 100 if m.get("fcf") is not None and m.get("rev") else None
    pe = m["pe"] if (m.get("pe") or 0) > 0 else None
    up = (m["target"] / r["price"] - 1) * 100 if m.get("target") and r.get("price") else None
    dy = m["dr"] / r["price"] * 100 if m.get("dr") and r.get("price") else None
    P = {"quality": (avg([sc(m.get("roe"), 5, 25), sc(m.get("om"), 5, 25), sc(m.get("pm"), 3, 20), sc(fcfm, 0, 12)]), .30),
         "growth": (avg([sc(m.get("revg"), 0, 20), sc(cagr, 0, 15)]), .25),
         "value": (avg([inv(sc(pe, 12, 40)), inv(sc(m["fpe"] if (m.get("fpe") or 0) > 0 else None, 12, 35)), inv(sc(m["evebitda"] if (m.get("evebitda") or 0) > 0 else None, 8, 25)), sc(up, -5, 25)]), .20),
         "safety": (avg([inv(sc(m.get("de"), 50, 250)), sc(m.get("cr"), .8, 2.0)]), .15),
         "income": (avg([sc(dy, 0, 4), inv(sc(m.get("payout"), 60, 110))]) if dy else None, .05),
         "trend": (avg([None if r.get("above200") is None else float(r["above200"]), sc(r.get("hi52_pct"), -40, -5)]), .05)}
    av = {k: v for k, v in P.items() if v[0] is not None}
    cov = round(sum(w for _, w in av.values()) * 100)
    if cov < 40 or "quality" not in av and "growth" not in av:
        return None
    s = round(sum(v * w for v, w in av.values()) / sum(w for _, w in av.values()) * 100)
    p = {k: (round(v[0] * 100) if v[0] is not None else None) for k, v in P.items()}
    tr_ok, val_ok = (av["trend"][0] >= .5) if "trend" in av else True, (av["value"][0] >= .3) if "value" in av else True
    act = "Gromadź" if s >= 65 and tr_ok and val_ok else "Obserwuj" if s >= 55 else "Unikaj" if s < 40 else "Trzymaj"
    why = [t for t in (f"ROE {m['roe']:.0f}%" if m.get("roe") is not None else None, f"marża operacyjna {m['om']:.0f}%" if m.get("om") is not None else None, f"wzrost przychodów {m['revg']:.0f}% r/r" if m.get("revg") is not None else None,
                       f"P/E {m['pe']:.0f}" if pe else None, f"cel analityków {up:+.0f}%" if up is not None else None, f"dywidenda {dy:.1f}%" if dy else None) if t]
    fl = [t for t in ("strata netto (brak sensownego P/E)" if (m.get("eps") or 0) < 0 else None, "ujemny free cash flow" if (m.get("fcf") or 0) < 0 else None, "spadek przychodów" if (m.get("revg") or 0) < 0 else None,
                      "wysokie zadłużenie" if (m.get("de") or 0) > 200 else None, "payout > 90%" if (m.get("payout") or 0) > 90 else None, "cena poniżej SMA200" if r.get("above200") is False else None) if t]
    return {"s": s, "l": "Silne" if s >= 70 else "Dobre" if s >= 55 else "Przeciętne" if s >= 40 else "Słabe", "a": act, "cov": cov, "p": p, "why": why, "fl": fl, "up": round(up, 1) if up is not None else None, "tg": m.get("target"), "an": m.get("analysts")}


def fetch_bars(syms, period="3mo"):
    out = {}
    for i in range(0, len(syms), 100):
        d = dl(syms[i:i + 100], period)
        if d is None:
            continue
        for t in syms[i:i + 100]:
            try:
                out[t] = d[t].dropna(subset=["Open", "High", "Low", "Close"])
            except Exception:
                pass
    return out


def main():
    FUND0 = prev_json("fundamentals.json").get("d", {})  # najpierw archiwa: błąd sieci = przerwanie, bez utraty danych
    SIG0 = prev_json("signals.json")
    NEWS0 = prev_json("news.json").get("d", {})
    PAPER0 = prev_json("paper.json")   # stan symulatora – błąd sieci przerywa skan (nie gubimy stanu)
    uni = get_universe()
    try:   # symbole niepłynne z poprzednich skanów – ponownie sprawdzane co ~7 dni, dzięki czemu skan zostaje w budżecie czasu
        SKIP = prev_json("skip.json")
    except Exception:
        SKIP = {}
    all_syms = list(uni)
    syms = [s for s in all_syms if uni[s].get("extra") or time.time() - SKIP.get(s, 0) > (6 + zlib.crc32(s.encode()) % 3) * 86400]
    attempted = 0
    fx = fx_rates()
    usd = {c: v["r"] / fx["USD"]["r"] for c, v in fx.items() if v.get("r") and fx.get("USD", {}).get("r")}
    usd["GBX"], usd["PLN"] = usd.get("GBP", 1.3) / 100, (1 / fx["USD"]["r"]) if fx.get("USD", {}).get("r") else 0.26
    bm = {}
    for mk, ts_ in (("DE", ("^GDAXI",)), ("UK", ("^FTSE",)), ("PL", PL_BENCH)):
        bm[mk] = None  # brak benchmarku: siła względna nie jest liczona (nie podstawiamy S&P)
        for t in ts_:
            try:
                d0 = yf.download(t, period="1y", auto_adjust=True, progress=False)
                d0.columns = d0.columns.get_level_values(0)
                bm[mk] = ret_n(d0)
            except Exception:
                pass
            if bm[mk] is not None:
                break
    bm["US"] = None
    spy = yf.download("SPY", period="1y", auto_adjust=True, progress=False)
    spy.columns = spy.columns.get_level_values(0)
    spy3m = ret_n(spy)
    bm_us = spy3m

    try:
        vx = yf.download("^VIX", period="1mo", auto_adjust=True, progress=False)
        vx.columns = vx.columns.get_level_values(0)
        VIX[0] = float(vx.Close.dropna().iloc[-1])
    except Exception:
        VIX[0] = None
    # NAJPIERW (przed długim skanem rynku, żeby budżet czasu go nie ucinał): dane finansowe i newsy dla najważniejszych symboli
    FUND, NEWS = FUND0, NEWS0
    NAME.update({s: m.get("name", "") for s, m in uni.items()})
    pre = list(dict.fromkeys([s for s, m in uni.items() if m.get("extra")] + list(uni)[:2300]))
    fstat = {"try": 0, "ok": 0}
    try:
        pri = {s for s, m in uni.items() if m.get("extra")}
        need_f = sorted([s for s in pre if time.time() - FUND.get(s, {}).get("ts", 0) > 7 * 86400], key=lambda s: (s not in pri, FUND.get(s, {}).get("ts", 0)))[:FUND_N]
        need_n = sorted([s for s in pre if time.time() - NEWS.get(s, {}).get("ts", 0) > 3 * 3600], key=lambda s: (s not in pri, NEWS.get(s, {}).get("ts", 0)))[:NEWS_N]   # najstarsze najpierw – rotacja obejmuje cały rynek
        with ThreadPoolExecutor(8) as ex:
            for s, d in ex.map(fin, need_f):
                fstat["try"] += 1
                if d["m"] or d["y"]["rev"]:
                    FUND.setdefault(s, {}).update(d)
                    fstat["ok"] += 1
            for s, items in ex.map(fetch_news, need_n):
                NEWS[s] = {"ts": time.time(), "items": items}
        print(f"Wstępnie: dane finansowe {fstat['ok']}/{fstat['try']}, newsy {len(need_n)}, {elapsed():.1f} min")
    except Exception as e:
        print("wstępne dane:", e)

    try:
        PREV = prev_json("results.json").get("results") or []
    except Exception as e:
        PREV = []
        print("poprzedni skan:", type(e).__name__)
    qp = []
    CAND0 = [s for s in candidates(PREV, FUND) if s in uni]
    try:   # konsensus analityków dla spółek z aktywnym planem i kandydatów (na początku skanu, póki Yahoo odpowiada)
        qp = [r["symbol"] for r in sorted((r for r in PREV if r.get("plan") and not r.get("etf")), key=lambda r: -(r["plan"].get("quality") or 0))[:80]]
        nf_ = [s for s in dict.fromkeys(CAND0 + qp) if s in uni and time.time() - max((FUND.get(s) or {}).get("mts", 0), (FUND.get(s) or {}).get("ts", 0)) > 20 * 3600][:90]
        with ThreadPoolExecutor(8) as ex:
            got_ = 0
            for s, m in ex.map(fund, nf_):
                if m:
                    FUND.setdefault(s, {}).update(m=m, mts=time.time())
                    got_ += 1
        print(f"Kandydaci z poprzedniego skanu: {len(CAND0)}; konsensus {got_}/{len(nf_)}, {elapsed():.1f} min")
    except Exception as e:
        print("konsensus:", type(e).__name__, e)

    try:   # oczekiwania (rewizje EPS, niespodzianki, zmiany rekomendacji): własne symbole i najwyżej ocenione spółki, odświeżanie co 20 h
        top = sorted((s for s in FUND if (FUND[s].get("lts") or 0) >= 65), key=lambda s: -FUND[s]["lts"])[:60]
        dq = [s for s in dict.fromkeys([s for s in uni if uni[s].get("extra") and not uni[s].get("etf")] + CAND0 + qp[:40] + top) if s in uni and time.time() - (FUND.get(s, {}).get("x") or {}).get("ts", 0) > 20 * 3600][:120]
        with ThreadPoolExecutor(8) as ex:
            for s, o in ex.map(deep, dq):
                merge_x(FUND.setdefault(s, {}), o)
        print(f"Oczekiwania analityków: {sum(1 for s in dq if time.time() - ((FUND.get(s) or {}).get('x') or {}).get('ts', 0) < 3600)}/{len(dq)} kompletnych; {elapsed():.1f} min; przykład {dq[:1]}: {(FUND.get(dq[0]) or {}).get('x') if dq else None}")
    except Exception as e:
        print("oczekiwania:", e)

    # etap 1: cały rynek (1 rok dziennych świec), tylko płynne spółki; symbole bez danych są ponawiane (mniejsze paczki)
    rows, got, attempted = [], set(), 0

    def proc(data, chunk):
        for s in chunk:
            try:
                df = ohlc(data[s])
                if len(df):
                    got.add(s)
                m, mk = uni[s], uni[s].get("mkt", "US")
                uf = usd.get(m.get("cur") or "USD", 1.0)
                dv = (df.Close * df.Volume).tail(20).mean() * uf
                ok = m.get("extra") or (mk != "US" and dv >= 2e5) or (mk == "US" and df.Close.iloc[-1] >= 1.5 and dv >= (3e6 if m.get("etf") else 1e6))
                if len(df) and not ok:
                    SKIP[s] = time.time()
                elif len(df):
                    SKIP.pop(s, None)
                if len(df) >= 70 and ok:
                    r_ = row(s, df.copy(), m, bm_us if mk == "US" else bm.get(mk), uf)
                    q = qual(df)
                    r_["dq"], r_["dqs"] = [x[0] for x in q], any(x[1] for x in q)
                    rows.append(r_)
                    write_hist(s, df)
            except Exception:
                pass

    for i in range(0, len(syms), CHUNK):
        if elapsed() > 13:
            print(f"Przekroczono budżet czasu – przeskanowano {i} z {len(syms)}"); break
        attempted = min(i + CHUNK, len(syms))
        data = dl(syms[i:i + CHUNK], "1y")
        if data is not None:
            proc(data, syms[i:i + CHUNK])
        time.sleep(0.5)
    miss = [s for s in syms[:attempted] if s not in got]
    miss.sort(key=lambda s: not uni[s].get("extra"))   # najpierw moje instrumenty
    n_retry = 0
    for i in range(0, min(len(miss), 240), 30):
        if elapsed() > 12:
            break
        data = dl(miss[i:i + 30], "1y")
        if data is not None:
            proc(data, miss[i:i + 30]); n_retry += len(miss[i:i + 30])
        time.sleep(0.5)
    miss = [s for s in miss if s not in got]
    # nieaktualne notowania (wstrzymany obrót, wycofanie z giełdy): odniesienie = najnowsza sesja na danym rynku
    ref = {}
    for r_ in rows:
        ref[r_["mkt"]] = max(ref.get(r_["mkt"], ""), r_["bar"][0])
    stale = []
    for r_ in rows:
        try:
            gap = (date.fromisoformat(ref[r_["mkt"]]) - date.fromisoformat(r_["bar"][0])).days
        except Exception:
            continue
        if gap >= 4:
            r_["dq"].append(f"Notowania nieaktualne – ostatnia sesja {r_['bar'][0]}"); r_["dqs"] = True; stale.append(r_["symbol"])
    # momentum 12-1 (percentyl w obrębie rynku) i siła sektora (mediana siły względnej 3M) – oceny przekrojowe
    for mk in {r_["mkt"] for r_ in rows}:
        sub = [r_ for r_ in rows if r_["mkt"] == mk and r_.get("mom") is not None]
        if len(sub) >= 30:
            srt = sorted(x["mom"] for x in sub)
            for r_ in sub:
                r_["mom_pct"] = round(100 * sum(v < r_["mom"] for v in srt) / (len(srt) - 1)) if len(srt) > 1 else None
    secs = {}
    for r_ in rows:
        if r_.get("sector") and r_.get("rs") is not None and not r_["etf"]:
            secs.setdefault((r_["mkt"], r_["sector"]), []).append(r_["rs"])
    for r_ in rows:
        v = secs.get((r_["mkt"], r_.get("sector")))
        if v and len(v) >= 8:
            srt = sorted(v)
            r_["sec_rs"] = round(srt[len(srt) // 2], 1)
    if len(rows) < 100:
        raise SystemExit(f"Zbyt mało danych ({len(rows)}) – przerywam, żeby nie nadpisać strony")
    print(f"Etap 1: {len(rows)} płynnych spółek, {elapsed():.1f} min")

    def mood_of(rs_):
        N = max(1, len(rs_))
        a50, buy, sell = sum(r["above50"] for r in rs_) / N, sum(r["label"] == "kupno" for r in rs_) / N, sum(r["label"] == "sprzedaż" for r in rs_) / N
        md = ("Byczy", 0.5) if a50 >= .6 and buy > sell else ("Niedźwiedzi", -0.5) if a50 < .4 or sell > buy * 1.5 else ("Mieszany", 0.0)
        return md, {"name": md[0], "a50": round(a50 * 100), "buy": round(buy * 100), "sell": round(sell * 100), "adv": round(sum((r["change_pct"] or 0) > 0 for r in rs_) / N * 100), "n": len(rs_)}
    mood, market = mood_of([r for r in rows if r["mkt"] == "US"] or rows)
    moods, market_by = {"US": mood}, {"US": market}
    for mk in ("DE", "UK", "PL"):
        sub = [r for r in rows if r["mkt"] == mk]
        if len(sub) >= 25:
            moods[mk], market_by[mk] = mood_of(sub)

    # etap 2: Reddit, newsy, analitycy, social, wyniki – dla najciekawszych spółek
    NAME.update({r["symbol"]: r["name"] for r in rows})
    reddit = apewisdom()
    for r in rows:
        r["reddit"] = reddit.get(r["symbol"])
    cand = sorted(rows, key=lambda r: -(r["plan"]["quality"] if r["plan"] else abs(r["score"]) * 10))[:140]
    movers = sorted(rows, key=lambda r: -abs(r["change_pct"] or 0))[:20]
    focus = list(dict.fromkeys([r["symbol"] for r in cand] + [r["symbol"] for r in movers]))
    news, market_news, st_trend, news_src = {}, [], [], {}
    alive = False
    if elapsed() < 15:
        alive = yf_alive()
        print("Yahoo po skanie rynku:", "odpowiada" if alive else "nie podaje danych analityków, używam pobranych na początku")
        with ThreadPoolExecutor(8) as ex:
            news = dict(ex.map(fetch_news, focus))
            fu = dict(ex.map(fund, focus[:90])) if alive else {}
            ea_syms = list(dict.fromkeys([r["symbol"] for r in cand[:60]] + [r["symbol"] for r in sorted((x for x in rows if x["plan"]), key=lambda x: -x["plan"]["quality"])[:100]]))
            ea = dict(ex.map(earnings_days, ea_syms)) if alive else {}
            sto = dict(ex.map(stocktwits, focus[:50]))
        for r in rows:
            s = r["symbol"]
            if s in news:
                ns = news[s]
                r["news_n"] = len(ns)
                r["news_sent"] = round(sum(a["sent"] * (1 if time.time() - a["ts"] < 72 * 3600 else .5) for a in ns), 1)
            m = fu.get(s)
            r["fund"] = {k: m.get(k) for k in ("rec", "target", "analysts", "pe", "fpe", "mcap", "short", "beta", "sector", "industry", "dr", "payout", "exdiv")} if m else None
            r["st"] = sto.get(s)
            if m:
                FUND.setdefault(s, {}).update(m=m, mts=time.time())
            if r["fund"] and r["fund"].get("sector") and not r["sector"]:
                r["sector"] = r["fund"]["sector"]
            e = ea.get(s)
            if e is None:
                e = days_to(((FUND.get(s) or {}).get("x") or {}).get("ed"))
            r["earnings_days"] = int(e) if e is not None and 0 <= e <= 10 else None
        market_news, news_src = market_feed()
        st_trend = [{"s": x["symbol"], "t": x.get("title", "")} for x in jget("https://api.stocktwits.com/api/2/trending/symbols.json").get("symbols", [])[:12]]
    # luki: spółki poza paczką bieżącego skanu korzystają z zapisanych wcześniej newsów i danych finansowych
    for r in rows:
        s = r["symbol"]
        if "news_n" not in r:
            ns = (NEWS.get(s) or {}).get("items")
            if ns and time.time() - NEWS[s]["ts"] < 36 * 3600:
                r["news_n"], r["news_sent"] = news_stats(ns)
        if not r.get("fund"):
            m_ = (FUND.get(s) or {}).get("m")
            if m_:
                r["fund"] = {k: m_.get(k) for k in ("rec", "target", "analysts", "pe", "fpe", "mcap", "short", "beta", "sector", "industry", "dr", "payout", "exdiv")}
    for r in rows:
        verdict(r, moods.get(r['mkt'], mood))

    # etap 3: komplet danych dla kandydatów do kupna (prognozy zysku, zmiany rekomendacji, data wyników, newsy) – bez nich ostry filtr nic nie przepuści
    try:
        pre_ok = lambda r: not r["etf"] and r["lv"] >= 2 and r["above50"] and r["above200"] and ((long_term(r, FUND.get(r["symbol"])) or {}).get("s") or 0) >= 65
        pick = sorted((r for r in rows if pre_ok(r)), key=lambda r: (-(r["lv"] >= 3 and bool(r["plan"])), -r["vscore"]))[:90]
        nx = [r["symbol"] for r in pick if time.time() - (FUND[r["symbol"]].get("x") or {}).get("ts", 0) > 20 * 3600][:70]
        nn_ = [r["symbol"] for r in pick if "news_n" not in r][:60]
        if elapsed() < 16:
            with ThreadPoolExecutor(8) as ex:
                for s, o in ex.map(deep, nx if alive else []):
                    merge_x(FUND[s], o)
                for s, items in ex.map(fetch_news, nn_):
                    NEWS[s] = {"ts": time.time(), "items": items}
        for r in pick:
            s = r["symbol"]
            if "news_n" not in r and s in NEWS:
                r["news_n"], r["news_sent"] = news_stats(NEWS[s]["items"])
            ed = days_to((FUND[s].get("x") or {}).get("ed"))
            if r.get("earnings_days") is None and ed is not None and 0 <= ed <= 10:
                r["earnings_days"] = int(ed)
            verdict(r, moods.get(r["mkt"], mood))
        print(f"Kandydaci: {len(pick)}, z kompletem prognoz i dat: {sum(1 for r in pick if (FUND[r['symbol']].get('x') or {}).get('ed'))}; dociągnięte newsy {len(nn_)}, {elapsed():.1f} min")
    except Exception as e:
        print("kandydaci:", type(e).__name__, e)

    try:
        save("kalendarz.json", dni_bez_sesji())
    except Exception as e:
        print("kalendarz:", type(e).__name__, e)

    # dane finansowe (sprawozdania, wskaźniki, ETF) – uzupełniane stopniowo, ~70 symboli na skan, odświeżane co 7 dni
    try:
        need = []
        keep = {r["symbol"] for r in rows}
        save("fundamentals.json", {"ts": time.time(), "d": {k: v for k, v in FUND.items() if k in keep}})
        for s_, it in news.items():
            NEWS[s_] = {"ts": time.time(), "items": it}
        save("news.json", {"ts": time.time(), "d": {k: v for k, v in NEWS.items() if k in keep and time.time() - v["ts"] < 7 * 86400}})
        print(f"Dane finansowe: {fstat['ok']} pobranych teraz, {len([k for k in FUND if k in keep])} łącznie; newsy w pamięci: {len(NEWS)}")
    except Exception as e:
        print("fundamentals:", e)

    for r in rows:
        m = (FUND.get(r["symbol"]) or {}).get("m") or {}
        if r["extra"] and m.get("qt"):
            r["etf"] = m["qt"] == "ETF"
            r["index"] = "ETF" if r["etf"] else r["index"]
        r["cur"] = (m.get("cur") if r["extra"] else None) or r["cur"]

    for r in rows:
        r["lt"] = None if r["etf"] else long_term(r, FUND.get(r["symbol"]))
        if r["lt"] and r["symbol"] in FUND:
            FUND[r["symbol"]]["lts"] = r["lt"]["s"]
        r["capu"] = cap_usd({**((FUND.get(r["symbol"]) or {}).get("m") or {})}, usd)
        r["strong"] = conviction(r, FUND.get(r["symbol"]), moods.get(r["mkt"], mood))
    keep = {r["symbol"] for r in rows}
    save("fundamentals.json", {"ts": time.time(), "d": {k: v for k, v in FUND.items() if k in keep}})   # ponownie: z oceną długoterminową
    save("skip.json", {k: round(v) for k, v in SKIP.items() if k in uni})

    # powiadomienia na końcu, gdy gotowe są oceny „mocnych okazji”
    KL = alerty.klucz()
    nt = {"configured": bool(KL or os.getenv("TELEGRAM_BOT_TOKEN")), "key": bool(KL), "state": False, "rules": 0, "msgs": 0, "sent": None}
    if os.getenv("OWNER_KLUCZ", "").strip() and not KL:
        print("OWNER_KLUCZ jest uszkodzony, skopiuj kod z aplikacji jeszcze raz")
    try:
        for i in range(3):   # bez pamięci poprzednich alertów te same wyszłyby drugi raz
            try:
                st0 = prev_json("notified.json")
                break
            except Exception:
                if i == 2:
                    raise
                time.sleep(3)
        rules = parse_rules(os.getenv("NOTIFY_RULES", ""))
        msgs, st1 = eval_rules(rules, {r["symbol"]: r for r in rows}, st0)
        if KL:
            S = alerty.prywatny_stan(KL)
            nt["state"] = S is not None
            mk = json.loads(Path("docs/makro.json").read_text(encoding="utf-8"))["e"] if Path("docs/makro.json").exists() else []
            m2, st1 = alerty.alerty(S or {}, rows, FUND, st1, KL[2].hex(), makro=mk)
            msgs += m2
        sent = alerty.wyslij(msgs, KL) if msgs else None
        if msgs and not sent:
            st1 = st0  # nie oznaczaj jako wysłane – spróbujemy przy następnym skanie
        save("notified.json", st1)
        nt.update(rules=len(rules), msgs=len(msgs), sent=sent)
    except Exception as e:
        print("powiadomienia:", type(e).__name__)   # bez treści: może zawierać token albo symbole z portfela

    # poprzedni wynik -> oznacz nowe rekomendacje kupna
    try:
        repo = os.getenv("GITHUB_REPOSITORY", "adrianknothe/owner").split("/")
        old = {x["symbol"]: x.get("lv") for x in requests.get(f"https://{repo[0]}.github.io/{repo[1]}/results.json", timeout=20).json()["results"]}
        for r in rows:
            r["new"] = bool(old) and r["lv"] >= 3 and (old.get(r["symbol"]) or 0) < 3
    except Exception:
        pass

    # historia 5-letnia dla głównych spółek i okazji
    big = [r["symbol"] for r in rows if r["index"] in CORE or r["n100"] or r["plan"] or r["symbol"] in news]
    for i in range(0, len(big), 50):
        if elapsed() > 17:
            break
        data = dl(big[i:i + 50], "5y")
        for s in big[i:i + 50]:
            try:
                write_hist(s, ohlc(data[s]))
            except Exception:
                pass

    # indeksy
    idx = []
    MARKETS = [("^GSPC", "S&P 500 (US500)", "idx"), ("^NDX", "NASDAQ-100 (US100)", "idx"), ("^IXIC", "NASDAQ Composite", "idx"), ("^DJI", "Dow Jones (US30)", "idx"), ("^RUT", "Russell 2000", "idx"),
               ("^GDAXI", "DAX (Niemcy)", "idx"), ("^FTSE", "FTSE 100 (UK)", "idx"), ("WIG20.WA", "WIG20 (Polska)", "idx"), ("^VIX", "VIX – zmienność", "idx"),
               ("GC=F", "Złoto", "com"), ("SI=F", "Srebro", "com"), ("CL=F", "Ropa WTI", "com"), ("BZ=F", "Ropa Brent", "com"), ("HG=F", "Miedź", "com"),
               ("EURPLN=X", "EUR/PLN", "fx"), ("USDPLN=X", "USD/PLN", "fx"), ("GBPPLN=X", "GBP/PLN", "fx"), ("EURUSD=X", "EUR/USD", "fx"),
               ("BTC-USD", "Bitcoin", "cry"), ("ETH-USD", "Ethereum", "cry"), ("^TNX", "Rentowność 10Y USA", "bond"), ("^FVX", "Rentowność 5Y USA", "bond"), ("^TYX", "Rentowność 30Y USA", "bond")]
    for s, name, cat in MARKETS:
        try:
            d = yf.download(s, period="5y", auto_adjust=True, progress=False)
            d.columns = d.columns.get_level_values(0)
            if s == PL_BENCH[0] and len(d) < 60:   # Yahoo bywa bez notowań indeksu – pokazujemy ETF na WIG20 i mówimy o tym w nazwie
                s, name = PL_BENCH[1], "WIG20 – ETF Beta (brak indeksu w Yahoo)"
                d = yf.download(s, period="5y", auto_adjust=True, progress=False)
                d.columns = d.columns.get_level_values(0)
            d = ohlc(d) if cat != "bond" else d.dropna(subset=["Close"])
            write_hist(s, d)
            d = indicators(d)
            r, p = d.iloc[-1], d.iloc[-2]
            idx.append({"symbol": s, "name": name, "cat": cat, "price": n(r.Close), "change_pct": n((r.Close / p.Close - 1) * 100),
                        "week_pct": n((r.Close / d.Close.iloc[-6] - 1) * 100), "month_pct": n((r.Close / d.Close.iloc[-22] - 1) * 100),
                        "ytd_pct": n((r.Close / d.Close[d.index.year == d.index[-1].year].iloc[0] - 1) * 100), "rsi": n(r.RSI, 1),
                        "above50": bool(r.Close > r.SMA50), "above200": bool(r.Close > r.SMA200), "spark": [n(x, 1) for x in d.Close.tail(60)]})
        except Exception as e:
            print("indeks", s, e)

    signals = archive(SIG0.get("signals", []), rows)
    ps_diag = None
    try:  # symulator portfela papierowego – po archiwum sygnałów, przed usunięciem świec z wierszy
        pcfg = paper.load_cfg()
        S = PAPER0 if PAPER0.get("v") else paper.new_state(pcfg, time.time())
        need = sorted({p["sym"] for p in S["positions"]} | {o["sym"] for o in S["pending"]} | {L["sym"] for L in S.get("live", [])[-60:]} | {"SPY"})
        S = paper.step(S, rows, fetch_bars(need), pcfg, time.time())
        save("paper.json", S)
        ps_diag = {"enabled": pcfg["enabled"], "positions": len(S["positions"]), "pending": len(S["pending"]), "closed": len(S["closed"]), "live": len(S.get("live", []))}
    except Exception as e:
        print("paper:", e)
        if PAPER0:   # w razie błędu zachowaj poprzedni stan (Pages podmienia całą stronę)
            save("paper.json", PAPER0)
    for r in rows:
        r.pop("bar", None)
        r.pop("capu", None)
    sstats = sig_stats(signals)
    save("signals.json", {"updated": time.time(), "cost_pct": COST * 100, "signals": signals, "stats": sstats, "strong": summarize([x for x in signals if x["setup"] == "Mocny"])})
    print("Skuteczność sygnałów:", json.dumps(clean(sstats), ensure_ascii=False))
    if ps_diag:
        print("Symulator:", json.dumps(clean({"equity": S.get("equity"), "stats": S.get("stats"), "live_stats": S.get("live_stats"), **ps_diag}), ensure_ascii=False))
    fng = jget("https://production.dataviz.cnn.io/index/fearandgreed/graphdata").get("fear_and_greed", {})
    top_reddit = [{"s": k, **v} for k, v in sorted(reddit.items(), key=lambda kv: kv[1]["rank"])[:12]]
    now_ = time.time()
    ex_syms = [s for s, m in uni.items() if m.get("extra")]
    have = {r["symbol"] for r in rows}
    cov = {"rows": len(rows), "fund": sum(1 for r in rows if r.get("fund")), "news": sum(1 for r in rows if r.get("news_n") is not None), "stale": stale[:30], "n_stale": len(stale),
           "miss": len(miss), "retry": n_retry, "extra_missing": [s for s in ex_syms if s not in have][:30], "dq": sum(1 for r in rows if r.get("dqs")),
           "fund_age_h": round(sum(now_ - (FUND.get(r["symbol"]) or {}).get("ts", now_) for r in rows if (FUND.get(r["symbol"]) or {}).get("ts")) / 3600 / max(1, sum(1 for r in rows if (FUND.get(r["symbol"]) or {}).get("ts"))))}
    out = {"updated_at": time.time(), "indices": idx, "market": market, "market_by": market_by, "fng": {"score": n(fng.get("score"), 0), "rating": fng.get("rating")} if fng else None,
           "market_news": market_news, "news": news, "reddit": top_reddit, "st_trending": st_trend, "scanned": len(all_syms), "fx": fx,
           "diag": {"universe": len(all_syms), "skipped_illiquid": len(all_syms) - len(syms), "attempted": attempted, "processed": len(rows), "skipped": attempted - len(rows), "cut": attempted < len(syms),
                    "news": len(news), "fund": len(FUND), "fund_try": fstat["try"], "fund_ok": fstat["ok"], "news_cached": len(NEWS), "reddit": len(reddit), "stocktwits": ST_FAIL[0] < 3 and bool(st_trend), "fng": bool(fng), "notify": nt, "paper": ps_diag, "fx": len(fx) > 1, "minutes": round(elapsed(), 1), "cov": cov, "news_src": news_src},
           "results": rows}
    save("results.json", out)
    brief = lambda r: {"symbol": r["symbol"], "name": r["name"], "sector": r.get("sector"), "cur": r.get("cur"), "price": r["price"], "change_pct": r["change_pct"], "yes": r["strong"]["yes"], "miss": r["strong"]["miss"],
                       "plan": {k: r["plan"].get(k) for k in ("state", "setup", "entry", "zlo", "zhi", "pull", "stop", "t1", "t2")} if r["plan"] else None}
    st = sorted((r for r in rows if r.get("strong")), key=lambda r: (-r["strong"]["ok"], -r["strong"]["p"], -r["vscore"]))
    save("top.json", {"updated": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime()), "market": market, "strong": [brief(r) for r in st if r["strong"]["ok"]][:15], "near": [brief(r) for r in st if not r["strong"]["ok"]][:12]})
    print("Mocne okazje:", len([r for r in st if r["strong"]["ok"]]), "z", len(st), "|", ", ".join(f"{r['symbol']} {r['strong']['p']}/{r['strong']['n']}" for r in st[:12]))
    for r in rows:   # dane publiczne własnych symboli – szybka kontrola poprawności w logu
        if r["extra"]:
            print("[symbol]", json.dumps(clean({**{k: r.get(k) for k in ("symbol", "etf", "price", "change_pct", "month_pct", "lv", "vscore", "conf", "compl", "above50", "above200", "sma50", "sma200", "mom_pct", "rs", "rsi", "atr_pct", "hi52_pct", "news_n", "news_sent", "sector", "dq")}, "mcq": (r.get("mcl") or {}).get("q"),
                  "lt": {k: (r["lt"] or {}).get(k) for k in ("s", "l", "a", "cov", "up", "p", "why", "fl")} if r.get("lt") else None, "m": {k: ((FUND.get(r["symbol"]) or {}).get("m") or {}).get(k) for k in ("revg", "fcf", "target", "fpe", "sector")}, "x": (FUND.get(r["symbol"]) or {}).get("x")}), ensure_ascii=False))
    print(f"OK: {len(rows)} spółek (z {len(syms)}), {sum(r['lv'] >= 3 for r in rows)} rekomendacji kupna, {elapsed():.1f} min")


if __name__ == "__main__":
    main()
