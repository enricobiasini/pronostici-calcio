"""Taratura dei parametri del modello con verifica a posteriori ("walk-forward").

Per ogni settimana di prova il modello viene stimato SOLO con le partite precedenti e si misura
quanto erano probabili i valori poi osservati (log-score: più basso = previsioni migliori).
Si provano varie impostazioni una dopo l'altra e si tiene la migliore:
  1) emivita e freno sul livello della squadra
  2) fattore casa specifico della squadra
  3) fattore forma
  4) fattore arbitro (cartellini e falli; solo partite con arbitro noto)
  5) quota dei tiri in porta nel modello gol
Uso:  python taratura.py                  (tutte le statistiche, scrive data/taratura.json)
      python taratura.py parate corner    (solo alcune, scrive data/taratura_parate_corner.json)
"""
from __future__ import annotations

import json
import math
import os
import sys
import time
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timedelta, timezone

import config
import modello
import raccolta
from modello import parse_data

MIGLIORAMENTO_MINIMO = 0.0003  # un fattore in più deve migliorare almeno di tanto per essere adottato

_GIOCATE = []
_TEST = {}
_CUTOFF = []


def _prepara():
    global _GIOCATE, _TEST, _CUTOFF
    partite = raccolta.carica_partite()
    giocate = []
    for p in partite:
        if p["stato"] == "finita" and not p.get("tempi_suppl") and "stat_casa" in p:
            p["_t"] = parse_data(p["data"])
            giocate.append(p)
    oggi = modello.mezzanotte_roma_utc(datetime.now(timezone.utc))
    cut = oggi - timedelta(days=7)
    cutoff, test = [], {}
    while cut > oggi - timedelta(days=300):
        prova = [p for p in giocate if p["comp"] in config.COMPETIZIONI and cut <= p["_t"] < cut + timedelta(days=7)]
        if len(prova) >= 20:
            cutoff.append(cut)
            test[cut] = prova
        cut -= timedelta(days=7)
    _GIOCATE, _TEST, _CUTOFF = giocate, test, sorted(cutoff)


def _valuta(lavoro):
    stat, cfg_stat, solo_con_arbitro, etichetta = lavoro
    if not _GIOCATE:
        _prepara()
    tot, n = 0.0, 0
    for cut in _CUTOFF:
        giocate = [p for p in _GIOCATE if p["_t"] < cut]
        M = modello.Modello(None, cut, stats=[stat], cfg={stat: cfg_stat}, giocate=giocate)
        inv = 0.0 if stat == "gol" else M.par[stat].inv_r
        for p in _TEST[cut]:
            if solo_con_arbitro and not p.get("arbitro"):
                continue
            xh, xa = p["stat_casa"].get(stat), p["stat_ospite"].get(stat)
            if xh is None or xa is None:
                continue
            eh, ea = M.attesi(stat, p, p.get("arbitro"))
            tot -= modello.log_pmf(xh, eh, inv) + modello.log_pmf(xa, ea, inv)
            n += 2
    return stat, etichetta, cfg_stat, tot / max(n, 1), n


def _esegui(pool, lavori):
    t0 = time.time()
    ris = list(pool.map(_valuta, lavori))
    print(f"  ({len(lavori)} prove in {time.time() - t0:.0f}s)", flush=True)
    return ris


def main():
    _prepara()
    print(f"Settimane di prova: {len(_CUTOFF)} (dal {_CUTOFF[0].date()} al {_CUTOFF[-1].date()}), "
          f"partite di prova: {sum(len(v) for v in _TEST.values())}", flush=True)
    solo = [a for a in sys.argv[1:] if a in config.STATISTICHE]
    base = {s: dict(c) for s, c in config.STATISTICHE.items() if not solo or s in solo}
    migliore = {s: dict(c) for s, c in base.items()}
    punteggio = {}
    storia = {s: [] for s in base}

    def scegli(ris, preferisci_semplice=None):
        for stat, et, cfg_s, sc, n in ris:
            storia[stat].append({"prova": et, "log_score": round(sc, 5), "n": n})
        per_stat = {}
        for stat, et, cfg_s, sc, n in ris:
            per_stat.setdefault(stat, []).append((sc, et, cfg_s))
        for stat, lista in per_stat.items():
            lista.sort(key=lambda x: x[0])
            sc, et, cfg_s = lista[0]
            rif = punteggio.get(stat)
            if preferisci_semplice is not None:
                semplice = [x for x in lista if x[1] == preferisci_semplice]
                if semplice and semplice[0][0] - sc < MIGLIORAMENTO_MINIMO:
                    sc, et, cfg_s = semplice[0]
            if rif is None or sc < rif:
                punteggio[stat] = sc
                migliore[stat] = cfg_s
            print(f"  {stat:12s} -> {et:28s} log-score {sc:.4f}", flush=True)

    with ProcessPoolExecutor(max_workers=max(2, (os.cpu_count() or 4) - 1)) as pool:
        print("1) emivita e freno sul livello della squadra", flush=True)
        lavori = [(s, base[s], False, "attuale") for s in base]
        for s in base:
            for em in (120, 200, 365):
                for k in (1, 3, 6, 12):
                    lavori.append((s, {**base[s], "emivita": em, "k_squadra": k}, False, f"emivita {em}, k {k}"))
        ris = _esegui(pool, lavori)
        punteggio_attuale = {stat: sc for stat, et, c, sc, n in ris if et == "attuale"}
        scegli(ris)

        print("2) fattore casa specifico della squadra", flush=True)
        lavori = [(s, {**migliore[s], "k_casa": k}, False, f"casa k {k}") for s in base for k in (5, 15, 40)]
        lavori += [(s, migliore[s], False, "casa no") for s in base]
        scegli(_esegui(pool, lavori), preferisci_semplice="casa no")

        print("3) fattore forma", flush=True)
        lavori = [(s, {**migliore[s], "forma_emivita": em, "k_forma": k}, False, f"forma {em}g k {k}")
                  for s in base for em, k in ((14, 3), (14, 10), (35, 3), (35, 10), (35, 30))]
        lavori += [(s, migliore[s], False, "forma no") for s in base]
        scegli(_esegui(pool, lavori), preferisci_semplice="forma no")

        print("4) fattore arbitro (solo partite con arbitro noto)", flush=True)
        stat_arb = [s for s in ("cartellini", "falli") if s in base]
        lavori = [(s, {**migliore[s], "k_arbitro": k}, True, f"arbitro k {k}") for s in stat_arb for k in (3, 10, 30)]
        lavori += [(s, migliore[s], True, "arbitro no") for s in stat_arb]
        ris = _esegui(pool, lavori) if lavori else []
        arbitro_confronto = {}
        for stat in stat_arb:
            righe = sorted((sc, et, c) for st, et, c, sc, n in ris if st == stat)
            senza = [x for x in righe if x[1] == "arbitro no"][0]
            for stat_, et, c, sc, n in ris:
                if stat_ == stat:
                    storia[stat].append({"prova": et, "log_score_con_arbitro_noto": round(sc, 5), "n": n})
            sc, et, c = righe[0]
            arbitro_confronto[stat] = {"senza": round(senza[0], 5), "con": round(sc, 5), "scelta": et}
            if senza[0] - sc >= MIGLIORAMENTO_MINIMO:
                migliore[stat] = c
            print(f"  {stat:12s} -> {et:28s} (senza arbitro {senza[0]:.4f}, migliore {sc:.4f})", flush=True)

        if "gol" in base:
            print("5) quota dei tiri in porta nel modello gol", flush=True)
            lavori = [("gol", {**migliore["gol"], "peso_tiri_porta": b}, False, f"tiri in porta {b}") for b in (0.0, 0.15, 0.3, 0.5)]
            scegli(_esegui(pool, lavori))

    risultato = {
        "generato": datetime.now(timezone.utc).isoformat(),
        "settimane": len(_CUTOFF),
        "configurazione": migliore,
        "log_score_attuale": {s: round(v, 5) for s, v in punteggio_attuale.items()},
        "log_score_nuovo": {s: round(v, 5) for s, v in punteggio.items()},
        "arbitro": arbitro_confronto,
        "prove": storia,
    }
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    nome_file = "taratura.json" if not solo else "taratura_" + "_".join(solo) + ".json"
    (config.DATA_DIR / nome_file).write_text(json.dumps(risultato, ensure_ascii=False, indent=1), encoding="utf-8")
    print("\nCONFIGURAZIONE SCELTA")
    for s, c in migliore.items():
        print(f"  {s:12s} {json.dumps({k: v for k, v in c.items() if k != 'nome'})}  "
              f"log-score {punteggio_attuale[s]:.4f} -> {punteggio[s]:.4f}")


def main_raffina():
    """Affinamento: prova valori intorno alla configurazione attuale (anche oltre i bordi della prima griglia)."""
    _prepara()
    solo = [a for a in sys.argv[1:] if a in config.STATISTICHE]
    attuale = {s: dict(c) for s, c in config.STATISTICHE.items() if not solo or s in solo}
    migliore = {s: dict(c) for s, c in attuale.items()}
    punteggio = {}
    righe_log = []
    print(f"Affinamento su {len(_CUTOFF)} settimane", flush=True)

    def tieni(ris, solo_se_meglio_di=None):
        per = {}
        for stat, et, c, sc, n in ris:
            per.setdefault(stat, []).append((sc, et, c))
            righe_log.append({"stat": stat, "prova": et, "log_score": round(sc, 5)})
        for stat, lista in per.items():
            lista.sort(key=lambda x: x[0])
            sc, et, c = lista[0]
            if stat not in punteggio or sc < punteggio[stat] - (solo_se_meglio_di or 0):
                punteggio[stat], migliore[stat] = sc, c
            print(f"  {stat:12s} -> {et:32s} {sc:.4f}", flush=True)

    with ProcessPoolExecutor(max_workers=max(2, (os.cpu_count() or 4) - 1)) as pool:
        print("A) emivita e freno squadra", flush=True)
        lavori = []
        for s, c in attuale.items():
            for fe in (0.6, 1, 1.6, 2.5):
                for fk in (0.6, 1, 1.7, 3):
                    em, k = round(c["emivita"] * fe), round(c["k_squadra"] * fk, 1)
                    lavori.append((s, {**c, "emivita": em, "k_squadra": k}, False, f"emivita {em}, k {k}"))
        tieni(_esegui(pool, lavori))

        con_forma = [s for s, c in migliore.items() if c.get("k_forma")]
        if con_forma:
            print("B) forma (solo dove è utile)", flush=True)
            lavori = [(s, {**migliore[s], "forma_emivita": em, "k_forma": k}, False, f"forma {em}g k {k}")
                      for s in con_forma for em, k in ((35, 30), (35, 60), (60, 30), (60, 60), (90, 60))]
            lavori += [(s, {**migliore[s], "k_forma": None}, False, "forma no") for s in con_forma]
            tieni(_esegui(pool, lavori), solo_se_meglio_di=MIGLIORAMENTO_MINIMO)

        con_arb = [s for s, c in migliore.items() if c.get("k_arbitro")]
        if con_arb:
            print("C) arbitro (solo partite con arbitro noto)", flush=True)
            lavori = [(s, {**migliore[s], "k_arbitro": k}, True, f"arbitro k {k}") for s in con_arb for k in (5, 10, 20)]
            ris = _esegui(pool, lavori)
            for s in con_arb:
                lista = sorted((sc, et, c) for st, et, c, sc, n in ris if st == s)
                migliore[s] = lista[0][2]
                print(f"  {s:12s} -> {lista[0][1]:32s} {lista[0][0]:.4f} (arbitro noto)", flush=True)
                righe_log += [{"stat": s, "prova": et, "log_score_arbitro_noto": round(sc, 5)} for sc, et, c in lista]

        if "gol" in migliore:
            print("D) quota tiri in porta nel modello gol", flush=True)
            lavori = [("gol", {**migliore["gol"], "peso_tiri_porta": b}, False, f"tiri in porta {b}") for b in (0.4, 0.5, 0.65, 0.8)]
            tieni(_esegui(pool, lavori))

    nome_file = "taratura_raffina" + ("_" + "_".join(solo) if solo else "") + ".json"
    (config.DATA_DIR / nome_file).write_text(json.dumps({
        "generato": datetime.now(timezone.utc).isoformat(), "configurazione": migliore,
        "log_score": {s: round(v, 5) for s, v in punteggio.items()}, "prove": righe_log}, ensure_ascii=False, indent=1), encoding="utf-8")
    print("\nCONFIGURAZIONE AFFINATA")
    for s, c in migliore.items():
        print(f"  {s:12s} {json.dumps({k: v for k, v in c.items() if k != 'nome'})}")


# ---------------------------------------------------------------- verifica con le quote di mercato
PESI_MERCATO = (0.0, 0.25, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0)
_QUOTE = {}


def _valuta_mercato(i):
    import quote_mercato
    global _QUOTE
    if not _GIOCATE:
        _prepara()
    if not _QUOTE:
        _QUOTE = quote_mercato.abbina(raccolta.carica_partite())
    cut = _CUTOFF[i]
    giocate = [p for p in _GIOCATE if p["_t"] < cut]
    M = modello.Modello(None, cut, stats=["gol"], giocate=giocate)
    ris = defaultdict(lambda: [0.0, 0.0, 0.0, 0.0, 0])  # (fonte, peso) -> ll 1X2, ll O/U, ll GG, ll risultato, n
    for p in _TEST[cut]:
        q = _QUOTE.get(p["comp"] + ":" + p["id"])
        if not q:
            continue
        hg, ag = int(p["gol_casa"]), int(p["gol_ospite"])
        esito = 0 if hg > ag else (1 if hg == ag else 2)
        over, gg = hg + ag > 2.5, hg > 0 and ag > 0
        lh, la = M.attesi("gol", p)
        pb_mod = modello.probabilita_base(M.matrice_gol(lh, la))
        for fonte in ("media", "betfair"):
            quote = q[fonte] if all(q[fonte][:3]) else q["media"]
            pm = quote_mercato._probabilita(quote)
            if "1X2" not in pm:
                continue
            for w in PESI_MERCATO:
                t1x2 = modello.combina(pb_mod["1X2"], pm["1X2"], w)
                tov = None
                if "over25" in pm:
                    tov = modello.combina([pb_mod["over25"], 1 - pb_mod["over25"]], [pm["over25"], 1 - pm["over25"]], w)[0]
                if w == 0:
                    lh2, la2 = lh, la
                else:
                    lh2, la2 = modello.lambda_da_probabilita(t1x2, tov, M.rho, lh, la)
                Mx = M.matrice_gol(lh2, la2)
                if w > 0 and "--senza-adatta" not in sys.argv:
                    Mx = modello.adatta_1x2(Mx, t1x2)
                pb = modello.probabilita_base(Mx)
                r = ris[(fonte, w)]
                r[0] -= math.log(max(pb["1X2"][esito], 1e-9))
                r[1] -= math.log(max(pb["over25"] if over else 1 - pb["over25"], 1e-9))
                r[2] -= math.log(max(pb["gg"] if gg else 1 - pb["gg"], 1e-9))
                r[3] -= math.log(max(Mx[min(hg, 10)][min(ag, 10)], 1e-9))
                r[4] += 1
    return dict(ris)


def main_mercato():
    _prepara()
    tot = defaultdict(lambda: [0.0, 0.0, 0.0, 0.0, 0])
    with ProcessPoolExecutor(max_workers=max(2, (os.cpu_count() or 4) - 1)) as pool:
        for ris in pool.map(_valuta_mercato, range(len(_CUTOFF))):
            for k, v in ris.items():
                for j in range(5):
                    tot[k][j] += v[j]
    print(f"{len(_CUTOFF)} settimane di prova. Più basso = previsioni migliori.")
    print(f"{'fonte':8s} {'peso':>5s} {'partite':>8s} {'1X2':>8s} {'U/O 2.5':>8s} {'GG/NG':>8s} {'risultato':>10s}")
    righe = []
    for (fonte, w), v in sorted(tot.items()):
        n = v[4]
        righe.append({"fonte": fonte, "peso": w, "n": n, "1x2": v[0] / n, "ou25": v[1] / n, "gg": v[2] / n, "risultato": v[3] / n})
        print(f"{fonte:8s} {w:5.2f} {n:8d} {v[0]/n:8.4f} {v[1]/n:8.4f} {v[2]/n:8.4f} {v[3]/n:10.4f}")
    (config.DATA_DIR / "taratura_mercato.json").write_text(json.dumps(righe, indent=1), encoding="utf-8")


if __name__ == "__main__":
    if "--mercato" in sys.argv:
        sys.exit(main_mercato())
    sys.exit(main_raffina() if "--raffina" in sys.argv else main())
