"""Configurazione dell'app Pronostici Calcio."""
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
CACHE_DIR = DATA_DIR / "cache"
WEB_DIR = BASE_DIR / "web"

PORTA = 8765

# Competizioni mostrate nel calendario (slug ESPN -> nome)
COMPETIZIONI = {
    "ita.1": "Serie A",
    "ita.2": "Serie B",
    "eng.1": "Premier League",
    "esp.1": "La Liga",
    "ger.1": "Bundesliga",
    "fra.1": "Ligue 1",
    "uefa.champions": "Champions League",
    "uefa.europa": "Europa League",
}

# Competizioni usate SOLO come dati per stimare meglio le squadre
# (neopromosse e squadre straniere nelle coppe europee)
SOLO_DATI = [
    "eng.2", "esp.2", "ger.2", "fra.2",
    "por.1", "ned.1", "bel.1", "tur.1", "sco.1", "aut.1",
    "gre.1", "den.1", "nor.1", "swe.1",
    "uefa.europa.conf",
]

COPPE = {"uefa.champions", "uefa.europa", "uefa.europa.conf"}

# Primo mese di dati scaricati (stagione precedente inclusa)
MESE_INIZIO = (2025, 7)

# Giorni di calendario futuri per cui calcolare i pronostici
GIORNI_CALENDARIO = 14

# Ogni quante ore il server aggiorna da solo i dati
ORE_AUTO_AGGIORNAMENTO = 3

# Quote di mercato (football-data.co.uk) combinate con il modello per esito e gol.
# Verifica 2026-12-02 su 1528 partite di campionato (taratura.py --mercato): 90% quota media
# dei bookmaker + 10% modello è la combinazione più precisa su 1X2, Under/Over, Goal/No Goal.
MERCATO = {"fonte": "media", "peso": 0.9}

# Parametri del modello per ogni statistica (tarati con taratura.py).
# Tutti i "k" sono partite virtuali neutre: più sono alti, più il fattore resta vicino alla media.
#   emivita        = giorni dopo cui una partita pesa la metà
#   k_squadra      = freno sul livello attacco/difesa della squadra
#   k_casa         = freno sul fattore casa specifico della squadra (None = non usato)
#   forma_emivita  = giorni dopo cui una partita pesa la metà nel calcolo della forma
#   k_forma        = freno sul fattore forma (None = non usato)
#   k_arbitro      = freno sul fattore arbitro (None = non usato)
#   peso_tiri_porta (solo gol) = quota del modello gol che arriva dai tiri in porta
# Taratura 2026-12-01 (26 settimane, 1809 partite di prova, parate ufficiali): il fattore casa
# specifico peggiora tutte le statistiche; la forma aiuta solo tiri e falli (in versione leggera);
# l'arbitro aiuta cartellini e falli.
STATISTICHE = {
    "gol":        {"nome": "Gol", "emivita": 584, "k_squadra": 3.6, "k_casa": None,
                   "forma_emivita": 28, "k_forma": None, "k_arbitro": None, "peso_tiri_porta": 0.65},
    "corner":     {"nome": "Corner", "emivita": 365, "k_squadra": 12, "k_casa": None,
                   "forma_emivita": 28, "k_forma": None, "k_arbitro": None},
    "cartellini": {"nome": "Cartellini", "emivita": 300, "k_squadra": 20.4, "k_casa": None,
                   "forma_emivita": 28, "k_forma": None, "k_arbitro": 10},
    "tiri":       {"nome": "Tiri", "emivita": 300, "k_squadra": 10.2, "k_casa": None,
                   "forma_emivita": 35, "k_forma": 30, "k_arbitro": None},
    "tiri_porta": {"nome": "Tiri in porta", "emivita": 200, "k_squadra": 6, "k_casa": None,
                   "forma_emivita": 28, "k_forma": None, "k_arbitro": None},
    "parate":     {"nome": "Parate", "emivita": 320, "k_squadra": 20.4, "k_casa": None,
                   "forma_emivita": 28, "k_forma": None, "k_arbitro": None},
    "falli":      {"nome": "Falli", "emivita": 120, "k_squadra": 6, "k_casa": None,
                   "forma_emivita": 35, "k_forma": 30, "k_arbitro": 10},
}

USER_AGENT = "Mozilla/5.0 (app personale statistiche calcio)"
