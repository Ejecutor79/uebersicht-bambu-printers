#!/usr/bin/env python3
"""bambu_stato.py — read-only status service for Bambu Lab printers on the local network (LAN).
Servizio di stato in sola lettura per stampanti Bambu Lab in rete locale.

EN  Keeps an MQTT/TLS connection (port 8883, user "bblp" + LAN access code) to each printer and
    publishes a JSON summary over HTTP, used by the Übersicht widget BambuPrinters.widget.
    Tested on H2C and P2S; should work with any Bambu printer that exposes LAN MQTT
    (X1, P1, A1, H2D, H2S, P2S...). Python 3 standard library only. ffmpeg is optional (snapshots).
IT  Resta collegato via MQTT/TLS (porta 8883, utente "bblp" + codice di accesso LAN) a ogni stampante
    e pubblica un riepilogo JSON in HTTP, letto dal widget Übersicht BambuPrinters.widget.
    Provato su H2C e P2S. Solo libreria standard di Python 3. ffmpeg facoltativo (foto).

HTTP (default http://127.0.0.1:8901, see "ascolta" / "porta_http" in config.json):
  /stato.json   {"versione": ..., "stampanti": [summary, ...]}   <- used by the widget
  /grezzo.json  all raw data received, per printer (debug)
  /foto/<file>  latest camera snapshot (field "foto" of the summary)
  POST /riavvia (localhost only) exits; launchd restarts it

Snapshots / Foto: one every FOTO_MINUTI minutes while printing + one at the end, via RTSPS (port 322,
needs "LAN Mode Liveview" enabled on the printer) and ffmpeg.
IP changes (DHCP) are detected automatically from the printers' SSDP broadcasts on UDP 2021 and saved
to config.json. Read-only: the only message sent to the printer is the "pushall" status request.

Usage / Uso:
  python3 bambu_stato.py prova      connect, print the summary and exit (test)
  python3 bambu_stato.py servizio   run forever (for launchd)

config.json (same folder, keep it private: chmod 600) — see config.example.json:
  {"porta_http": 8901, "ascolta": "127.0.0.1", "lingua": "it",
   "stampanti": [{"nome": "H2C", "ip": "...", "seriale": "...", "codice": "..."}]}
HMS error texts: hms_it.json.gz (Italian) from the ha-bambulab project (MIT license).
"""
import gzip, json, os, re, socket, ssl, struct, subprocess, sys, threading, time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CARTELLA = os.path.dirname(os.path.abspath(__file__))
VERSIONE = "1.4.0"
FFMPEG = next((p for p in ("/opt/homebrew/bin/ffmpeg", "/usr/local/bin/ffmpeg", "/usr/bin/ffmpeg")
               if os.path.exists(p)), None)   # facoltativo / optional: only for camera snapshots
FOTO_MINUTI = 20                   # intervallo tra le foto durante la stampa
FOTO_DIR = os.path.join(CARTELLA, "foto")
FOTO_LARGHEZZA = 800               # pixel; la telecamera da' 1680-1920
_blocco_cfg = threading.Lock()

STATI = {"IDLE": "In attesa", "PREPARE": "Preparazione", "SLICING": "Preparazione", "RUNNING": "In stampa",
         "PAUSE": "In pausa", "FINISH": "Finita", "FAILED": "Fallita", "INIT": "Avvio", "OFFLINE": "Spenta"}


def log(*a):
    print(datetime.now().strftime("%H:%M:%S"), *a, flush=True)


def leggi_config():
    p = os.path.join(CARTELLA, "config.json")
    with open(p) as f:
        c = json.load(f)
    if "stampanti" not in c:                      # vecchio formato a una sola stampante
        c = {"porta_http": c.get("porta_http", 8901), "stampanti": [dict(c, nome=c.get("nome", "H2C"))]}
    if not c["stampanti"]:
        raise SystemExit("config.json: nessuna stampante")
    for st in c["stampanti"]:
        for k in ("nome", "ip", "seriale", "codice"):
            if not st.get(k):
                raise SystemExit(f"config.json: manca '{k}' per la stampante {st.get('nome', '?')}")
    c.setdefault("porta_http", 8901)
    return c


def salva_ip(nome, ip):
    """Aggiorna l'IP di una stampante in config.json (file leggibile solo dal proprietario)."""
    p = os.path.join(CARTELLA, "config.json")
    with _blocco_cfg:
        try:
            with open(p) as f:
                c = json.load(f)
            for st in c.get("stampanti", []):
                if st.get("nome") == nome:
                    st["ip"] = ip
            tmp = p + ".tmp"
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w") as f:
                json.dump(c, f, indent=2, ensure_ascii=False)
            os.replace(tmp, p)
        except (OSError, ValueError) as e:
            log("non riesco a salvare il nuovo IP:", e)


def leggi_annuncio(dati, mittente):
    """Annuncio SSDP di una stampante Bambu -> (numero di serie, ip) oppure None."""
    campi = {}
    for riga in dati.decode("utf-8", "replace").splitlines():
        if ":" in riga:
            k, v = riga.split(":", 1)
            campi[k.strip().lower()] = v.strip()
    if "bambulab" not in campi.get("nt", "") + campi.get("st", "") or not campi.get("usn"):
        return None
    return campi["usn"].upper(), campi.get("location") or mittente[0]


def socket_annunci():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    if hasattr(socket, "SO_REUSEPORT"):
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
    s.bind(("", 2021))
    return s


def ascolta_annunci(stampanti):
    per_serie = {st.cfg["seriale"].upper(): st for st in stampanti}
    try:
        s = socket_annunci()
    except OSError as e:
        log("ricerca automatica degli IP non disponibile (porta UDP 2021):", e)
        return
    while True:
        try:
            dati, mitt = s.recvfrom(4096)
        except OSError:
            time.sleep(5)
            continue
        a = leggi_annuncio(dati, mitt)
        if a and a[0] in per_serie:
            per_serie[a[0]].nuovo_ip(a[1])


def cerca_ip(seriale, secondi=8):
    """Aspetta l'annuncio di una stampante e ne restituisce l'IP (per la prova)."""
    try:
        s = socket_annunci()
    except OSError:
        return None
    s.settimeout(1)
    fine = time.time() + secondi
    try:
        while time.time() < fine:
            try:
                dati, mitt = s.recvfrom(4096)
            except socket.timeout:
                continue
            a = leggi_annuncio(dati, mitt)
            if a and a[0] == seriale.upper():
                return a[1]
    finally:
        s.close()
    return None


# ---------------- MQTT 3.1.1 minimo (solo quello che serve) ----------------
def _stringa(s):
    b = s.encode()
    return struct.pack("!H", len(b)) + b


def _lunghezza(n):
    out = bytearray()
    while True:
        d, n = n % 128, n // 128
        out.append(d | (0x80 if n else 0))
        if not n:
            return bytes(out)


def _pacchetto(tipo, corpo):
    return bytes([tipo]) + _lunghezza(len(corpo)) + corpo


class Mqtt:
    def __init__(self, ip, utente, password, porta=8883, cid=None):
        ctx = ssl.create_default_context()
        ctx.check_hostname = False          # certificato della stampante autofirmato: rete locale
        ctx.verify_mode = ssl.CERT_NONE
        try:
            raw = socket.create_connection((ip, porta), timeout=10)
        except (ConnectionRefusedError, socket.timeout, OSError) as e:
            raise ConnectionError(f"stampante non raggiungibile a {ip} (spenta, IP cambiato o fuori rete): {e}")
        self.s = ctx.wrap_socket(raw, server_hostname=ip)
        self.s.settimeout(5)
        self.pid = 0
        cid = cid or f"bambu-stato-{os.getpid()}"
        corpo = _stringa("MQTT") + bytes([4, 0xC2]) + struct.pack("!H", 60) + _stringa(cid) + _stringa(utente) + _stringa(password)
        self.s.sendall(_pacchetto(0x10, corpo))
        tipo, dati = self.leggi()
        if tipo != 0x20 or len(dati) < 2:
            raise ConnectionError("risposta inattesa alla connessione")
        if dati[1] != 0:
            motivi = {4: "codice di accesso errato", 5: "non autorizzato"}
            raise ConnectionError(f"connessione rifiutata: {motivi.get(dati[1], dati[1])}")

    def _esatti(self, n):
        buf = b""
        while len(buf) < n:
            parte = self.s.recv(n - len(buf))
            if not parte:
                raise ConnectionError("collegamento chiuso dalla stampante")
            buf += parte
        return buf

    def leggi(self):
        primo = self._esatti(1)[0]
        mult, n = 1, 0
        while True:
            b = self._esatti(1)[0]
            n += (b & 0x7F) * mult
            if not b & 0x80:
                break
            mult *= 128
        return primo & 0xF0, self._esatti(n) if n else b""

    def iscrivi(self, topic):
        self.pid += 1
        self.s.sendall(_pacchetto(0x82, struct.pack("!H", self.pid) + _stringa(topic) + b"\x00"))

    def pubblica(self, topic, testo):
        self.s.sendall(_pacchetto(0x30, _stringa(topic) + testo.encode()))

    def ping(self):
        self.s.sendall(b"\xC0\x00")

    def chiudi(self):
        try:
            self.s.sendall(b"\xE0\x00")
            self.s.close()
        except OSError:
            pass


# ---------------- stato ----------------
def unisci(dst, src):
    """Gli aggiornamenti della stampante sono parziali: li unisce allo stato già noto."""
    for k, v in src.items():
        if isinstance(v, dict) and isinstance(dst.get(k), dict):
            unisci(dst[k], v)
        elif (isinstance(v, list) and isinstance(dst.get(k), list) and v and dst[k]
              and all(isinstance(x, dict) and "id" in x for x in v + dst[k])):
            per_id = {x["id"]: x for x in dst[k]}
            for x in v:
                if x["id"] in per_id:
                    unisci(per_id[x["id"]], x)
                else:
                    dst[k].append(x)
        else:
            dst[k] = v


_testi = None


LINGUA = "it"                      # "it" = testi errori HMS in italiano; altro = solo codice


def testo_errore(tipo, codice):
    global _testi
    if LINGUA != "it":
        return ""
    if _testi is None:
        try:
            _testi = json.load(gzip.open(os.path.join(CARTELLA, "hms_it.json.gz")))
        except OSError:
            _testi = {}
    voce = _testi.get(tipo, {}).get(codice)
    if not voce:
        return ""
    for preferito in ("H2D", "H2S"):
        for msg, modelli in voce.items():
            if preferito in modelli:
                return msg
    for msg, modelli in voce.items():
        if not modelli:
            return msg
    return next(iter(voce))


def _impacchettata(v):
    """Firmware recenti: parte bassa = valore attuale, parte alta = obiettivo."""
    return {"attuale": v & 0xFFFF, "obiettivo": (v >> 16) & 0xFFFF}


def riepilogo(nome_stampante, ip, grezzo, collegato, aggiornato, errore_collegamento):
    p = grezzo.get("print", {})
    dev = p.get("device", {})
    gstato = p.get("gcode_state", "")
    r = {"stampante": nome_stampante, "ip": ip, "collegato": collegato, "aggiornato": aggiornato,
         "errore_collegamento": errore_collegamento,
         "stato_codice": gstato, "stato": STATI.get(gstato, gstato or "Sconosciuto"),
         "nome": p.get("subtask_name", ""), "percentuale": p.get("mc_percent"),
         "minuti_rimanenti": p.get("mc_remaining_time"),
         "strato": p.get("layer_num"), "strati_totali": p.get("total_layer_num")}
    if r["minuti_rimanenti"] is not None and gstato in ("RUNNING", "PAUSE", "PREPARE") and aggiornato:
        r["fine_prevista"] = datetime.fromtimestamp(aggiornato + r["minuti_rimanenti"] * 60).strftime("%H:%M")
    # ugelli: sulle macchine a due ugelli id 0 = destro, id 1 = sinistro
    ugelli = []
    est = dev.get("extruder", {})
    for e in est.get("info", []) or []:
        if "temp" in e and e.get("id") in (0, 1):
            ugelli.append({"lato": "D" if e["id"] == 0 else "S", **_impacchettata(e["temp"])})
    if not ugelli and "nozzle_temper" in p:
        ugelli.append({"lato": "", "attuale": round(p["nozzle_temper"]), "obiettivo": round(p.get("nozzle_target_temper", 0))})
    if len(ugelli) == 1:
        ugelli[0]["lato"] = ""                     # ugello singolo (es. P2S)
    if "state" in est and len(ugelli) > 1:
        attivo = (est["state"] >> 4) & 0xF
        for u in ugelli:
            u["attivo"] = (u["lato"] == "D") == (attivo == 0)
    r["ugelli"] = sorted(ugelli, key=lambda u: u["lato"] != "S")
    if "temp" in dev.get("bed", {}).get("info", {}):
        r["piatto"] = _impacchettata(dev["bed"]["info"]["temp"])
    elif "bed_temper" in p:
        r["piatto"] = {"attuale": round(p["bed_temper"]), "obiettivo": round(p.get("bed_target_temper", 0))}
    if "temp" in dev.get("ctc", {}).get("info", {}):
        r["camera"] = _impacchettata(dev["ctc"]["info"]["temp"])
    elif "chamber_temper" in p:
        r["camera"] = {"attuale": round(p["chamber_temper"]), "obiettivo": 0}
    errori = []
    for h in p.get("hms", []) or []:
        a, c = h.get("attr", 0), h.get("code", 0)
        cod = f"{a >> 16:04X}{a & 0xFFFF:04X}{c >> 16:04X}{c & 0xFFFF:04X}"
        errori.append({"codice": "_".join(cod[i:i + 4] for i in range(0, 16, 4)), "testo": testo_errore("device_hms", cod)})
    pe = p.get("print_error") or 0
    if pe:
        cod = f"{pe >> 16:04X}{pe & 0xFFFF:04X}"
        errori.append({"codice": f"{cod[:4]}_{cod[4:]}", "testo": testo_errore("device_error", cod)})
    r["errori"] = errori
    return r


class Stampante:
    def __init__(self, cfg):
        self.cfg = cfg
        self.nome = cfg["nome"]
        self.grezzo = {}
        self.aggiornato = None
        self.collegato = False
        self.errore = ""
        self.lock = threading.Lock()
        self.mqtt = None
        self.sveglia = threading.Event()
        self.foto = None            # nome del file dell'ultima foto del lavoro in corso
        self.foto_lavoro = None     # lavoro a cui appartiene la foto
        self.foto_ora = 0.0
        self.prossimo_tentativo = 0.0

    def nuovo_ip(self, ip):
        if ip == self.cfg["ip"]:
            return
        log(self.nome, f"ha cambiato IP: {self.cfg['ip']} -> {ip}")
        self.cfg["ip"] = ip
        salva_ip(self.nome, ip)
        m = self.mqtt
        if m:                       # chiude il collegamento al vecchio IP: il ciclo si ricollega subito
            try:
                m.s.close()
            except OSError:
                pass
        self.sveglia.set()

    def riepilogo(self):
        with self.lock:
            r = riepilogo(self.nome, self.cfg["ip"], self.grezzo, self.collegato, self.aggiornato, self.errore)
        r["foto"] = self.foto
        r["foto_ora"] = int(self.foto_ora) if self.foto else None
        return r

    def scatta(self):
        """Una foto dalla telecamera in FOTO_DIR; ritorna il nome del file o None."""
        os.makedirs(FOTO_DIR, exist_ok=True)
        ora = time.time()
        nome = f"{self.nome}-{int(ora)}.jpg"
        dest = os.path.join(FOTO_DIR, nome)
        url = f"rtsps://bblp:{self.cfg['codice']}@{self.cfg['ip']}:322/streaming/live/1"
        try:
            r = subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-tls_verify", "0",
                                "-rtsp_transport", "tcp", "-i", url, "-frames:v", "1",
                                "-vf", f"scale={FOTO_LARGHEZZA}:-2", "-q:v", "5", "-y", dest],
                               capture_output=True, text=True, timeout=40)
            ok = r.returncode == 0 and os.path.getsize(dest) > 1000
            if not ok:
                log(self.nome, "foto non riuscita:", (r.stderr or "").replace(self.cfg["codice"], "***").strip()[-200:])
        except Exception as e:
            log(self.nome, "foto non riuscita:", type(e).__name__)
            ok = False
        if not ok:
            try: os.remove(dest)
            except OSError: pass
            return None
        for vecchia in os.listdir(FOTO_DIR):          # tiene solo l'ultima di questa stampante
            if vecchia.startswith(self.nome + "-") and vecchia != nome:
                try: os.remove(os.path.join(FOTO_DIR, vecchia))
                except OSError: pass
        return nome

    def ciclo_foto(self):
        """Ogni 30 s: se sta stampando e l'ultima foto ha piu' di FOTO_MINUTI minuti (o e' di un altro
        lavoro), ne scatta una; quando la stampa finisce o fallisce ne scatta un'ultima."""
        stato_prima = ""
        while True:
            time.sleep(30)
            try:
                with self.lock:
                    p = self.grezzo.get("print", {})
                    stato = p.get("gcode_state", "")
                    lavoro = (p.get("subtask_name", ""), p.get("gcode_start_time") or p.get("task_id"))
                    collegato = self.collegato
                if not collegato or not FFMPEG or not os.path.exists(FFMPEG):
                    continue
                in_stampa = stato in ("RUNNING", "PAUSE")
                appena_finita = stato in ("FINISH", "FAILED") and stato_prima in ("RUNNING", "PAUSE", "PREPARE")
                stato_prima = stato
                if lavoro != self.foto_lavoro and (in_stampa or appena_finita):
                    self.foto, self.foto_lavoro, self.foto_ora = None, lavoro, 0.0
                serve = appena_finita or (in_stampa and time.time() - self.foto_ora >= FOTO_MINUTI * 60)
                if serve and time.time() >= self.prossimo_tentativo:
                    nome = self.scatta()
                    if nome:
                        self.foto, self.foto_ora = nome, time.time()
                    else:
                        self.prossimo_tentativo = time.time() + 120     # telecamera occupata o spenta
            except Exception as e:
                log(self.nome, "ciclo foto:", e)

    def _ricevi(self, m, scadenza=None):
        ultimo_ping = time.time()
        while scadenza is None or time.time() < scadenza:
            if time.time() - ultimo_ping > 30:
                m.ping()
                ultimo_ping = time.time()
            try:
                tipo, dati = m.leggi()
            except socket.timeout:
                continue
            if tipo == 0x30:
                lt = struct.unpack("!H", dati[:2])[0]
                try:
                    msg = json.loads(dati[2 + lt:])
                except ValueError:
                    continue
                with self.lock:
                    unisci(self.grezzo, msg)
                    self.aggiornato = time.time()

    def collega(self):
        c = self.cfg
        m = Mqtt(c["ip"], "bblp", c["codice"], cid=f"bambu-stato-{c['seriale']}-{os.getpid()}")
        m.iscrivi(f"device/{c['seriale']}/report")
        m.pubblica(f"device/{c['seriale']}/request", json.dumps({"pushing": {"sequence_id": "0", "command": "pushall"}}))
        return m

    def ciclo(self):
        attesa = 5
        while True:
            m = None
            try:
                m = self.collega()
                self.mqtt = m
                with self.lock:
                    self.collegato, self.errore = True, ""
                log(self.nome, "collegata", self.cfg["ip"])
                attesa = 5
                self._ricevi(m)
            except Exception as e:  # rete, stampante spenta, codice errato
                with self.lock:
                    self.collegato, self.errore = False, str(e)
                log(self.nome, "scollegata:", e)
            finally:
                self.mqtt = None
                if m:
                    m.chiudi()
            if self.sveglia.wait(attesa):      # svegliato da un nuovo IP: riprova subito
                self.sveglia.clear()
                attesa = 5
            else:
                attesa = min(attesa * 2, 60)


def servi(stampanti, porta, indirizzo="127.0.0.1"):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            if self.path.startswith("/stato.json"):
                d = {"versione": VERSIONE, "stampanti": [st.riepilogo() for st in stampanti]}
                corpo, tipo = json.dumps(d, ensure_ascii=False).encode(), "application/json"
            elif self.path.startswith("/grezzo.json"):
                d = {}
                for st in stampanti:
                    with st.lock:
                        d[st.nome] = json.loads(json.dumps(st.grezzo))
                corpo, tipo = json.dumps(d, ensure_ascii=False, indent=1).encode(), "application/json"
            elif re.fullmatch(r"/foto/[A-Za-z0-9]+-\d+\.jpg", self.path):
                try:
                    with open(os.path.join(FOTO_DIR, self.path[len("/foto/"):]), "rb") as f:
                        corpo, tipo = f.read(), "image/jpeg"
                except OSError:
                    self.send_error(404)
                    return
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", tipo)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(corpo)

        def do_POST(self):
            if self.path == "/riavvia" and self.client_address[0] in ("127.0.0.1", "::1"):   # restart
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"ok")
                log("riavvio richiesto")
                threading.Timer(0.5, lambda: os._exit(0)).start()
            else:
                self.send_error(404)

    srv = ThreadingHTTPServer((indirizzo, porta), H)
    log(f"stato in JSON su http://{indirizzo}:{porta}/stato.json")
    srv.serve_forever()


def prova(st):
    """Ritorna True se va bene. Una stampante spenta non è un errore di configurazione."""
    print(f"\n=== {st.nome} ({st.cfg['ip']})")
    try:
        m = st.collega()
    except ConnectionError as e:
        if "rifiutata" in str(e):
            print(f"ERRORE: {e}")
            return False
        print(f"Non risponde a {st.cfg['ip']}: cerco il suo annuncio in rete...")
        ip = cerca_ip(st.cfg["seriale"])
        if not ip or ip == st.cfg["ip"]:
            print("Nessun annuncio: probabilmente è spenta. Il servizio la cercherà da solo quando si accende.")
            return True
        print(f"Trovata a {ip}: aggiorno config.json")
        st.cfg["ip"] = ip
        salva_ip(st.nome, ip)
        try:
            m = st.collega()
        except ConnectionError as e:
            print(f"ERRORE: {e}")
            return "rifiutata" not in str(e)
    st.collegato = True
    st._ricevi(m, scadenza=time.time() + 8)
    m.chiudi()
    if not st.grezzo:
        print("ERRORE: collegata, ma non ha mandato dati in 8 secondi. Controlla il numero di serie.")
        return False
    print(json.dumps(st.riepilogo(), ensure_ascii=False, indent=2))
    print(f"OK ({len(json.dumps(st.grezzo))} caratteri di dati ricevuti)")
    return True


def main():
    modo = sys.argv[1] if len(sys.argv) > 1 else "prova"
    global LINGUA
    cfg = leggi_config()
    LINGUA = cfg.get("lingua", "it")
    stampanti = [Stampante(c) for c in cfg["stampanti"]]
    if modo == "prova":
        esiti = [prova(st) for st in stampanti]
        if not all(esiti):
            raise SystemExit("\nCorreggi i dati in errore e rilancia.")
    elif modo == "servizio":
        for st in stampanti:
            threading.Thread(target=st.ciclo, daemon=True).start()
            threading.Thread(target=st.ciclo_foto, daemon=True).start()
        threading.Thread(target=ascolta_annunci, args=(stampanti,), daemon=True).start()
        servi(stampanti, int(cfg["porta_http"]), cfg.get("ascolta", "127.0.0.1"))
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
