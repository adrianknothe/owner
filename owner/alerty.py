"""Alerty na Telegram i odczyt zaszyfrowanego portfela.
Repozytorium, logi i strona są publiczne, dlatego symbole z portfela nigdy nie trafiają do print() ani do plików strony."""
import base64, gzip, hashlib, json, os, time
from datetime import date, datetime
from zoneinfo import ZoneInfo

import requests

WAW, NY = ZoneInfo("Europe/Warsaw"), ZoneInfo("America/New_York")
MAKRO = {"fed": "decyzja Fed o stopach procentowych", "cpi": "inflacja CPI w USA", "jobs": "raport o rynku pracy w USA", "pce": "inflacja PCE i PKB w USA"}


def klucz(txt=None):
    """OWNER_KLUCZ (sekret GitHuba) = kod z aplikacji: token bota, czat i klucz szyfrujący. None, gdy go nie ma albo jest uszkodzony."""
    try:
        t = "".join((os.getenv("OWNER_KLUCZ", "") if txt is None else txt).split()).split("#p=")[-1].removeprefix("OW1.")
        dec = lambda s: base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))
        tok, chat, key = dec(t).decode().split("|")
        return (tok, chat, dec(key)) if ":" in tok and len(dec(key)) == 32 else None
    except Exception:
        return None


def odszyfruj(txt, key):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    raw = base64.b64decode(txt.split("OWNER1:", 1)[1].strip())
    return json.loads(gzip.decompress(AESGCM(key).decrypt(raw[:12], raw[12:], None)))


def prywatny_stan(kl):
    """Portfel, alerty i obserwowane z przypiętej wiadomości bota. Nie wypisuj treści wyjątków: zawierają adres z tokenem."""
    try:
        j = requests.post(f"https://api.telegram.org/bot{kl[0]}/getChat", data={"chat_id": kl[1]}, timeout=20).json()
        return odszyfruj(j["result"]["pinned_message"]["text"], kl[2])
    except Exception as e:
        print("stan z Telegrama:", type(e).__name__)
        return None


def pl(v, d=2):
    return f"{v:,.{d}f}".replace(",", " ").replace(".", ",").replace("-", "−")


def alerty(S, rows, fund, state, salt, now=None, makro=None):
    """Zwraca (wiadomości, nowy stan). Stan jest publiczny, więc zawiera tylko skróty z tajną solą."""
    now = now or time.time()
    H = lambda k: hashlib.sha256(f"owner:{salt}:{k}".encode()).hexdigest()[:16]
    st = {"fired": {k: v for k, v in (state.get("fired") or {}).items() if now - v < 35 * 86400}, "lv": dict(state.get("lv") or {})}
    by, msgs, today = {r["symbol"]: r for r in rows}, [], datetime.fromtimestamp(now, WAW).strftime("%Y-%m-%d")
    own = list(dict.fromkeys(S.get("own") or []))

    def once(key, msg):
        if H(key) not in st["fired"]:
            st["fired"][H(key)] = round(now)
            msgs.append(msg)

    for y in own:
        x = by.get(y)
        if not x or x.get("price") is None:
            continue
        cu, ch, atr = x.get("cur") or "USD", x.get("change_pct") or 0, x.get("atr_pct") or 2
        if (x.get("bar") or [""])[0] == today and abs(ch) >= min(8, max(4, 2 * atr)):   # 4–8% zależnie od zmienności spółki
            once(f"ruch:{y}:{today}:{ch > 0}", f"{'📈' if ch > 0 else '📉'} {y} {'+' if ch > 0 else ''}{pl(ch, 1)}% dziś, kurs {pl(x['price'])} {cu}. Zwykły dzienny ruch to ok. {pl(atr, 1)}%.")
        a, k = x.get("above200"), H("sma:" + y)
        if a is not None:
            if st["lv"].get(k) not in (None, int(a)):
                once(f"sma:{y}:{today}", f"{'🟢' if a else '🟠'} {y} {'wraca powyżej' if a else 'spada poniżej'} średniej z 200 sesji ({pl(x.get('sma200') or 0)} {cu}). {'Trend długoterminowy się poprawia.' if a else 'Sprawdź, czy powód zakupu jest nadal aktualny.'}")
            st["lv"][k] = int(a)
        k = H("ocena:" + y)
        if x.get("lv") is not None:
            if st["lv"].get(k) is not None and x["lv"] <= 1 < st["lv"][k]:
                once(f"ocena:{y}:{today}", f"🟠 {y}: ocena krótkoterminowa spadła do „{'Sprzedaj' if x['lv'] == 0 else 'Unikaj'}”. Zanim coś zrobisz, sprawdź plan działania w zakładce Portfel.")
            st["lv"][k] = x["lv"]
        ed = str(((fund.get(y) or {}).get("x") or {}).get("ed") or "")[:10]
        try:
            left = (date.fromisoformat(ed) - date.fromisoformat(today)).days
        except ValueError:
            left = None
        if left is not None and 0 <= left <= 2:
            once(f"wyniki:{y}:{ed}", f"📅 {y} podaje wyniki {['dziś', 'jutro', 'pojutrze'][left]}. Możliwa duża luka cenowa, a stop-loss przed nią nie chroni.")
    for a in S.get("al") or []:
        x = by.get(a.get("sym"))
        if not x or x.get("price") is None or a.get("fired") or not isinstance(a.get("price"), (int, float)):
            continue
        up = a.get("kind") == "above"
        if x["price"] >= a["price"] if up else x["price"] <= a["price"]:
            once(f"cena:{a.get('id')}:{a['sym']}:{up}:{a['price']}", f"🔔 {a['sym']} {'powyżej' if up else 'poniżej'} {pl(a['price'])}. Kurs: {pl(x['price'])} {x.get('cur') or 'USD'}.")
    for x in rows:
        p = x.get("plan")
        if not ((x.get("strong") or {}).get("ok") and p):
            continue
        wait = p.get("state") == "czekaj" and p.get("alt")
        w = p["alt"] if wait else p
        gdzie = f"poczekaj na ok. {pl(p['pull'])}" if wait else f"strefa wejścia {pl(p['zlo'])}–{pl(p['zhi'])}"
        once(f"okazja:{x['symbol']}:{today[:7]}", f"⭐ Mocna okazja: {x['symbol']} ({x.get('name') or ''}), {x['strong']['p']} z {x['strong']['n']} warunków. Kurs {pl(x['price'])} {x.get('cur') or 'USD'}, {gdzie}, stop {pl(w['stop'])}, cel {pl(w['t1'])}.{' Masz ją już w portfelu.' if x['symbol'] in own else ''}")
    for m in makro or []:
        ts = datetime.fromisoformat(f"{m['d']}T{m['t']}").replace(tzinfo=NY).astimezone(WAW)
        if ts.strftime("%Y-%m-%d") == today and now < ts.timestamp() and m["k"] in MAKRO:
            once(f"makro:{m['d']}:{m['k']}", f"📅 Dziś o {ts:%H:%M} {MAKRO[m['k']]}. Rynek może się wtedy mocno wahać.")
    return msgs, st


def wyslij(msgs, kl=None):
    """None = nie skonfigurowano, True/False = wynik wysyłki."""
    tok, chat = kl[:2] if kl else (os.getenv("TELEGRAM_BOT_TOKEN"), os.getenv("TELEGRAM_CHAT_ID"))
    if not (tok and chat):
        return None
    parts = [""]
    for m in msgs:   # limit Telegrama to 4096 znaków na wiadomość
        if len(parts[-1]) + len(m) > 3500 and parts[-1]:
            parts.append("")
        parts[-1] += ("\n\n" if parts[-1] else "") + m[:3000]
    repo = os.getenv("GITHUB_REPOSITORY", "adrianknothe/owner").split("/")
    parts[-1] += f"\n\nhttps://{repo[0]}.github.io/{repo[1]}/\nKursy opóźnione ok. 15 min. To nie jest porada inwestycyjna."
    try:
        return all(requests.post(f"https://api.telegram.org/bot{tok}/sendMessage", json={"chat_id": chat, "text": t, "link_preview_options": {"is_disabled": True}}, timeout=20).status_code == 200 for t in parts)
    except Exception:
        return False
