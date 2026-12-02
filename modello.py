"""Modello statistico: forza attacco/difesa per ogni statistica e probabilità dei mercati.

Per ogni statistica (gol, corner, cartellini, tiri, tiri in porta, parate, falli):
    atteso casa   = media_casa   * coppa * arbitro * attacco_casa * fattore_casa_att * difesa_ospite * forme
    atteso ospite = media_ospite * coppa * arbitro * attacco_ospite * difesa_casa * fattore_casa_dif * forme
- attacco/difesa: livello della squadra (partite recenti pesano di più), ristretto verso la
  media del suo campionato quando i dati sono pochi;
- fattore casa: quanto la squadra rende in casa in più/meno del normale vantaggio casalingo;
- forma: quanto la squadra sta facendo meglio/peggio del suo livello nelle ultime settimane;
- arbitro: quanto l'arbitro tende a fischiare/ammonire più o meno della media.
Ogni fattore ha un "prior" (partite virtuali neutre) tarato con la verifica a posteriori.
Gol: Poisson con correzione Dixon-Coles. Altre statistiche: Binomiale Negativa.
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone

import config

STATS = list(config.STATISTICHE)
CUP_LIST = sorted(config.COPPE)

# ---------------------------------------------------------------- tempo / fuso orario

def _ultima_domenica(anno: int, mese: int) -> datetime:
    d = datetime(anno, mese + 1, 1, tzinfo=timezone.utc) - timedelta(days=1) if mese < 12 else datetime(anno, 12, 31, tzinfo=timezone.utc)
    return d - timedelta(days=(d.weekday() + 1) % 7)


def offset_roma(t: datetime) -> timedelta:
    """Ora legale italiana: dall'ultima domenica di marzo all'ultima di ottobre (01:00 UTC)."""
    inizio = _ultima_domenica(t.year, 3).replace(hour=1)
    fine = _ultima_domenica(t.year, 10).replace(hour=1)
    return timedelta(hours=2) if inizio <= t < fine else timedelta(hours=1)


def mezzanotte_roma_utc(t: datetime) -> datetime:
    off = offset_roma(t)
    locale = (t + off).replace(hour=0, minute=0, second=0, microsecond=0)
    return locale - off


def parse_data(s: str) -> datetime:
    s = s.replace("Z", "+00:00")
    if len(s) == 22:  # "2026-11-01T11:30+00:00"
        s = s[:16] + ":00" + s[16:]
    return datetime.fromisoformat(s)


# ---------------------------------------------------------------- distribuzioni

def pmf_poisson(lam: float, n: int) -> list[float]:
    p = [math.exp(-lam)]
    for k in range(1, n + 1):
        p.append(p[-1] * lam / k)
    return p


def pmf_negbin(media: float, inv_r: float, n: int) -> list[float]:
    if media <= 0:
        return [1.0] + [0.0] * n
    if inv_r < 1e-4:
        return pmf_poisson(media, n)
    r = 1.0 / inv_r
    q = media / (r + media)
    p = [math.exp(r * math.log(1 - q))]
    for k in range(1, n + 1):
        p.append(p[-1] * (k - 1 + r) / k * q)
    return p


def log_pmf(x: float, media: float, inv_r: float) -> float:
    """Log-probabilità di osservare x (intero) con media e dispersione date."""
    x = int(round(x))
    media = max(media, 1e-6)
    if inv_r < 1e-4:
        return x * math.log(media) - media - math.lgamma(x + 1)
    r = 1.0 / inv_r
    return (math.lgamma(x + r) - math.lgamma(r) - math.lgamma(x + 1)
            + r * math.log(r / (r + media)) + x * math.log(media / (r + media)))


def convoluzione(a: list[float], b: list[float]) -> list[float]:
    out = [0.0] * (len(a) + len(b) - 1)
    for i, x in enumerate(a):
        if x < 1e-12:
            continue
        for j, y in enumerate(b):
            out[i + j] += x * y
    return out


def p_over(pmf: list[float], linea: float) -> float:
    soglia = math.floor(linea) + 1
    return max(0.0, min(1.0, sum(pmf[soglia:])))


def n_max(media: float, inv_r: float) -> int:
    var = media + media * media * inv_r
    return int(media + 9 * math.sqrt(var) + 8)


# ---------------------------------------------------------------- stima parametri

class Parametri:
    def __init__(self):
        self.muH = self.muA = 1.0
        self.att: dict[str, float] = {}
        self.dif: dict[str, float] = {}
        self.casa_att: dict[str, float] = {}
        self.casa_dif: dict[str, float] = {}
        self.forma_att: dict[str, float] = {}
        self.forma_dif: dict[str, float] = {}
        self.peso: dict[str, float] = {}
        self.coppa: dict[str, float] = {}
        self.arbitro: dict[str, float] = {}
        self.lega_att: dict[str, float] = {}
        self.lega_dif: dict[str, float] = {}
        self.inv_r = 0.0

    def attesi(self, casa, ospite, comp, lega_casa=None, lega_ospite=None, neutro=False, arbitro=None, forma=True):
        m = self.coppa.get(comp, 1.0)
        if arbitro:
            m *= self.arbitro.get(arbitro, 1.0)
        ac = self.att.get(casa, self.lega_att.get(lega_casa, 1.0))
        dc = self.dif.get(casa, self.lega_dif.get(lega_casa, 1.0))
        ao = self.att.get(ospite, self.lega_att.get(lega_ospite, 1.0))
        do = self.dif.get(ospite, self.lega_dif.get(lega_ospite, 1.0))
        if neutro:
            muH = muA = (self.muH + self.muA) / 2
            hA = hD = 1.0
        else:
            muH, muA = self.muH, self.muA
            hA = self.casa_att.get(casa, 1.0)
            hD = self.casa_dif.get(casa, 1.0)
        eh = muH * m * ac * hA * do
        ea = muA * m * ao * dc * hD
        if forma:
            eh *= self.forma_att.get(casa, 1.0) * self.forma_dif.get(ospite, 1.0)
            ea *= self.forma_att.get(ospite, 1.0) * self.forma_dif.get(casa, 1.0)
        return eh, ea


def stima(righe, lega_di: dict[str, str], cfg: dict, iterazioni: int = 40) -> Parametri:
    """righe: lista di (giorni_fa, comp, casa, ospite, x_casa, x_ospite, arbitro|None).
    cfg: emivita, k_squadra e (facoltativi) k_casa, k_arbitro, k_forma, forma_emivita.
    I k sono in "partite virtuali neutre": più sono alti, più il fattore resta vicino alla media."""
    emivita = cfg["emivita"]
    k_casa = cfg.get("k_casa")
    k_arb = cfg.get("k_arbitro")
    k_forma = cfg.get("k_forma")

    squadre = sorted({r[2] for r in righe} | {r[3] for r in righe})
    idx = {t: i for i, t in enumerate(squadre)}
    leghe = sorted({lega_di.get(t, "?") for t in squadre})
    lidx = {l: i for i, l in enumerate(leghe)}
    lega = [lidx[lega_di.get(t, "?")] for t in squadre]
    cidx = {c: i for i, c in enumerate(CUP_LIST)}
    arbitri = sorted({r[6] for r in righe if r[6]}) if k_arb else []
    aidx = {a: i for i, a in enumerate(arbitri)}
    nt, nl, nc, na = len(squadre), len(leghe), len(CUP_LIST), len(arbitri)

    R = []
    sw = sx = 0.0
    for gg, comp, h, a, xh, xa, arb in righe:
        w = 0.5 ** (gg / emivita)
        R.append((w, cidx.get(comp, -1), idx[h], idx[a], xh, xa, aidx.get(arb, -1) if arb else -1, gg))
        sw += w
        sx += w * (xh + xa)
    sw = sw or 1.0
    media_squadra = max(sx / (2 * sw), 0.05)  # valore medio per squadra e partita
    K = cfg["k_squadra"] * media_squadra
    KH = k_casa * media_squadra if k_casa else None
    KA = k_arb * 2 * media_squadra if k_arb else None
    KC = 20 * 2 * media_squadra
    KL = 3.0

    att = [1.0] * nt
    dif = [1.0] * nt
    hA = [1.0] * nt
    hD = [1.0] * nt
    A = [1.0] * nl
    D = [1.0] * nl
    cup = [1.0] * nc
    ref = [1.0] * na
    muH = sum(r[0] * r[4] for r in R) / sw or 0.01
    muA = sum(r[0] * r[5] for r in R) / sw or 0.01

    def molt(c, ai):
        return (cup[c] if c >= 0 else 1.0) * (ref[ai] if ai >= 0 else 1.0)

    for _ in range(iterazioni):
        # attacco
        num = [0.0] * nt
        den = [0.0] * nt
        for w, c, h, a, xh, xa, ai, gg in R:
            m = molt(c, ai)
            num[h] += w * xh
            den[h] += w * muH * m * hA[h] * dif[a]
            num[a] += w * xa
            den[a] += w * muA * m * dif[h] * hD[h]
        for t in range(nt):
            att[t] = (num[t] + K * A[lega[t]]) / (den[t] + K)
        # fattore casa in attacco
        if KH:
            num = [0.0] * nt
            den = [0.0] * nt
            for w, c, h, a, xh, xa, ai, gg in R:
                num[h] += w * xh
                den[h] += w * muH * molt(c, ai) * att[h] * dif[a]
            for t in range(nt):
                hA[t] = (num[t] + KH) / (den[t] + KH)
        # difesa
        num = [0.0] * nt
        den = [0.0] * nt
        for w, c, h, a, xh, xa, ai, gg in R:
            m = molt(c, ai)
            num[a] += w * xh
            den[a] += w * muH * m * att[h] * hA[h]
            num[h] += w * xa
            den[h] += w * muA * m * att[a] * hD[h]
        for t in range(nt):
            dif[t] = (num[t] + K * D[lega[t]]) / (den[t] + K)
        # fattore casa in difesa
        if KH:
            num = [0.0] * nt
            den = [0.0] * nt
            for w, c, h, a, xh, xa, ai, gg in R:
                num[h] += w * xa
                den[h] += w * muA * molt(c, ai) * att[a] * dif[h]
            for t in range(nt):
                hD[t] = (num[t] + KH) / (den[t] + KH)
        # coppe, arbitri, medie generali
        cn = [0.0] * nc
        cd = [0.0] * nc
        rn = [0.0] * na
        rd = [0.0] * na
        nH = dH = nA = dA = 0.0
        for w, c, h, a, xh, xa, ai, gg in R:
            eh = att[h] * hA[h] * dif[a]
            ea = att[a] * dif[h] * hD[h]
            base = muH * eh + muA * ea
            cm = cup[c] if c >= 0 else 1.0
            rm = ref[ai] if ai >= 0 else 1.0
            if c >= 0:
                cn[c] += w * (xh + xa)
                cd[c] += w * base * rm
            if ai >= 0:
                rn[ai] += w * (xh + xa)
                rd[ai] += w * base * cm
            nH += w * xh
            dH += w * cm * rm * eh
            nA += w * xa
            dA += w * cm * rm * ea
        for c in range(nc):
            if cd[c] > 0:
                cup[c] = (cn[c] + KC) / (cd[c] + KC)
        for i in range(na):
            ref[i] = (rn[i] + KA) / (rd[i] + KA)
        muH = nH / dH if dH > 0 else muH
        muA = nA / dA if dA > 0 else muA
        # medie di campionato (ristrette verso 1)
        sa = [0.0] * nl
        sd = [0.0] * nl
        cnt = [0] * nl
        for t in range(nt):
            sa[lega[t]] += att[t]
            sd[lega[t]] += dif[t]
            cnt[lega[t]] += 1
        A = [(sa[i] + KL) / (cnt[i] + KL) for i in range(nl)]
        D = [(sd[i] + KL) / (cnt[i] + KL) for i in range(nl)]
        # normalizzazioni: medie dei fattori = 1 (la scala finisce nelle medie generali)
        ga = sum(att) / nt
        gd = sum(dif) / nt
        att = [x / ga for x in att]
        dif = [x / gd for x in dif]
        A = [x / ga for x in A]
        D = [x / gd for x in D]
        muH *= ga * gd
        muA *= ga * gd
        if KH:
            gh = sum(hA) / nt
            gk = sum(hD) / nt
            hA = [x / gh for x in hA]
            hD = [x / gk for x in hD]
            muH *= gh
            muA *= gk
        if na:
            sr = swr = 0.0
            for w, c, h, a, xh, xa, ai, gg in R:
                if ai >= 0:
                    sr += w * ref[ai]
                    swr += w
            g = sr / swr if swr else 1.0
            ref = [x / g for x in ref]
            muH *= g
            muA *= g

    def atteso(w, c, h, a, ai):
        m = molt(c, ai)
        return muH * m * att[h] * hA[h] * dif[a], muA * m * att[a] * dif[h] * hD[h]

    P = Parametri()
    P.muH, P.muA = muH, muA
    peso = [0.0] * nt
    for r in R:
        peso[r[2]] += r[0]
        peso[r[3]] += r[0]
    for t, i in idx.items():
        P.att[t], P.dif[t], P.peso[t] = att[i], dif[i], peso[i]
        if KH:
            P.casa_att[t], P.casa_dif[t] = hA[i], hD[i]
    P.coppa = {c: cup[i] for c, i in cidx.items()}
    P.arbitro = {a: ref[i] for a, i in aidx.items()}
    P.lega_att = {l: A[i] for l, i in lidx.items()}
    P.lega_dif = {l: D[i] for l, i in lidx.items()}

    # forma: rendimento delle ultime settimane rispetto al livello stimato
    if k_forma:
        emi_f = cfg.get("forma_emivita", 28)
        KF = k_forma * media_squadra
        nAf = [0.0] * nt
        dAf = [0.0] * nt
        nDf = [0.0] * nt
        dDf = [0.0] * nt
        for w, c, h, a, xh, xa, ai, gg in R:
            if gg > 4 * emi_f:
                continue
            wf = 0.5 ** (gg / emi_f)
            eh, ea = atteso(w, c, h, a, ai)
            nAf[h] += wf * xh
            dAf[h] += wf * eh
            nDf[a] += wf * xh
            dDf[a] += wf * eh
            nAf[a] += wf * xa
            dAf[a] += wf * ea
            nDf[h] += wf * xa
            dDf[h] += wf * ea
        for t, i in idx.items():
            P.forma_att[t] = (nAf[i] + KF) / (dAf[i] + KF)
            P.forma_dif[t] = (nDf[i] + KF) / (dDf[i] + KF)

    # dispersione (Binomiale Negativa) col metodo dei momenti
    s1 = s2 = 0.0
    for w, c, h, a, xh, xa, ai, gg in R:
        eh, ea = atteso(w, c, h, a, ai)
        for x, e in ((xh, eh), (xa, ea)):
            s1 += w * ((x - e) ** 2 - e)
            s2 += w * e * e
    P.inv_r = max(0.0, s1 / s2) if s2 > 0 else 0.0
    return P


# ---------------------------------------------------------------- modello completo

class Modello:
    def __init__(self, partite: list[dict], cutoff: datetime, stats: list[str] | None = None,
                 cfg: dict[str, dict] | None = None, giocate: list[dict] | None = None):
        self.cutoff = cutoff
        self.cfg = {s: {**c, **((cfg or {}).get(s, {}))} for s, c in config.STATISTICHE.items()}
        if giocate is None:
            giocate = [p for p in partite
                       if p["stato"] == "finita" and not p.get("tempi_suppl") and "stat_casa" in p
                       and parse_data(p["data"]) < cutoff]
        self.giocate = giocate

        # campionato di appartenenza = ultimo campionato nazionale giocato
        self.lega_di: dict[str, str] = {}
        for p in giocate:
            if p["comp"] not in config.COPPE:
                self.lega_di[p["casa"]["id"]] = p["comp"]
                self.lega_di[p["ospite"]["id"]] = p["comp"]

        da_stimare = list(stats or STATS)
        if "gol" in da_stimare and "tiri_porta" not in da_stimare:
            da_stimare.append("tiri_porta")
        self.par: dict[str, Parametri] = {}
        for s in da_stimare:
            righe = []
            for p in giocate:
                xh, xa = p["stat_casa"].get(s), p["stat_ospite"].get(s)
                if xh is None or xa is None:
                    continue
                gg = (cutoff - parse_data(p["data"])).total_seconds() / 86400
                righe.append((gg, p["comp"], p["casa"]["id"], p["ospite"]["id"], xh, xa, p.get("arbitro")))
            self.par[s] = stima(righe, self.lega_di, self.cfg[s])

        self.rho = 0.0
        if "gol" in self.par:
            g, t = self.par["gol"], self.par["tiri_porta"]
            self.conv_casa = g.muH / t.muH
            self.conv_ospite = g.muA / t.muA
            self.rho = self._stima_rho()

    def attesi(self, s: str, p: dict, arbitro=None, forma=True):
        casa, ospite = p["casa"]["id"], p["ospite"]["id"]
        lc, lo = self.lega_di.get(casa), self.lega_di.get(ospite)
        if s == "gol":
            return self.gol_attesi(casa, ospite, p["comp"], p.get("neutro", False))
        return self.par[s].attesi(casa, ospite, p["comp"], lc, lo, p.get("neutro", False), arbitro, forma)

    # -- gol attesi (miscela gol + tiri in porta)
    def gol_attesi(self, casa, ospite, comp, neutro=False):
        lc, lo = self.lega_di.get(casa), self.lega_di.get(ospite)
        gh, ga = self.par["gol"].attesi(casa, ospite, comp, lc, lo, neutro)
        th, ta = self.par["tiri_porta"].attesi(casa, ospite, comp, lc, lo, neutro)
        b = self.cfg["gol"].get("peso_tiri_porta", 0.0)
        return (1 - b) * gh + b * th * self.conv_casa, (1 - b) * ga + b * ta * self.conv_ospite

    def _stima_rho(self) -> float:
        dati = []
        for p in self.giocate:
            gg = (self.cutoff - parse_data(p["data"])).days
            if gg > 365:
                continue
            lh, la = self.gol_attesi(p["casa"]["id"], p["ospite"]["id"], p["comp"], p.get("neutro"))
            dati.append((0.5 ** (gg / 200), int(p["gol_casa"]), int(p["gol_ospite"]), lh, la))
        migliore, best_ll = 0.0, -1e18
        for i in range(-20, 6):
            rho = i / 100
            ll = 0.0
            for w, x, y, lh, la in dati:
                t = _tau(x, y, lh, la, rho)
                if t <= 0:
                    ll = -1e18
                    break
                ll += w * math.log(t)
            if ll > best_ll:
                migliore, best_ll = rho, ll
        return migliore

    def matrice_gol(self, lh, la, n=10):
        ph, pa = pmf_poisson(lh, n), pmf_poisson(la, n)
        M = [[ph[i] * pa[j] * _tau(i, j, lh, la, self.rho) for j in range(n + 1)] for i in range(n + 1)]
        tot = sum(map(sum, M))
        return [[v / tot for v in riga] for riga in M]

    # -- previsione completa di una partita
    def prevedi(self, p: dict, arbitro: str | None = None, mercato: dict | None = None) -> dict:
        """mercato: probabilità implicite nelle quote dei bookmaker {"1X2": [..], "over25": x} (facoltativo)."""
        arbitro = arbitro or p.get("arbitro")
        mercati: list[list] = []
        attesi = {}
        base_arbitro = {}

        lh, la = self.attesi("gol", p)
        info_mercato = None
        t1x2 = None
        peso = config.MERCATO["peso"]
        if mercato and "1X2" in mercato and peso > 0:
            pb = probabilita_base(self.matrice_gol(lh, la))
            t1x2 = combina(pb["1X2"], mercato["1X2"], peso)
            tov = None
            if "over25" in mercato:
                tov = combina([pb["over25"], 1 - pb["over25"]], [mercato["over25"], 1 - mercato["over25"]], peso)[0]
            info_mercato = {"pmod": [round(x, 4) for x in pb["1X2"]] + [round(pb["over25"], 4)],
                            "lmod": [round(lh, 3), round(la, 3)]}
            lh, la = lambda_da_probabilita(t1x2, tov, self.rho, lh, la)
        attesi["gol"] = [round(lh, 3), round(la, 3)]
        matrice = self.matrice_gol(lh, la)
        if t1x2:
            matrice = adatta_1x2(matrice, t1x2)
        mercati += mercati_gol(matrice)

        for s in STATS:
            if s == "gol":
                continue
            P = self.par[s]
            eh, ea = self.attesi(s, p, arbitro)
            attesi[s] = [round(eh, 3), round(ea, 3)]
            if P.arbitro:  # statistica che dipende dall'arbitro: valori senza arbitro per il ricalcolo nell'app
                bh, ba = self.attesi(s, p, None)
                base_arbitro[s] = [round(bh, 3), round(ba, 3)]
            mercati += mercati_statistica(s, eh, ea, P.inv_r)

        avvisi = []
        for lato, t in (("casa", p["casa"]["id"]), ("ospite", p["ospite"]["id"])):
            peso = self.par["gol"].peso.get(t, 0.0)
            if peso < 4:
                avvisi.append(f"Pochi dati recenti su {p[lato]['nome']}: stime meno affidabili.")

        g = self.par["gol"]
        c_id, o_id = p["casa"]["id"], p["ospite"]["id"]
        fattori = {
            "casa_att": round(g.casa_att.get(c_id, 1.0), 3),
            "casa_dif": round(g.casa_dif.get(c_id, 1.0), 3),
            "forma": {
                "casa": [round(g.forma_att.get(c_id, 1.0), 3), round(g.forma_dif.get(c_id, 1.0), 3)],
                "ospite": [round(g.forma_att.get(o_id, 1.0), 3), round(g.forma_dif.get(o_id, 1.0), 3)],
            },
        }
        return {"attesi": attesi, "mercati": mercati, "avvisi": avvisi, "arbitro": arbitro,
                "base_arbitro": base_arbitro, "fattori": fattori, "mercato": info_mercato}


# ---------------------------------------------------------------- combinazione con le quote di mercato

def matrice_dc(lh: float, la: float, rho: float, n: int = 10):
    ph, pa = pmf_poisson(lh, n), pmf_poisson(la, n)
    M = [[ph[i] * pa[j] * _tau(i, j, lh, la, rho) for j in range(n + 1)] for i in range(n + 1)]
    tot = sum(map(sum, M))
    return [[v / tot for v in riga] for riga in M]


def probabilita_base(M) -> dict:
    """1X2, Over 2.5 e Goal dalla matrice dei risultati."""
    n = len(M)
    p1 = px = over = gg = 0.0
    for i in range(n):
        for j in range(n):
            v = M[i][j]
            if i > j:
                p1 += v
            elif i == j:
                px += v
            if i + j >= 3:
                over += v
            if i > 0 and j > 0:
                gg += v
    return {"1X2": [p1, px, 1 - p1 - px], "over25": over, "gg": gg}


def combina(p_mod: list[float], p_merc: list[float], peso_mercato: float) -> list[float]:
    """Media geometrica pesata (pooling log-lineare) di due distribuzioni di probabilità."""
    if peso_mercato <= 0:
        return list(p_mod)
    if peso_mercato >= 1:
        return list(p_merc)
    v = [max(a, 1e-9) ** (1 - peso_mercato) * max(b, 1e-9) ** peso_mercato for a, b in zip(p_mod, p_merc)]
    s = sum(v)
    return [x / s for x in v]


def lambda_da_probabilita(obiettivo_1x2: list[float], obiettivo_over: float | None, rho: float,
                          lh: float, la: float, iterazioni: int = 12) -> tuple[float, float]:
    """Gol attesi (casa, ospite) che riproducono al meglio 1X2 e Over 2.5 obiettivo
    (minimi quadrati con Gauss-Newton su log-lambda)."""
    def residui(a, b):
        pb = probabilita_base(matrice_dc(math.exp(a), math.exp(b), rho))
        r = [pb["1X2"][0] - obiettivo_1x2[0], pb["1X2"][2] - obiettivo_1x2[2]]
        if obiettivo_over is not None:
            r.append(pb["over25"] - obiettivo_over)
        return r

    a, b = math.log(max(lh, 0.05)), math.log(max(la, 0.05))
    eps = 1e-4
    for _ in range(iterazioni):
        r0 = residui(a, b)
        ra, rb = residui(a + eps, b), residui(a, b + eps)
        ja = [(x - y) / eps for x, y in zip(ra, r0)]
        jb = [(x - y) / eps for x, y in zip(rb, r0)]
        # equazioni normali 2x2
        saa = sum(x * x for x in ja) + 1e-9
        sbb = sum(x * x for x in jb) + 1e-9
        sab = sum(x * y for x, y in zip(ja, jb))
        ga = sum(x * y for x, y in zip(ja, r0))
        gb = sum(x * y for x, y in zip(jb, r0))
        det = saa * sbb - sab * sab
        if abs(det) < 1e-14:
            break
        da = -(sbb * ga - sab * gb) / det
        db = -(saa * gb - sab * ga) / det
        da, db = max(-1.0, min(1.0, da)), max(-1.0, min(1.0, db))
        a, b = a + da, b + db
        if abs(da) < 1e-5 and abs(db) < 1e-5:
            break
    return math.exp(a), math.exp(b)


def adatta_1x2(M, obiettivo_1x2: list[float]):
    """Riscala i risultati vittoria casa / pareggio / vittoria ospite perché l'1X2 coincida
    esattamente con l'obiettivo (il modello a due parametri sottostima un po' i pareggi)."""
    pb = probabilita_base(M)["1X2"]
    f = [t / max(p, 1e-9) for t, p in zip(obiettivo_1x2, pb)]
    n = len(M)
    return [[M[i][j] * (f[0] if i > j else f[1] if i == j else f[2]) for j in range(n)] for i in range(n)]


def _tau(x, y, lh, la, rho):
    if x == 0 and y == 0:
        return 1 - lh * la * rho
    if x == 0 and y == 1:
        return 1 + lh * rho
    if x == 1 and y == 0:
        return 1 + la * rho
    if x == 1 and y == 1:
        return 1 - rho
    return 1.0


# ---------------------------------------------------------------- mercati

def _fmt(x: float) -> str:
    return f"{x:g}"


def mercati_gol(M) -> list[list]:
    n = len(M)
    p1 = sum(M[i][j] for i in range(n) for j in range(n) if i > j)
    px = sum(M[i][i] for i in range(n))
    p2 = 1 - p1 - px
    tot = [0.0] * (2 * n)
    casa = [0.0] * n
    osp = [0.0] * n
    gg = 0.0
    for i in range(n):
        for j in range(n):
            tot[i + j] += M[i][j]
            casa[i] += M[i][j]
            osp[j] += M[i][j]
            if i > 0 and j > 0:
                gg += M[i][j]
    out = [
        ["1X2:1", "Esito", "1X2", "1", p1],
        ["1X2:X", "Esito", "1X2", "X", px],
        ["1X2:2", "Esito", "1X2", "2", p2],
        ["DC:1X", "Esito", "Doppia chance", "1X", p1 + px],
        ["DC:12", "Esito", "Doppia chance", "12", p1 + p2],
        ["DC:X2", "Esito", "Doppia chance", "X2", px + p2],
    ]
    for linea in (0.5, 1.5, 2.5, 3.5, 4.5, 5.5):
        po = p_over(tot, linea)
        out.append([f"OU:O:{linea}", "Gol", "Under/Over", f"Over {linea}", po])
        out.append([f"OU:U:{linea}", "Gol", "Under/Over", f"Under {linea}", 1 - po])
    out.append(["GG:S", "Gol", "Goal/No Goal", "Goal", gg])
    out.append(["GG:N", "Gol", "Goal/No Goal", "No Goal", 1 - gg])
    for a, b in ((1, 2), (1, 3), (1, 4), (1, 5), (2, 3), (2, 4), (2, 5), (2, 6), (3, 4), (3, 5), (3, 6), (4, 6)):
        out.append([f"MG:{a}-{b}", "Gol", "Multigol", f"Multigol {a}-{b}", sum(tot[a:b + 1])])
    for nome, chiave, dist in (("Casa", "C", casa), ("Ospite", "A", osp)):
        for a, b in ((1, 2), (1, 3), (2, 3)):
            out.append([f"MG{chiave}:{a}-{b}", "Gol", f"Multigol {nome.lower()}", f"{nome} {a}-{b}", sum(dist[a:b + 1])])
        for linea in (0.5, 1.5, 2.5):
            po = p_over(dist, linea)
            out.append([f"TG{chiave}:O:{linea}", "Gol", f"Gol {nome.lower()}", f"{nome} Over {linea}", po])
            out.append([f"TG{chiave}:U:{linea}", "Gol", f"Gol {nome.lower()}", f"{nome} Under {linea}", 1 - po])
    pari = sum(tot[0::2])
    out.append(["PD:P", "Gol", "Pari/Dispari", "Pari", pari])
    out.append(["PD:D", "Gol", "Pari/Dispari", "Dispari", 1 - pari])
    esatti = sorted(((M[i][j], i, j) for i in range(7) for j in range(7)), reverse=True)[:12]
    for pr, i, j in esatti:
        out.append([f"CS:{i}-{j}", "Gol", "Risultato esatto", f"{i}-{j}", pr])

    def esito_ok(e, i, j):
        return {"1": i > j, "X": i == j, "2": i < j, "1X": i >= j, "X2": i <= j, "12": i != j}[e]

    cond = {
        "O1.5": lambda i, j: i + j >= 2, "U2.5": lambda i, j: i + j <= 2,
        "O2.5": lambda i, j: i + j >= 3, "U3.5": lambda i, j: i + j <= 3,
        "GG": lambda i, j: i > 0 and j > 0, "NG": lambda i, j: i == 0 or j == 0,
    }
    nomi_cond = {"O1.5": "Over 1.5", "U2.5": "Under 2.5", "O2.5": "Over 2.5", "U3.5": "Under 3.5", "GG": "Goal", "NG": "No Goal"}
    for e in ("1", "X", "2", "1X", "X2", "12"):
        for c, f in cond.items():
            pr = sum(M[i][j] for i in range(n) for j in range(n) if esito_ok(e, i, j) and f(i, j))
            sotto = "Esito + Goal/No Goal" if c in ("GG", "NG") else "Esito + Under/Over"
            out.append([f"CB:{e}:{c}", "Combo", sotto, f"{e} + {nomi_cond[c]}", pr])
    return [[k, g, s, l, round(min(max(p, 0.0), 1.0), 4)] for k, g, s, l, p in out]


def _linee(media: float, sd: float, per_lato: int) -> list[float]:
    passo = 1 if sd < 4.5 else 2
    centro = math.floor(media) + 0.5
    return [centro + i * passo for i in range(-per_lato, per_lato + 1) if centro + i * passo > 0]


def mercati_statistica(s: str, eh: float, ea: float, inv_r: float) -> list[list]:
    nome = config.STATISTICHE[s]["nome"]
    ph = pmf_negbin(eh, inv_r, n_max(eh, inv_r))
    pa = pmf_negbin(ea, inv_r, n_max(ea, inv_r))
    tot = convoluzione(ph, pa)
    out = []
    sd_tot = math.sqrt(eh + ea + (eh * eh + ea * ea) * inv_r)
    for linea in _linee(eh + ea, sd_tot, 4):
        po = p_over(tot, linea)
        out.append([f"S:{s}:T:O:{_fmt(linea)}", nome, "Totale", f"Over {_fmt(linea)}", po])
        out.append([f"S:{s}:T:U:{_fmt(linea)}", nome, "Totale", f"Under {_fmt(linea)}", 1 - po])
    for lato, chiave, media, dist in (("Casa", "C", eh, ph), ("Ospite", "A", ea, pa)):
        sd = math.sqrt(media + media * media * inv_r)
        for linea in _linee(media, sd, 2):
            po = p_over(dist, linea)
            out.append([f"S:{s}:{chiave}:O:{_fmt(linea)}", nome, lato, f"{lato} Over {_fmt(linea)}", po])
            out.append([f"S:{s}:{chiave}:U:{_fmt(linea)}", nome, lato, f"{lato} Under {_fmt(linea)}", 1 - po])
    p1 = px = 0.0
    cum_a = 0.0
    for i, x in enumerate(ph):
        if i < len(pa):
            px += x * pa[i]
        p1 += x * cum_a
        cum_a += pa[i] if i < len(pa) else 0.0
    p2 = 1 - p1 - px
    for e, pr in (("1", p1), ("X", px), ("2", p2)):
        out.append([f"S:{s}:X:{e}", nome, f"1X2 {nome.lower()}", e, pr])
    return [[k, g, so, l, round(min(max(p, 0.0), 1.0), 4)] for k, g, so, l, p in out]


# ---------------------------------------------------------------- esito di un mercato (per la verifica)

def esito_mercato(chiave: str, p: dict) -> bool | None:
    parti = chiave.split(":")
    hg, ag = p.get("gol_casa"), p.get("gol_ospite")
    if hg is None or ag is None:
        return None
    hg, ag = int(hg), int(ag)
    t = parti[0]
    esiti = {"1": hg > ag, "X": hg == ag, "2": hg < ag, "1X": hg >= ag, "X2": hg <= ag, "12": hg != ag}
    if t in ("1X2", "DC"):
        return esiti[parti[1]]
    if t == "OU":
        return (hg + ag > float(parti[2])) == (parti[1] == "O")
    if t == "GG":
        return (hg > 0 and ag > 0) == (parti[1] == "S")
    if t.startswith("MG"):
        a, b = map(int, parti[1].split("-"))
        v = {"MG": hg + ag, "MGC": hg, "MGA": ag}[t]
        return a <= v <= b
    if t in ("TGC", "TGA"):
        v = hg if t == "TGC" else ag
        return (v > float(parti[2])) == (parti[1] == "O")
    if t == "PD":
        return ((hg + ag) % 2 == 0) == (parti[1] == "P")
    if t == "CS":
        return f"{hg}-{ag}" == parti[1]
    if t == "CB":
        c = parti[2]
        cond = {"O1.5": hg + ag >= 2, "U2.5": hg + ag <= 2, "O2.5": hg + ag >= 3,
                "U3.5": hg + ag <= 3, "GG": hg > 0 and ag > 0, "NG": hg == 0 or ag == 0}[c]
        return esiti[parti[1]] and cond
    if t == "S":
        s = parti[1]
        sc, so = p.get("stat_casa", {}).get(s), p.get("stat_ospite", {}).get(s)
        if sc is None or so is None:
            return None
        if parti[2] == "X":
            return {"1": sc > so, "X": sc == so, "2": sc < so}[parti[3]]
        v = {"T": sc + so, "C": sc, "A": so}[parti[2]]
        return (v > float(parti[4])) == (parti[3] == "O")
    return None
