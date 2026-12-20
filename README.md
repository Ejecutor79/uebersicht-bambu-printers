# Bambu Printers — Übersicht widget

Live status of your **Bambu Lab** 3D printers on the macOS desktop, read directly from the printers on your local network (no cloud, read-only).
*Stato in tempo reale delle stampanti 3D **Bambu Lab** sulla scrivania di macOS, letto direttamente dalle stampanti in rete locale (niente cloud, sola lettura). [Istruzioni in italiano più sotto](#italiano).*

![screenshot](screenshot.png)

- state (printing, paused, finished, failed, idle, off), progress %, estimated end time, layer, time left
- nozzle / bed / chamber temperatures; on dual-nozzle machines (H2C, H2D) the active nozzle is shown in bold
- HMS errors with code (Italian texts optional)
- optional camera snapshot thumbnail (every 20 min while printing + one at the end)
- any number of printers; printers that change IP (DHCP) are found again automatically
- English or Italian, automatically from the macOS language (other languages → English)

Tested on **H2C** and **P2S**. It uses the standard LAN MQTT interface, so it should work on the other Bambu models too (X1, P1, A1, H2D, H2S…): reports are welcome.

## How it works

```
printers ──MQTT/TLS 8883──▶ bambu_stato.py (service, Python 3) ──HTTP :8901──▶ fetch.sh ──▶ index.jsx (Übersicht)
```

The widget cannot keep an MQTT connection open by itself, so a small service (`bambu_stato.py`, Python 3 standard library only) stays connected to the printers and publishes a JSON summary on `http://127.0.0.1:8901/stato.json`. The widget polls it every 5 seconds through `fetch.sh`. The service can run on the same Mac as Übersicht (default) or on another always-on Mac of your network.

## Setup

### 1. Requirements
- macOS with [Übersicht](http://tracesof.net/uebersicht/)
- Python 3 (`python3 --version`; if missing: `xcode-select --install` or Homebrew)
- optional, for camera snapshots: ffmpeg (`brew install ffmpeg`)

### 2. Printer data
For each printer, on its touchscreen:
- **IP address** and **LAN access code**: *Settings → WLAN / Network* (the access code is the 8-character code shown there)
- **Serial number**: *Settings → Device*
- for snapshots: enable **LAN Mode Liveview** (*Settings → General / Network*, name varies by model)

If the connection test later says *connection refused / access code wrong*, check the access code first (it changes when you refresh it on the printer). On some recent firmware versions third-party LAN access may also need **LAN Only Mode** and **Developer Mode** enabled.

### 3. Install the widget
Download `BambuPrinters.widget.zip`, unzip it and move the `BambuPrinters.widget` folder into the Übersicht widgets folder (Übersicht menu → *Open Widgets Folder*), normally:
```
~/Library/Application Support/Übersicht/widgets/BambuPrinters.widget
```

### 4. Install the service
In Terminal, on the Mac that will talk to the printers:
```bash
bash "$HOME/Library/Application Support/Übersicht/widgets/BambuPrinters.widget/install-service.sh"
```
The script asks name, IP, serial number and access code of each printer (empty name = done), writes `config.json` (readable only by you), runs a connection test and installs a LaunchAgent that starts at login.
If macOS asks whether **Python may find devices on your local network**, click **Allow** (otherwise the service cannot reach the printers; you can change it later in *System Settings → Privacy & Security → Local Network*).

Files end up in `~/Library/Application Support/BambuStatus/` (`config.json`, `service.log`, `foto/`).

### 5. Configure the widget
Edit the top of the files inside `BambuPrinters.widget`:

| File | Setting | Meaning |
|---|---|---|
| `index.jsx` | `LINGUA` | `"auto"` (default) follows the first macOS language: Italian → Italian, anything else → English; or force `"it"` / `"en"` |
| `index.jsx` | `refreshFrequency` | polling interval in ms (default 5000) |
| `index.jsx` | `className` → `top`, `right`/`left`, `width` | position and size on the desktop |
| `fetch.sh` | `URL` | address of the service (default `http://127.0.0.1:8901`) |
| `fetch.sh` | `FALLBACK_URL`, `KEYCHAIN_ITEM` | optional second address with HTTP Basic auth from the Keychain (e.g. a reverse proxy to reach home from outside) |

`config.json` of the service (see `config.example.json`):

| Key | Default | Meaning |
|---|---|---|
| `porta_http` | `8901` | HTTP port of the service |
| `ascolta` | `"127.0.0.1"` | listen address. Use `"0.0.0.0"` only if the widget runs on **another** Mac (then set `URL` in `fetch.sh` to `http://ThatMac.local:8901`). The JSON contains no access codes, but anyone on your LAN could read the status. |
| `lingua` | `"it"` | `"it"` = Italian HMS error texts; anything else = error code only |
| `stampanti` | — | list of `{nome, ip, seriale, codice}` (name, IP, serial number, LAN access code) |

After editing `config.json`: `launchctl kickstart -k gui/$(id -u)/com.github.ejecutor79.bambustatus`

### Troubleshooting
- Test by hand: `python3 "$HOME/Library/Application Support/BambuStatus/bambu_stato.py" prova`
- Service log: `tail -f "$HOME/Library/Application Support/BambuStatus/service.log"`
- Service output: `curl -s http://127.0.0.1:8901/stato.json`
- Widget says *Status service unreachable*: the service is not running or `URL` in `fetch.sh` is wrong.
- Printer shown as *Off* although it is on: wrong IP/serial, or Local Network permission denied to Python.
- Uninstall the service:
  ```bash
  launchctl bootout gui/$(id -u)/com.github.ejecutor79.bambustatus
  rm ~/Library/LaunchAgents/com.github.ejecutor79.bambustatus.plist
  rm -r "$HOME/Library/Application Support/BambuStatus"
  ```

### Privacy & safety
The service only **reads**: the only message it sends to the printers is the standard `pushall` status request. Access codes stay in `config.json` (mode 600) and are never sent to the widget.

---

<a name="italiano"></a>
## Italiano

### Come funziona
Il widget non può tenere aperta una connessione MQTT, quindi un piccolo servizio (`bambu_stato.py`, solo libreria standard di Python 3) resta collegato alle stampanti e pubblica un riepilogo JSON su `http://127.0.0.1:8901/stato.json`; il widget lo legge ogni 5 secondi tramite `fetch.sh`. Il servizio può girare sullo stesso Mac di Übersicht (predefinito) o su un altro Mac sempre acceso della rete.

### Configurazione
1. **Requisiti**: macOS con Übersicht, Python 3 (`xcode-select --install` se manca), ffmpeg facoltativo per le foto (`brew install ffmpeg`).
2. **Dati delle stampanti** (dal touchscreen): IP e **codice di accesso LAN** in *Impostazioni → WLAN / Rete*, **numero di serie** in *Impostazioni → Dispositivo*. Per le foto attivare **LAN Mode Liveview**. Se la prova dice *codice di accesso errato*, ricontrollare il codice (cambia quando lo si rigenera); su alcuni firmware recenti può servire attivare anche **Solo LAN** e **Modalità sviluppatore**.
3. **Widget**: scompattare `BambuPrinters.widget.zip` e spostare la cartella `BambuPrinters.widget` nella cartella dei widget di Übersicht (menu di Übersicht → *Open Widgets Folder*).
4. **Servizio**: nel Terminale del Mac che parlerà con le stampanti
   ```bash
   bash "$HOME/Library/Application Support/Übersicht/widgets/BambuPrinters.widget/install-service.sh"
   ```
   Chiede nome, IP, numero di serie e codice di ciascuna stampante (nome vuoto = fine), scrive `config.json` (leggibile solo da te), fa una prova di collegamento e installa un LaunchAgent che parte all'accesso. Se macOS chiede di consentire a **Python** l'accesso alla **rete locale**, scegliere **Consenti** (si cambia poi in *Impostazioni di Sistema → Privacy e sicurezza → Rete locale*). I file finiscono in `~/Library/Application Support/BambuStatus/`.
5. **Personalizzazione**:
   - `index.jsx`: `LINGUA` (`"auto"` = come macOS: italiano se la prima lingua è l'italiano, altrimenti inglese; oppure `"it"` / `"en"`), `refreshFrequency`, posizione e misure in `className` (`top`, `right`/`left`, `width`).
   - `fetch.sh`: `URL` del servizio; `FALLBACK_URL` e `KEYCHAIN_ITEM` facoltativi per un secondo indirizzo con utente e password presi dal Portachiavi (es. per vedere le stampanti da fuori casa tramite un reverse proxy).
   - `config.json` del servizio (vedi `config.example.json`): `porta_http`, `ascolta` (`"0.0.0.0"` solo se il widget gira su un **altro** Mac, e allora in `fetch.sh` `URL="http://QuelMac.local:8901"`), `lingua` (`"it"` = testi degli errori HMS in italiano), `stampanti`. Dopo una modifica: `launchctl kickstart -k gui/$(id -u)/com.github.ejecutor79.bambustatus`.

### Problemi
- Prova a mano: `python3 "$HOME/Library/Application Support/BambuStatus/bambu_stato.py" prova`
- Registro: `tail -f "$HOME/Library/Application Support/BambuStatus/service.log"`
- *Servizio di stato non raggiungibile*: servizio fermo o `URL` errato in `fetch.sh`.
- Stampante *Spenta* ma accesa: IP o numero di serie errati, oppure permesso Rete locale negato a Python.
- Disinstallazione: i tre comandi della sezione *Uninstall* qui sopra.

Il servizio è in **sola lettura**: l'unico messaggio inviato alle stampanti è la richiesta standard di stato `pushall`. I codici di accesso restano in `config.json` e non arrivano mai al widget.

---

## Credits / License
MIT License — see [LICENSE](LICENSE).
Italian HMS error texts (`hms_it.json.gz`) come from the [ha-bambulab](https://github.com/greghesp/ha-bambulab) project (MIT License).
Not affiliated with Bambu Lab.
