"""Scarica i dati, stima il modello e scrive data/pronostici.json e data/affidabilita.json."""
from __future__ import annotations

import json
import sys
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone

import config
import modello
import quote_mercato
import raccolta
from modello import parse_data

SOGLIE_QUOTA = [1.0, 1.3, 1.5, 1.7, 2.0]
GRUPPI_ORDINE = ["Esito", "Gol", "Combo"] + [c["nome"] for k, c in config.STATISTICHE.items() if k != "gol"]


def gruppo_di(chiave: str) -> str:
    t = chiave.split(":")[0]
    if t in ("1X2", "DC"):
        return "Esito"
    if t == "CB":
        return "Combo"
    if t == "S":
        return config.STATISTICHE[chiave.split(":")[1]]["nome"]
    return "Gol"


def _medie(lista) -> dict:
    medie = {}
    for s in config.STATISTICHE:
        vals = [(x[4].get(s), x[5].get(s)) for x in lista[:10] if x[4].get(s) is not None and x[5].get(s) is not None]
        if vals:
            medie[s] = [round(sum(v[0] for v in vals) / len(vals), 2), round(sum(v[1] for v in vals) / len(vals), 2), len(vals)]
    return medie


def _info_arbitri(M: modello.Modello) -> dict:
    """Statistiche di ogni arbitro presente nei dati e suo effetto stimato dal modello."""
    raccolti = defaultdict(lambda: {"n": 0, "cart": 0.0, "n_cart": 0, "falli": 0.0, "n_falli": 0, "comp": set(), "ultima": ""})
    for p in M.giocate:
        a = p.get("arbitro")
        if not a:
            continue
        r = raccolti[a]
        r["n"] += 1
        r["comp"].add(p["comp"])
        r["ultima"] = max(r["ultima"], p["data"][:10])
        sc, so = p["stat_casa"], p["stat_ospite"]
        if sc.get("cartellini") is not None and so.get("cartellini") is not None:
            r["cart"] += sc["cartellini"] + so["cartellini"]
            r["n_cart"] += 1
        if sc.get("falli") is not None and so.get("falli") is not None:
            r["falli"] += sc["falli"] + so["falli"]
            r["n_falli"] += 1
    out = {}
    for a, r in raccolti.items():
        fattori = {s: round(P.arbitro[a], 3) for s, P in M.par.items() if a in P.arbitro}
        out[a] = {
            "n": r["n"],
            "comp": sorted(r["comp"]),
            "ultima": r["ultima"],
            "cart": round(r["cart"] / r["n_cart"], 2) if r["n_cart"] else None,
            "falli": round(r["falli"] / r["n_falli"], 2) if r["n_falli"] else None,
            "f": fattori,
        }
    return out


def _info_squadre(partite: list[dict], ids: set[str]) -> dict:
    """Anagrafica, forma recente e medie delle ultime 10 partite (totali, in casa, in trasferta)."""
    storico = defaultdict(list)
    anagrafica = {}
    for p in partite:
        for lato in ("casa", "ospite"):
            t = p[lato]
            if t["id"] in ids:
                anagrafica[t["id"]] = t
        if p["stato"] != "finita" or "stat_casa" not in p:
            continue
        for lato, altro, sc, so in (("casa", "ospite", "stat_casa", "stat_ospite"), ("ospite", "casa", "stat_ospite", "stat_casa")):
            tid = p[lato]["id"]
            if tid in ids:
                storico[tid].append((p["data"], p, lato, altro, p[sc], p[so]))
    out = {}
    for tid in ids:
        t = anagrafica.get(tid, {"nome": "?", "corto": "?", "sigla": "", "logo": ""})
        st = sorted(storico.get(tid, []), key=lambda x: x[0], reverse=True)
        forma = []
        for data, p, lato, altro, s_pro, s_contro in st[:6]:
            forma.append([data, p["comp"], p[altro]["corto"], "C" if lato == "casa" else "T",
                          int(s_pro["gol"] or 0), int(s_contro["gol"] or 0)])
        out[tid] = {"n": t["nome"], "c": t["corto"], "s": t["sigla"], "l": t["logo"], "forma": forma,
                    "medie": _medie(st),
                    "medie_casa": _medie([x for x in st if x[2] == "casa"]),
                    "medie_trasf": _medie([x for x in st if x[2] == "ospite"])}
    return out


def genera_pronostici(partite: list[dict], ora: datetime, quote: dict | None = None) -> dict:
    cutoff = modello.mezzanotte_roma_utc(ora)
    M = modello.Modello(partite, cutoff)
    fine = cutoff + timedelta(days=config.GIORNI_CALENDARIO + 1)
    lista = []
    ids = set()
    for p in partite:
        if p["comp"] not in config.COMPETIZIONI or p["stato"] == "annullata":
            continue
        d = parse_data(p["data"])
        if not (cutoff <= d < fine):
            continue
        q = (quote or {}).get(p["comp"] + ":" + p["id"])
        prev = M.prevedi(p, mercato=q["prob"] if q else None)
        r = {
            "id": p["id"], "comp": p["comp"], "data": p["data"], "stato": p["stato"],
            "casa": p["casa"]["id"], "ospite": p["ospite"]["id"],
            "att": prev["attesi"], "m": [[k, pr] for k, g, s, l, pr in prev["mercati"]],
            "avv": prev["avvisi"], "fat": prev["fattori"],
        }
        if prev["base_arbitro"]:
            r["ab"] = prev["base_arbitro"]  # valori senza arbitro: l'app li ricalcola con l'arbitro scelto
        if prev["arbitro"]:
            r["arb"] = prev["arbitro"]
        if q and prev["mercato"]:
            # quote di mercato: [1, X, 2, Over 2.5, Under 2.5] per media, migliore, Bet365, Betfair
            r["mq"] = {"media": q["media"], "max": q["max"], "bet365": q["bet365"], "betfair": q["betfair"],
                       "pm": q["prob"]["1X2"] + [q["prob"].get("over25")], "pmod": prev["mercato"]["pmod"]}
        if p.get("gol_casa") is not None:
            r["gc"], r["go"] = int(p["gol_casa"]), int(p["gol_ospite"])
        if p["stato"] == "finita" and "stat_casa" in p:
            r["st"] = {s: [p["stat_casa"].get(s), p["stat_ospite"].get(s)] for s in config.STATISTICHE}
            esiti = {}
            for k, _ in r["m"]:
                e = modello.esito_mercato(k, p)
                if e is not None:
                    esiti[k] = 1 if e else 0
            r["esiti"] = esiti
        ids.update((r["casa"], r["ospite"]))
        lista.append(r)
    return {
        "generato": ora.isoformat(),
        "dati_fino_a": cutoff.isoformat(),
        "competizioni": config.COMPETIZIONI,
        "statistiche": {k: v["nome"] for k, v in config.STATISTICHE.items()},
        "modello": {
            "rho": M.rho,
            "mercato": config.MERCATO,
            "dispersione": {s: round(P.inv_r, 5) for s, P in M.par.items()},
            "partite_usate": len(M.giocate),
            "fattori_usati": {s: {"casa": bool(c.get("k_casa")), "forma": bool(c.get("k_forma")), "arbitro": bool(c.get("k_arbitro"))}
                              for s, c in M.cfg.items()},
        },
        "arbitri": _info_arbitri(M),
        "squadre": _info_squadre(partite, ids),
        "partite": lista,
    }


def valuta_affidabilita(partite: list[dict], ora: datetime, settimane: int = 8, log=print,
                        quote: dict | None = None) -> dict:
    """Verifica a posteriori: per ogni settimana passata stima il modello SOLO con i dati
    precedenti e confronta le previsioni con quello che è successo davvero."""
    cut_oggi = modello.mezzanotte_roma_utc(ora)
    bins = [0.5, 0.6, 0.7, 0.8, 0.9, 1.0001]
    calib = defaultdict(lambda: [[0, 0.0, 0] for _ in range(len(bins) - 1)])  # gruppo -> [n, somma_p, vinte]
    top = {s: [0, 0, 0.0] for s in SOGLIE_QUOTA}  # n, vinte, somma_p
    top_gruppo = defaultdict(lambda: [0, 0, 0.0])
    x12 = {"n": 0, "ll_mod": 0.0, "ll_base": 0.0, "br_mod": 0.0, "br_base": 0.0, "giuste": 0}
    import math

    for w in range(settimane, 0, -1):
        cut = cut_oggi - timedelta(days=7 * w)
        M = modello.Modello(partite, cut)
        # frequenze base 1/X/2 delle competizioni principali (stesso periodo di stima)
        cnt = [0, 0, 0]
        for p in M.giocate:
            if p["comp"] in config.COMPETIZIONI:
                hg, ag = p["gol_casa"], p["gol_ospite"]
                cnt[0 if hg > ag else (1 if hg == ag else 2)] += 1
        base = [c / max(1, sum(cnt)) for c in cnt]
        test = [p for p in partite if p["comp"] in config.COMPETIZIONI and p["stato"] == "finita"
                and not p.get("tempi_suppl") and "stat_casa" in p
                and cut <= parse_data(p["data"]) < cut + timedelta(days=7)]
        for p in test:
            q = (quote or {}).get(p["comp"] + ":" + p["id"])
            prev = M.prevedi(p, mercato=q["prob"] if q else None)
            mercati = prev["mercati"]
            pm = {k: pr for k, g, s, l, pr in mercati}
            hg, ag = p["gol_casa"], p["gol_ospite"]
            vero = 0 if hg > ag else (1 if hg == ag else 2)
            probs = [pm["1X2:1"], pm["1X2:X"], pm["1X2:2"]]
            x12["n"] += 1
            x12["ll_mod"] += -math.log(max(probs[vero], 1e-6))
            x12["ll_base"] += -math.log(max(base[vero], 1e-6))
            x12["br_mod"] += sum((probs[i] - (i == vero)) ** 2 for i in range(3))
            x12["br_base"] += sum((base[i] - (i == vero)) ** 2 for i in range(3))
            x12["giuste"] += probs.index(max(probs)) == vero

            valutati = []
            for k, g, s, l, pr in mercati:
                if k.startswith("CS:"):
                    continue
                e = modello.esito_mercato(k, p)
                if e is None:
                    continue
                valutati.append((k, g, pr, e))
                if pr >= 0.5:
                    for i in range(len(bins) - 1):
                        if bins[i] <= pr < bins[i + 1]:
                            c = calib[g][i]
                            c[0] += 1
                            c[1] += pr
                            c[2] += e
                            break
            for s in SOGLIE_QUOTA:
                cand = [v for v in valutati if 1 / max(v[2], 1e-9) >= s]
                if cand:
                    k, g, pr, e = max(cand, key=lambda v: v[2])
                    top[s][0] += 1
                    top[s][1] += e
                    top[s][2] += pr
            for g in GRUPPI_ORDINE:
                cand = [v for v in valutati if v[1] == g and 1 / max(v[2], 1e-9) >= 1.5]
                if cand:
                    k, gg, pr, e = max(cand, key=lambda v: v[2])
                    t = top_gruppo[g]
                    t[0] += 1
                    t[1] += e
                    t[2] += pr
        log(f"  verifica settimana dal {(cut + modello.offset_roma(cut)).date()}: {len(test)} partite")

    n = max(1, x12["n"])
    return {
        "generato": ora.isoformat(),
        "settimane": settimane,
        "partite": x12["n"],
        "esito_1x2": {
            "log_loss_modello": round(x12["ll_mod"] / n, 4),
            "log_loss_base": round(x12["ll_base"] / n, 4),
            "brier_modello": round(x12["br_mod"] / n, 4),
            "brier_base": round(x12["br_base"] / n, 4),
            "esito_piu_probabile_giusto": round(x12["giuste"] / n, 4),
        },
        "calibrazione": {
            g: [{"da": bins[i], "a": min(bins[i + 1], 1.0), "n": c[0],
                 "prob_media": round(c[1] / c[0], 4) if c[0] else None,
                 "frequenza": round(c[2] / c[0], 4) if c[0] else None}
                for i, c in enumerate(calib[g])]
            for g in GRUPPI_ORDINE if g in calib
        },
        "pronostico_top": [{"quota_min": s, "n": v[0], "vinti": v[1],
                            "prob_media": round(v[2] / v[0], 4) if v[0] else None,
                            "frequenza": round(v[1] / v[0], 4) if v[0] else None}
                           for s, v in top.items()],
        "pronostico_top_per_gruppo": [{"gruppo": g, "n": v[0], "vinti": v[1],
                                       "prob_media": round(v[2] / v[0], 4) if v[0] else None,
                                       "frequenza": round(v[1] / v[0], 4) if v[0] else None}
                                      for g, v in ((g, top_gruppo[g]) for g in GRUPPI_ORDINE) if v[0]],
    }


def _scrivi(nome: str, dati: dict) -> None:
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp = config.DATA_DIR / (nome + ".tmp")
    tmp.write_text(json.dumps(dati, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    tmp.replace(config.DATA_DIR / nome)


def esegui(log=print, verifica: bool | None = None, scarica: bool = True) -> None:
    t0 = time.time()
    ora = datetime.now(timezone.utc)
    if scarica:
        log("Scarico i dati aggiornati...")
        raccolta.aggiorna_cache(log=log)
        raccolta.aggiorna_arbitri(raccolta.carica_partite(), log=log)
        raccolta.aggiorna_parate(raccolta.carica_partite(), log=log)
        try:
            quote_mercato.aggiorna(log=log)
        except Exception as e:  # le quote sono un di più: senza, si usa solo il modello
            log(f"Quote di mercato non disponibili: {e}")
    partite = raccolta.carica_partite()
    log(f"{len(partite)} partite in archivio. Calcolo i pronostici...")
    quote = quote_mercato.abbina(partite)
    pron = genera_pronostici(partite, ora, quote)
    _scrivi("pronostici.json", pron)
    log(f"Pronostici calcolati per {len(pron['partite'])} partite.")

    file_aff = config.DATA_DIR / "affidabilita.json"
    if verifica is None:  # rifà la verifica una volta al giorno
        verifica = True
        if file_aff.exists():
            try:
                vecchio = datetime.fromisoformat(json.loads(file_aff.read_text(encoding="utf-8"))["generato"])
                verifica = (ora - vecchio) > timedelta(hours=20)
            except Exception:
                pass
    if verifica:
        log("Verifico l'affidabilità del modello sulle ultime settimane...")
        _scrivi("affidabilita.json", valuta_affidabilita(partite, ora, log=log, quote=quote))
    # file piccolo che il sito online controlla per sapere se ci sono dati nuovi
    _scrivi("stato.json", {"generato": pron["generato"], "partite": len(pron["partite"])})
    log(f"Fatto in {time.time() - t0:.0f} secondi.")


if __name__ == "__main__":
    esegui(verifica=True if "--verifica" in sys.argv else None, scarica="--senza-download" not in sys.argv)
