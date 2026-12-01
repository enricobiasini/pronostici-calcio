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

# Parametri del modello per ogni statistica:
#   emivita = giorni dopo cui una partita pesa la metà
#   k_squadra = "partite virtuali" di prior verso la media del campionato
STATISTICHE = {
    "gol":      {"nome": "Gol",           "emivita": 200, "k_squadra": 8},
    "corner":   {"nome": "Corner",        "emivita": 150, "k_squadra": 6},
    "cartellini": {"nome": "Cartellini",  "emivita": 150, "k_squadra": 15},
    "tiri":     {"nome": "Tiri",          "emivita": 150, "k_squadra": 4},
    "tiri_porta": {"nome": "Tiri in porta", "emivita": 150, "k_squadra": 6},
    "parate":   {"nome": "Parate",        "emivita": 150, "k_squadra": 8},
    "falli":    {"nome": "Falli",         "emivita": 150, "k_squadra": 5},
}

# Quota del modello gol che arriva dai tiri in porta (riduce il "rumore" dei gol)
PESO_TIRI_PORTA_SU_GOL = 0.3

USER_AGENT = "Mozilla/5.0 (app personale statistiche calcio)"
