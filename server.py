"""Server locale dell'app: serve l'interfaccia web (PC e telefono sulla stessa rete Wi-Fi)
e aggiorna i dati da solo ogni qualche ora."""
from __future__ import annotations

import gzip
import json
import mimetypes
import socket
import sys
import threading
import time
import traceback
import webbrowser
from collections import deque
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

import aggiorna
import config
import modello

FILE_DATI = {"/data/pronostici.json": "pronostici.json", "/data/affidabilita.json": "affidabilita.json",
             "/data/stato.json": "stato.json"}
FILE_QUOTE = config.DATA_DIR / "quote.json"

stato = {"in_corso": False, "errore": None, "inizio": None}
log_righe: deque[str] = deque(maxlen=60)
lock_agg = threading.Lock()
lock_quote = threading.Lock()


def log(msg: str) -> None:
    riga = f"[{datetime.now().strftime('%H:%M:%S')}] {msg}"
    log_righe.append(riga)
    print(riga, flush=True)


def ip_locali() -> list[str]:
    ips = set()
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))  # nessun pacchetto inviato: serve solo a leggere l'IP locale
        ips.add(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except OSError:
        pass
    return sorted(ip for ip in ips if not ip.startswith("127.") and not ip.startswith("169.254."))


# ------------------------------------------------------------------ aggiornamento dati

def _esegui_aggiornamento() -> None:
    try:
        stato["errore"] = None
        aggiorna.esegui(log=log)
    except Exception as e:
        stato["errore"] = str(e)
        log(f"ERRORE aggiornamento: {e}")
        traceback.print_exc()
    finally:
        stato["in_corso"] = False
        lock_agg.release()


def avvia_aggiornamento() -> bool:
    if not lock_agg.acquire(blocking=False):
        return False
    stato["in_corso"] = True
    stato["inizio"] = datetime.now(timezone.utc).isoformat()
    threading.Thread(target=_esegui_aggiornamento, daemon=True).start()
    return True


def dati_vecchi() -> bool:
    f = config.DATA_DIR / "pronostici.json"
    if not f.exists():
        return True
    try:
        d = json.loads(f.read_text(encoding="utf-8"))
        generato = datetime.fromisoformat(d["generato"])
        fino_a = datetime.fromisoformat(d["dati_fino_a"])
    except Exception:
        return True
    ora = datetime.now(timezone.utc)
    if ora - generato > timedelta(hours=config.ORE_AUTO_AGGIORNAMENTO):
        return True
    return modello.mezzanotte_roma_utc(ora) > fino_a  # è iniziato un nuovo giorno


def ciclo_automatico() -> None:
    while True:
        if dati_vecchi() and not stato["in_corso"]:
            log("Aggiornamento automatico dei dati...")
            avvia_aggiornamento()
        time.sleep(600)


# ------------------------------------------------------------------ quote inserite

def leggi_quote() -> dict:
    try:
        return json.loads(FILE_QUOTE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def salva_quota(chiave: str, valori: dict) -> dict:
    with lock_quote:
        q = leggi_quote()
        voce = q.get(chiave, {})
        for book in ("sisal", "eplay"):
            if book in valori:
                v = valori[book]
                if v is None or v == "":
                    voce.pop(book, None)
                else:
                    v = float(v)
                    if not (1.0 < v < 1000):
                        raise ValueError("quota non valida")
                    voce[book] = round(v, 2)
        if "arbitro" in valori:  # arbitro scelto a mano per la partita
            a = valori["arbitro"]
            if not a:
                voce.pop("arbitro", None)
            else:
                a = str(a).strip()
                if len(a) > 80:
                    raise ValueError("nome arbitro troppo lungo")
                voce["arbitro"] = a
        if voce.get("sisal") or voce.get("eplay") or voce.get("arbitro"):
            voce["t"] = datetime.now(timezone.utc).isoformat()
            q[chiave] = voce
        else:
            q.pop(chiave, None)
        # tieni solo le quote degli ultimi 30 giorni
        limite = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
        q = {k: v for k, v in q.items() if v.get("t", "") >= limite}
        config.DATA_DIR.mkdir(parents=True, exist_ok=True)
        tmp = FILE_QUOTE.with_suffix(".tmp")
        tmp.write_text(json.dumps(q, ensure_ascii=False), encoding="utf-8")
        tmp.replace(FILE_QUOTE)
        return q


# ------------------------------------------------------------------ HTTP

class Gestore(BaseHTTPRequestHandler):
    server_version = "PronosticiCalcio/1.0"

    def log_message(self, fmt, *args):  # niente log per ogni richiesta
        pass

    def _invia(self, codice: int, corpo: bytes, tipo: str, cache: bool = False):
        if len(corpo) > 1024 and "gzip" in self.headers.get("Accept-Encoding", ""):
            corpo = gzip.compress(corpo, 6)
            gz = True
        else:
            gz = False
        self.send_response(codice)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(corpo)))
        self.send_header("Cache-Control", "max-age=300" if cache else "no-store")
        if gz:
            self.send_header("Content-Encoding", "gzip")
        self.end_headers()
        self.wfile.write(corpo)

    def _json(self, dati, codice=200):
        self._invia(codice, json.dumps(dati, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def do_GET(self):
        percorso = urlparse(self.path).path
        if percorso == "/api/stato":
            f = config.DATA_DIR / "pronostici.json"
            generato = None
            if f.exists():
                generato = datetime.fromtimestamp(f.stat().st_mtime, timezone.utc).isoformat()
            return self._json({
                "in_corso": stato["in_corso"], "errore": stato["errore"], "ultimo": generato,
                "log": list(log_righe)[-15:],
                "indirizzi": [f"http://{ip}:{config.PORTA}" for ip in ip_locali()],
            })
        if percorso == "/api/quote":
            return self._json(leggi_quote())
        if percorso in FILE_DATI:
            f = config.DATA_DIR / FILE_DATI[percorso]
            if not f.exists():
                return self._json({"errore": "dati non ancora pronti"}, 404)
            return self._invia(200, f.read_bytes(), "application/json; charset=utf-8")
        if percorso == "/":
            percorso = "/index.html"
        f = (config.WEB_DIR / percorso.lstrip("/")).resolve()
        if config.WEB_DIR.resolve() not in f.parents or not f.is_file():
            return self._invia(404, b"Non trovato", "text/plain; charset=utf-8")
        tipo = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
        if tipo.startswith("text/") or tipo in ("application/javascript", "application/json", "image/svg+xml"):
            tipo += "; charset=utf-8"
        self._invia(200, f.read_bytes(), tipo)

    def do_POST(self):
        percorso = urlparse(self.path).path
        lunghezza = int(self.headers.get("Content-Length", 0) or 0)
        if lunghezza > 10_000:
            return self._json({"errore": "richiesta troppo grande"}, 413)
        corpo = self.rfile.read(lunghezza) if lunghezza else b""
        if percorso == "/api/aggiorna":
            avviato = avvia_aggiornamento()
            return self._json({"avviato": avviato, "in_corso": True}, 202)
        if percorso == "/api/quote":
            try:
                d = json.loads(corpo or b"{}")
                chiave = str(d.get("chiave", ""))
                if not chiave or len(chiave) > 120:
                    raise ValueError("chiave non valida")
                salva_quota(chiave, d)
                return self._json({"ok": True})
            except (ValueError, TypeError, json.JSONDecodeError) as e:
                return self._json({"errore": str(e)}, 400)
        return self._json({"errore": "non trovato"}, 404)


def main():
    mimetypes.add_type("application/manifest+json", ".webmanifest")
    mimetypes.add_type("application/javascript", ".js")
    try:
        httpd = ThreadingHTTPServer(("0.0.0.0", config.PORTA), Gestore)
    except OSError:
        print(f"La porta {config.PORTA} è già in uso: probabilmente l'app è già aperta.")
        webbrowser.open(f"http://localhost:{config.PORTA}")
        return
    print("=" * 60)
    print(" PRONOSTICI CALCIO")
    print(f" Sul PC:       http://localhost:{config.PORTA}")
    for ip in ip_locali():
        print(f" Sul telefono: http://{ip}:{config.PORTA}   (stessa rete Wi-Fi)")
    print(" Per chiudere l'app chiudi questa finestra.")
    print("=" * 60, flush=True)
    threading.Thread(target=ciclo_automatico, daemon=True).start()
    if "--no-browser" not in sys.argv:
        threading.Timer(1.0, lambda: webbrowser.open(f"http://localhost:{config.PORTA}")).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
