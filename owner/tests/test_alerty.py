import base64, gzip, json, os, pathlib, sys
from datetime import datetime
from zoneinfo import ZoneInfo
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import alerty as A
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

key = bytes(range(32)); tok = "123456789:" + "A" * 35
b = lambda x: base64.urlsafe_b64encode(x).decode().rstrip("=")
code = "OW1." + b(f"{tok}|777|{b(key)}".encode())
assert A.klucz(code) == (tok, "777", key) and A.klucz("https://x/#p=" + code + "\n") == (tok, "777", key)
assert A.klucz("") is None and A.klucz("OW1.abc") is None and A.klucz(code[:-9]) is None
iv = b"0" * 12
msg = "Owner: opis\nOWNER1:" + base64.b64encode(iv + AESGCM(key).encrypt(iv, gzip.compress(json.dumps({"own": ["NVDA"]}).encode()), None)).decode()
assert A.odszyfruj(msg, key) == {"own": ["NVDA"]}

assert A.odszyfruj("OWNER1:C7/IOcJZFe4BMeXb86gEIASWeEjfnvCfP6wWSJSFkLge/bK8mIXqu9YJpYsXzxsXrYlufigMW+h1MEgoee4ymRjpqGpNjg==", key) == {"own": ["NVDA"], "u": 5}   # szyfrogram z przeglądarki (tests/test_telegram.js wzor)

W = ZoneInfo("Europe/Warsaw")
now = datetime(2027, 1, 13, 10, 0, tzinfo=W).timestamp()
row = lambda s, **k: {"symbol": s, "name": s, "price": 100.0, "cur": "USD", "bar": ["2027-01-13", 1, 1, 1, 1, 1], "change_pct": 0.5, "atr_pct": 2.0, "above200": True, "sma200": 90.0, "lv": 2, **k}
S = {"own": ["NVDA", "TSM"], "al": [{"id": 1, "sym": "AMD", "kind": "above", "price": 90}, {"id": 2, "sym": "AMD", "kind": "below", "price": 50}, {"id": 3, "sym": "AMD", "kind": "above", "price": 80, "fired": 5}]}
fund = {"TSM": {"x": {"ed": "2027-01-14"}}, "NVDA": {"x": {"ed": "nan"}}}
mk = [{"d": "2027-01-13", "t": "08:30", "k": "cpi"}, {"d": "2027-01-14", "t": "08:30", "k": "cpi"}]
m, st = A.alerty(S, [row("NVDA"), row("TSM"), row("AMD")], fund, {}, "sol", now, mk)
assert len(m) == 3 and "TSM podaje wyniki jutro" in m[0] and "AMD powyżej 90,00" in m[1] and "14:30 inflacja CPI" in m[2], m
m, st = A.alerty(S, [row("NVDA"), row("TSM"), row("AMD")], fund, st, "sol", now + 1800, mk)
assert m == []                                                                    # każdy alert tylko raz
R = [row("NVDA", change_pct=-6.2, above200=False, lv=1), row("TSM", change_pct=9, bar=["2027-01-12", 1, 1, 1, 1, 1]), row("AMD"), row("INNA", change_pct=20)]
m, st2 = A.alerty(S, R, fund, st, "sol", now + 3600, mk)
assert len(m) == 3 and "−6,2%" in m[0] and "poniżej średniej z 200" in m[1] and "Unikaj" in m[2], m   # stara świeca i obca spółka bez alertu
assert A.alerty(S, R, fund, st2, "sol", now + 5400, mk)[0] == []
p = {"state": "czekaj", "pull": 95.0, "alt": {"stop": 90.0, "t1": 105.0}, "zlo": 1, "zhi": 2, "stop": 3, "t1": 4}
m, st3 = A.alerty({}, [row("OK", plan=p, strong={"ok": True, "p": 9, "n": 9}), row("NIE", plan=p, strong={"ok": False, "p": 8, "n": 9})], {}, st2, "sol", now)
assert len(m) == 1 and "poczekaj na ok. 95,00, stop 90,00, cel 105,00" in m[0], m
assert st3["lv"] == st2["lv"]                                                     # nieodczytany portfel nie kasuje pamięci
pub = json.dumps(st3)
assert not any(s in pub for s in ("NVDA", "TSM", "AMD", "OK")) and A.alerty(S, R, fund, {}, "inna", now)[1]["lv"].keys().isdisjoint(st3["lv"])

sent = []
class Rsp:
    status_code = 200
A.requests.post = lambda u, **k: (sent.append(k["json"]["text"]), Rsp())[1]
assert A.wyslij(["x" * 1500] * 5, (tok, "777", key)) is True and len(sent) == 3 and all(len(t) <= 4096 for t in sent)
for v in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"):
    os.environ.pop(v, None)
assert A.wyslij(["x"]) is None
print("ok alerty")
