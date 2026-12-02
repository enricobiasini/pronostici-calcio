"""Quote di mercato dei bookmaker da football-data.co.uk (dati liberi pensati per l'analisi delle scommesse).

- Storico stagione corrente e precedente (quote pre-partita 1X2 e Over/Under 2.5) per la verifica.
- fixtures.csv: quote delle partite dei prossimi giorni (aggiornato dal sito 1-2 volte a settimana).
Coperti i campionati; Champions ed Europa League no.
I nomi delle squadre sono diversi da ESPN: l'abbinamento si impara dalle partite già giocate
(stessa lega, stessa data, stesso risultato).
"""
from __future__ import annotations

import csv
import io
import json
import time
import urllib.request
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone

import config

DIVISIONI = {"ita.1": "I1", "ita.2": "I2", "eng.1": "E0", "esp.1": "SP1", "ger.1": "D1", "fra.1": "F1"}
COMP_DI = {v: k for k, v in DIVISIONI.items()}
URL_STAGIONE = "https://www.football-data.co.uk/mmz4281/{codice}/{div}.csv"
URL_PROSSIME = "https://www.football-data.co.uk/fixtures.csv"
CARTELLA = config.CACHE_DIR / "quote"


def _codice_stagione(d: date) -> str:
    inizio = d.year if d.month >= 7 else d.year - 1
    return f"{inizio % 100:02d}{(inizio + 1) % 100:02d}"


def _scarica(url: str, file) -> None:
    ultimo = None
    for i in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": config.USER_AGENT})
            with urllib.request.urlopen(req, timeout=30) as r:
                dati = r.read()
            tmp = file.with_suffix(".tmp")
            tmp.write_bytes(dati)
            tmp.replace(file)
            return
        except Exception as e:
            ultimo = e
            time.sleep(2 * (i + 1))
    raise RuntimeError(f"download quote fallito: {url} ({ultimo})")


def aggiorna(log=print) -> None:
    """Scarica le quote: stagione precedente una volta sola, stagione corrente al massimo
    ogni 12 ore, prossime partite a ogni aggiornamento."""
    CARTELLA.mkdir(parents=True, exist_ok=True)
    oggi = datetime.now(timezone.utc).date()
    attuale = _codice_stagione(oggi)
    precedente = _codice_stagione(oggi - timedelta(days=365))
    errori = 0
    for div in DIVISIONI.values():
        for codice, max_ore in ((precedente, None), (attuale, 12)):
            f = CARTELLA / f"{div}_{codice}.csv"
            if f.exists() and (max_ore is None or time.time() - f.stat().st_mtime < max_ore * 3600):
                continue
            try:
                _scarica(URL_STAGIONE.format(codice=codice, div=div), f)
            except Exception as e:
                errori += 1
                log(f"Attenzione: {e}")
    try:
        _scarica(URL_PROSSIME, CARTELLA / "fixtures.csv")
    except Exception as e:
        errori += 1
        log(f"Attenzione: {e}")
    if not errori:
        log("Quote di mercato aggiornate (football-data.co.uk).")


def _num(v):
    try:
        x = float(v)
        return x if x > 1.0 else None
    except (TypeError, ValueError):
        return None


def _riga(r: dict) -> dict | None:
    div = r.get("Div")
    if div not in COMP_DI or not r.get("HomeTeam"):
        return None
    try:
        g, m, a = r["Date"].split("/")
        d = date(int(a) + (2000 if len(a) == 2 else 0), int(m), int(g))
    except (KeyError, ValueError):
        return None
    q = {
        "media": [_num(r.get("AvgH")), _num(r.get("AvgD")), _num(r.get("AvgA")), _num(r.get("Avg>2.5")), _num(r.get("Avg<2.5"))],
        "max": [_num(r.get("MaxH")), _num(r.get("MaxD")), _num(r.get("MaxA")), _num(r.get("Max>2.5")), _num(r.get("Max<2.5"))],
        "bet365": [_num(r.get("B365H")), _num(r.get("B365D")), _num(r.get("B365A")), _num(r.get("B365>2.5")), _num(r.get("B365<2.5"))],
        "betfair": [_num(r.get("BFEH")), _num(r.get("BFED")), _num(r.get("BFEA")), _num(r.get("BFE>2.5")), _num(r.get("BFE<2.5"))],
    }
    if not all(q["media"][:3]):
        return None
    gc, go = r.get("FTHG"), r.get("FTAG")
    return {"comp": COMP_DI[div], "data": d, "casa": r["HomeTeam"].strip(), "ospite": r["AwayTeam"].strip(),
            "gc": int(gc) if gc not in (None, "") else None, "go": int(go) if go not in (None, "") else None, "q": q}


def carica_righe() -> list[dict]:
    righe = []
    if not CARTELLA.exists():
        return righe
    for f in sorted(CARTELLA.glob("*.csv")):
        try:
            testo = f.read_text(encoding="utf-8-sig", errors="replace")
        except OSError:
            continue
        for r in csv.DictReader(io.StringIO(testo)):
            x = _riga(r)
            if x:
                x["prossima"] = f.name == "fixtures.csv"
                righe.append(x)
    return righe


def _data_espn(p: dict) -> date:
    return datetime.fromisoformat(p["data"].replace("Z", "+00:00")).date()


def mappa_squadre(partite: list[dict], righe: list[dict]) -> dict:
    """{(comp, nome football-data): id squadra ESPN} imparato dalle partite giocate."""
    indice = defaultdict(list)
    for p in partite:
        if p["comp"] in DIVISIONI and p["stato"] == "finita" and p.get("gol_casa") is not None:
            indice[(p["comp"], int(p["gol_casa"]), int(p["gol_ospite"]))].append(p)
    voti = defaultdict(Counter)
    for r in righe:
        if r["gc"] is None:
            continue
        cand = [p for p in indice.get((r["comp"], r["gc"], r["go"]), []) if abs((_data_espn(p) - r["data"]).days) <= 1]
        if len(cand) == 1:
            voti[(r["comp"], r["casa"])][cand[0]["casa"]["id"]] += 1
            voti[(r["comp"], r["ospite"])][cand[0]["ospite"]["id"]] += 1
    return {k: c.most_common(1)[0][0] for k, c in voti.items()}


def _probabilita(q: list) -> dict:
    """Probabilità implicite (margine del bookmaker tolto in proporzione)."""
    out = {}
    if all(q[:3]):
        inv = [1 / x for x in q[:3]]
        s = sum(inv)
        out["1X2"] = [round(v / s, 4) for v in inv]
        out["margine_1x2"] = round(s - 1, 4)
    if q[3] and q[4]:
        o, u = 1 / q[3], 1 / q[4]
        out["over25"] = round(o / (o + u), 4)
    return out


def abbina(partite: list[dict], righe: list[dict] | None = None) -> dict:
    """{chiave partita ESPN 'comp:id': quote e probabilità di mercato} per partite giocate e prossime."""
    righe = carica_righe() if righe is None else righe
    mappa = mappa_squadre(partite, righe)
    per_squadre = defaultdict(list)
    for p in partite:
        if p["comp"] in DIVISIONI:
            per_squadre[(p["comp"], p["casa"]["id"], p["ospite"]["id"])].append(p)
    out = {}
    for r in righe:
        hc, ac = mappa.get((r["comp"], r["casa"])), mappa.get((r["comp"], r["ospite"]))
        if not hc or not ac:
            continue
        for p in per_squadre.get((r["comp"], hc, ac), []):
            if abs((_data_espn(p) - r["data"]).days) <= 1:
                chiave = p["comp"] + ":" + p["id"]
                # per le prossime partite vale l'ultima rilevazione (fixtures.csv)
                if chiave not in out or r["prossima"]:
                    out[chiave] = {**r["q"], "prob": _probabilita(r["q"]["media"])}
    return out


if __name__ == "__main__":
    import raccolta
    aggiorna()
    ps = raccolta.carica_partite()
    righe = carica_righe()
    m = mappa_squadre(ps, righe)
    q = abbina(ps, righe)
    nomi = {p["casa"]["id"]: p["casa"]["nome"] for p in ps}
    print(f"righe quote: {len(righe)}, squadre abbinate: {len(m)}, partite ESPN con quote: {len(q)}")
    non = sorted({(r['comp'], r['casa']) for r in righe if (r['comp'], r['casa']) not in m})
    print("nomi non abbinati:", non[:20])
    for (comp, nome), tid in sorted(m.items())[:12]:
        print(f"  {comp} {nome:20s} -> {nomi.get(tid)}")
    prossime = [p for p in ps if p["comp"] in DIVISIONI and p["stato"] == "programmata" and (p["comp"] + ":" + p["id"]) in q]
    print("prossime con quote:", len(prossime))
    for p in prossime[:5]:
        print("  ", p["data"][:10], p["casa"]["nome"], "-", p["ospite"]["nome"], q[p["comp"] + ":" + p["id"]]["prob"])
    print(json.dumps({"tot_finite": sum(1 for p in ps if p['comp'] in DIVISIONI and p['stato'] == 'finita'),
                      "finite_con_quote": sum(1 for p in ps if p['comp'] in DIVISIONI and p['stato'] == 'finita' and (p['comp'] + ':' + p['id']) in q)}))
