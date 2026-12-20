#!/bin/bash
# install-service.sh — installs bambu_stato.py as a macOS LaunchAgent (starts at login, restarts if it stops).
# Installa bambu_stato.py come LaunchAgent di macOS (parte all'accesso, si riavvia se si ferma).
#
# Run it on the Mac that will talk to the printers (usually the same Mac that runs Übersicht):
# Da lanciare sul Mac che parlerà con le stampanti (di solito lo stesso dove gira Übersicht):
#   bash "$HOME/Library/Application Support/Übersicht/widgets/BambuPrinters.widget/install-service.sh"
#
# Uninstall / Disinstallare:
#   launchctl bootout gui/$(id -u)/com.github.ejecutor79.bambustatus
#   rm ~/Library/LaunchAgents/com.github.ejecutor79.bambustatus.plist
#   rm -r "$HOME/Library/Application Support/BambuStatus"
set -e
SRC="$(cd "$(dirname "$0")" && pwd)"
DST="$HOME/Library/Application Support/BambuStatus"
LABEL=com.github.ejecutor79.bambustatus
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"

mkdir -p "$DST"
cp "$SRC/bambu_stato.py" "$SRC/hms_it.json.gz" "$DST/"

if [ ! -f "$DST/config.json" ]; then
  echo "Printer data — on the printer touchscreen: Settings > LAN only / WLAN (IP, access code)."
  echo "Dati stampante — sul touchscreen: Impostazioni > Solo LAN / WLAN (IP, codice di accesso)."
  echo "Serial number: Settings > Device / Numero di serie: Impostazioni > Dispositivo."
  read -r -p "Language for error texts / Lingua testi errori [en/it]: " LINGUA
  [ "$LINGUA" = "it" ] || LINGUA=en
  VOCI=""
  while :; do
    echo
    read -r -p "Printer name (empty = done) / Nome stampante (vuoto = fine): " N
    [ -z "$N" ] && break
    read -r -p "IP: " IP
    read -r -p "Serial number / Numero di serie: " SN
    CODE=""; while [ -z "$CODE" ]; do read -r -s -p "LAN access code (hidden) / Codice di accesso LAN (nascosto): " CODE; echo; done
    VOCI="$VOCI${VOCI:+,}
    {\"nome\": \"$N\", \"ip\": \"$IP\", \"seriale\": \"$SN\", \"codice\": \"$CODE\"}"
  done
  [ -n "$VOCI" ] || { echo "No printers entered / Nessuna stampante inserita"; exit 1; }
  ( umask 077; printf '{\n  "porta_http": 8901,\n  "ascolta": "127.0.0.1",\n  "lingua": "%s",\n  "stampanti": [%s\n  ]\n}\n' "$LINGUA" "$VOCI" > "$DST/config.json" )
fi
chmod 600 "$DST/config.json"

PY=""
for P in /opt/homebrew/bin/python3 /usr/local/bin/python3 /usr/bin/python3; do
  if [ -x "$P" ] && "$P" -c "import ssl" 2>/dev/null; then PY=$P; break; fi
done
[ -n "$PY" ] || { echo "Python 3 not found / Python 3 non trovato (xcode-select --install)"; exit 1; }

echo; echo "Test connection / Prova di collegamento..."
"$PY" "$DST/bambu_stato.py" prova || { echo "Fix config.json and run again / Correggi config.json e rilancia: $DST/config.json"; exit 1; }

mkdir -p "$HOME/Library/LaunchAgents"
cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key><array><string>$PY</string><string>$DST/bambu_stato.py</string><string>servizio</string></array>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>StandardOutPath</key><string>$DST/service.log</string>
  <key>StandardErrorPath</key><string>$DST/service.log</string>
</dict></plist>
EOF
launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$PLIST"
sleep 8
tail -4 "$DST/service.log" || true
curl -s http://127.0.0.1:8901/stato.json | head -c 300; echo
echo
echo "Done. If macOS asks to allow Python to find devices on the local network, click Allow."
echo "Fatto. Se macOS chiede di consentire a Python l'accesso alla rete locale, scegli Consenti."
