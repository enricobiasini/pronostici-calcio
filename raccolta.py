"""Scarica calendario e statistiche delle partite da ESPN (dati pubblici).

Per ogni competizione e mese salva un file compatto in data/cache/<slug>/<AAAAMM>.json.
I mesi chiusi da più di 4 giorni non vengono più riscaricati.
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone

import config

BASE_URL = "https://site.api.espn.com/apis/site/v2/sports/soccer"

STATI_FINALI_NORMALI = {"STATUS_FULL_TIME", "STATUS_FINAL"}
STATI_RINVIATI = {"STATUS_POSTPONED", "STATUS_DELAYED", "STATUS_SUSPENDED"}
STATI_ANNULLATI = {"STATUS_CANCELED", "STATUS_ABANDONED", "STATUS_FORFEIT"}


def _get_json(url: str, tentativi: int = 3):
    ultimo_errore = None
    for i in range(tentativi):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": config.USER_AGENT})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code in (400, 404):
                return None  # competizione/mese non disponibile
            ultimo_errore = e
        except Exception as e:  # rete instabile: riprova
            ultimo_errore = e
        time.sleep(1.5 * (i + 1))
    raise RuntimeError(f"Download fallito: {url} ({ultimo_errore})")


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _stato(tipo: dict) -> str:
    nome = tipo.get("name", "")
    if nome in STATI_RINVIATI:
        return "rinviata"
    if nome in STATI_ANNULLATI:
        return "annullata"
    if tipo.get("completed"):
        return "finita"
    if tipo.get("state") == "in":
        return "in_corso"
    return "programmata"


def parse_evento(e: dict, slug: str) -> dict | None:
    try:
        comp = e["competitions"][0]
        tipo = e["status"]["type"]
        squadre = {c["homeAway"]: c for c in comp["competitors"]}
        casa, ospite = squadre["home"], squadre["away"]
    except (KeyError, IndexError):
        return None

    def info_squadra(c):
        t = c["team"]
        return {
            "id": str(t["id"]),
            "nome": t.get("displayName") or t.get("name"),
            "corto": t.get("shortDisplayName") or t.get("displayName"),
            "sigla": t.get("abbreviation", ""),
            "logo": t.get("logo", ""),
        }

    rec = {
        "id": str(e["id"]),
        "comp": slug,
        "data": e["date"],
        "stato": _stato(tipo),
        "tempi_suppl": tipo.get("name") not in STATI_FINALI_NORMALI if tipo.get("completed") else False,
        "neutro": bool(comp.get("neutralSite")),
        "casa": info_squadra(casa),
        "ospite": info_squadra(ospite),
    }

    if rec["stato"] in ("finita", "in_corso"):
        rec["gol_casa"] = _num(casa.get("score"))
        rec["gol_ospite"] = _num(ospite.get("score"))

    if rec["stato"] == "finita":
        def stats(c):
            s = {x["name"]: _num(x.get("displayValue")) for x in c.get("statistics", [])}
            return {
                "tiri": s.get("totalShots"),
                "tiri_porta": s.get("shotsOnTarget"),
                "corner": s.get("wonCorners"),
                "falli": s.get("foulsCommitted"),
                "possesso": s.get("possessionPct"),
            }

        sc, so = stats(casa), stats(ospite)

        # Cartellini dagli eventi della partita
        dettagli = comp.get("details", []) or []
        gol_tot = (rec["gol_casa"] or 0) + (rec["gol_ospite"] or 0)
        if dettagli or gol_tot == 0:
            cart = {"home": 0, "away": 0}
            id_lato = {str(casa["team"]["id"]): "home", str(ospite["team"]["id"]): "away"}
            for d in dettagli:
                if d.get("yellowCard") or d.get("redCard"):
                    lato = id_lato.get(str(d.get("team", {}).get("id")))
                    if lato:
                        cart[lato] += 1
            # 0-0 senza eventi: dato incerto, lo scartiamo
            if not dettagli and gol_tot == 0:
                cart = None
        else:
            cart = None  # eventi mancanti per questa partita
        sc["cartellini"] = cart["home"] if cart else None
        so["cartellini"] = cart["away"] if cart else None

        # Parate = tiri in porta subiti - gol subiti
        if so.get("tiri_porta") is not None and rec["gol_ospite"] is not None:
            sc["parate"] = max(0.0, so["tiri_porta"] - rec["gol_ospite"])
        else:
            sc["parate"] = None
        if sc.get("tiri_porta") is not None and rec["gol_casa"] is not None:
            so["parate"] = max(0.0, sc["tiri_porta"] - rec["gol_casa"])
        else:
            so["parate"] = None

        sc["gol"], so["gol"] = rec["gol_casa"], rec["gol_ospite"]
        rec["stat_casa"], rec["stat_ospite"] = sc, so

    return rec


def _mesi(da: tuple[int, int], a: tuple[int, int]):
    y, m = da
    while (y, m) <= a:
        yield y, m
        m += 1
        if m == 13:
            y, m = y + 1, 1


def _mese_chiuso(y: int, m: int, oggi: date) -> bool:
    fine = date(y + (m == 12), m % 12 + 1, 1)
    return oggi >= fine + timedelta(days=4)


def _scarica_mese(slug: str, y: int, m: int, oggi: date, forza: bool) -> tuple[str, int, bool]:
    cartella = config.CACHE_DIR / slug
    cartella.mkdir(parents=True, exist_ok=True)
    file = cartella / f"{y}{m:02d}.json"
    chiuso = _mese_chiuso(y, m, oggi)
    if file.exists() and chiuso and not forza:
        try:
            meta = json.loads(file.read_text(encoding="utf-8"))
            if meta.get("chiuso"):
                return slug, len(meta["partite"]), False
        except Exception:
            pass
    dati = _get_json(f"{BASE_URL}/{slug}/scoreboard?dates={y}{m:02d}&limit=400")
    partite = []
    if dati:
        for e in dati.get("events", []):
            r = parse_evento(e, slug)
            if r:
                partite.append(r)
    file.write_text(json.dumps({"chiuso": chiuso, "partite": partite}, ensure_ascii=False), encoding="utf-8")
    return slug, len(partite), True


def aggiorna_cache(log=print, forza: bool = False) -> None:
    oggi = datetime.now(timezone.utc).date()
    fine = (oggi.year + (oggi.month == 12), oggi.month % 12 + 1)
    slugs = list(config.COMPETIZIONI) + config.SOLO_DATI
    lavori = [(s, y, m) for s in slugs for (y, m) in _mesi(config.MESE_INIZIO, fine)]
    log(f"Controllo {len(lavori)} blocchi (competizione x mese)...")
    scaricati = 0
    errori = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        futuri = [pool.submit(_scarica_mese, s, y, m, oggi, forza) for (s, y, m) in lavori]
        for f in futuri:
            try:
                _, _, nuovo = f.result()
                scaricati += nuovo
            except Exception as e:
                errori.append(str(e))
    log(f"Scaricati {scaricati} blocchi nuovi/aggiornati.")
    if errori:
        log(f"Attenzione: {len(errori)} download falliti (es. {errori[0]})")
        if len(errori) > len(lavori) // 3:
            raise RuntimeError("Troppi download falliti: controlla la connessione.")


FILE_ARBITRI = "arbitri.json"
URL_ARBITRI = "https://sports.core.api.espn.com/v2/sports/soccer/leagues/{comp}/events/{id}/competitions/{id}/officials"


def _leggi_arbitri() -> dict:
    try:
        return json.loads((config.CACHE_DIR / FILE_ARBITRI).read_text(encoding="utf-8"))
    except Exception:
        return {}


def _arbitro_partita(p: dict) -> tuple[str, str | None]:
    dati = _get_json(URL_ARBITRI.format(comp=p["comp"], id=p["id"]))
    nome = None
    if dati:
        voci = sorted(dati.get("items", []), key=lambda x: x.get("order", 99))
        if voci:
            nome = voci[0].get("displayName") or voci[0].get("fullName")
    return p["comp"] + ":" + p["id"], nome


def aggiorna_arbitri(partite: list[dict], log=print) -> None:
    """Scarica l'arbitro (direttore di gara) delle partite delle competizioni principali.
    Partite finite: una volta sola (riprovando per qualche giorno se il dato manca).
    Partite dei prossimi 4 giorni: a ogni aggiornamento, finché l'arbitro non compare."""
    cache = _leggi_arbitri()
    ora = datetime.now(timezone.utc)
    da_fare = []
    for p in partite:
        if p["comp"] not in config.COMPETIZIONI or p["stato"] in ("annullata", "rinviata"):
            continue
        chiave = p["comp"] + ":" + p["id"]
        voce = cache.get(chiave)
        if voce and voce.get("a"):
            continue
        data = datetime.fromisoformat(p["data"].replace("Z", "+00:00"))
        giorni = (ora - data).total_seconds() / 86400
        if p["stato"] == "finita":
            if voce is None or giorni < 10:
                da_fare.append(p)
        elif -4 <= giorni <= 0.2:
            da_fare.append(p)
    if not da_fare:
        return
    log(f"Controllo l'arbitro di {len(da_fare)} partite...")
    trovati = 0
    with ThreadPoolExecutor(max_workers=6) as pool:
        for chiave, nome in pool.map(lambda p: _arbitro_partita(p), da_fare):
            cache[chiave] = {"a": nome, "t": ora.isoformat()}
            trovati += nome is not None
    config.CACHE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = config.CACHE_DIR / (FILE_ARBITRI + ".tmp")
    tmp.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    tmp.replace(config.CACHE_DIR / FILE_ARBITRI)
    log(f"Arbitri trovati: {trovati} su {len(da_fare)}.")


FILE_PARATE = "parate.json"
URL_STAT_SQUADRA = ("https://sports.core.api.espn.com/v2/sports/soccer/leagues/{comp}/events/{id}"
                    "/competitions/{id}/competitors/{team}/statistics")


def _leggi_parate() -> dict:
    try:
        return json.loads((config.CACHE_DIR / FILE_PARATE).read_text(encoding="utf-8"))
    except Exception:
        return {}


def _parate_squadra(p: dict, team: str) -> float | None:
    dati = _get_json(URL_STAT_SQUADRA.format(comp=p["comp"], id=p["id"], team=team))
    if not dati:
        return None
    for cat in dati.get("splits", {}).get("categories", []):
        if cat.get("name") == "goalKeeping":
            for s in cat.get("stats", []):
                if s.get("name") == "saves" and s.get("value") is not None:
                    return float(s["value"])
    return None


def _parate_partita(p: dict):
    return p["comp"] + ":" + p["id"], _parate_squadra(p, p["casa"]["id"]), _parate_squadra(p, p["ospite"]["id"])


def aggiorna_parate(partite: list[dict], log=print) -> None:
    """Parate ufficiali del portiere (non "tiri in porta - gol": esclude i salvataggi sulla linea
    dei difensori e tiene conto degli autogol) per le partite delle competizioni principali."""
    cache = _leggi_parate()
    ora = datetime.now(timezone.utc)
    da_fare = []
    for p in partite:
        if p["comp"] not in config.COMPETIZIONI or p["stato"] != "finita":
            continue
        voce = cache.get(p["comp"] + ":" + p["id"])
        if voce and voce.get("c") is not None and voce.get("o") is not None:
            continue
        giorni = (ora - datetime.fromisoformat(p["data"].replace("Z", "+00:00"))).total_seconds() / 86400
        if voce is None or giorni < 5:  # se il dato manca, riprova per qualche giorno
            da_fare.append(p)
    if not da_fare:
        return
    log(f"Scarico le parate ufficiali di {len(da_fare)} partite...")
    trovate = 0
    with ThreadPoolExecutor(max_workers=6) as pool:
        for chiave, c, o in pool.map(_parate_partita, da_fare):
            cache[chiave] = {"c": c, "o": o, "t": ora.isoformat()}
            trovate += c is not None and o is not None
    config.CACHE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = config.CACHE_DIR / (FILE_PARATE + ".tmp")
    tmp.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    tmp.replace(config.CACHE_DIR / FILE_PARATE)
    log(f"Parate ufficiali trovate: {trovate} su {len(da_fare)}.")


def carica_partite() -> list[dict]:
    """Restituisce tutte le partite in cache, senza duplicati, ordinate per data (con l'arbitro, se noto)."""
    viste: dict[str, dict] = {}
    for cartella in sorted(config.CACHE_DIR.glob("*")):
        if not cartella.is_dir():
            continue
        for file in sorted(cartella.glob("*.json")):
            try:
                for p in json.loads(file.read_text(encoding="utf-8"))["partite"]:
                    viste[p["comp"] + ":" + p["id"]] = p
            except Exception:
                continue
    for chiave, voce in _leggi_arbitri().items():
        if chiave in viste and voce.get("a"):
            viste[chiave]["arbitro"] = voce["a"]
    # parate ufficiali al posto della stima "tiri in porta subiti - gol subiti"
    for chiave, voce in _leggi_parate().items():
        p = viste.get(chiave)
        if p and "stat_casa" in p and voce.get("c") is not None and voce.get("o") is not None:
            p["stat_casa"]["parate"] = voce["c"]
            p["stat_ospite"]["parate"] = voce["o"]
            p["parate_ufficiali"] = True
    return sorted(viste.values(), key=lambda p: p["data"])


if __name__ == "__main__":
    t0 = time.time()
    aggiorna_cache()
    aggiorna_arbitri(carica_partite())
    aggiorna_parate(carica_partite())
    ps = carica_partite()
    print(f"Partite totali: {len(ps)}, con arbitro: {sum('arbitro' in p for p in ps)}, "
          f"con parate ufficiali: {sum(bool(p.get('parate_ufficiali')) for p in ps)} in {time.time() - t0:.1f}s")
