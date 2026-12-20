#!/bin/bash
# fetch.sh — called by the widget every few seconds / chiamato dal widget ogni pochi secondi.
# Prints the printers' JSON from the bambu_stato.py service and downloads the camera snapshots
# named in the "foto" fields into ./photos (old ones are removed).
# Stampa il JSON delle stampanti dal servizio bambu_stato.py e scarica le foto in ./photos.

# ---- CONFIGURATION / CONFIGURAZIONE ---------------------------------------------------------
# Address of the service. Same Mac: http://127.0.0.1:8901 . Another Mac on your LAN:
# http://OtherMac.local:8901 (and set "ascolta": "0.0.0.0" in its config.json).
# Indirizzo del servizio. Stesso Mac: http://127.0.0.1:8901 ; altro Mac: http://AltroMac.local:8901
URL="http://127.0.0.1:8901"
# Optional second address tried when the first does not answer (e.g. away from home, behind a
# reverse proxy with HTTP Basic auth). Leave empty to disable.
# Secondo indirizzo facoltativo, provato se il primo non risponde. Vuoto = disattivato.
FALLBACK_URL=""
# Optional macOS Keychain item (generic password) holding user + password for FALLBACK_URL:
#   security add-generic-password -s BambuStatus-Web -a <user> -w
# Voce facoltativa del Portachiavi con utente e password per FALLBACK_URL.
KEYCHAIN_ITEM=""
# ---------------------------------------------------------------------------------------------

DIR="$(cd "$(dirname "$0")" && pwd)"
PHOTOS="$DIR/photos"

get() {   # prints the body if HTTP 200/503
  local r code
  r=$(curl -s -w '\n%{http_code}' "$@") || return 1
  code=${r##*$'\n'}
  case "$code" in 200|503) printf '%s' "${r%$'\n'*}"; return 0 ;; esac
  return 1
}

AUTH=""
if OUT=$(get --connect-timeout 1 --max-time 3 "$URL/stato.json"); then
  BASE=$URL
elif [ -n "$FALLBACK_URL" ]; then
  if [ -n "$KEYCHAIN_ITEM" ]; then
    U=$(/usr/bin/security find-generic-password -s "$KEYCHAIN_ITEM" 2>/dev/null | awk -F'"' '/"acct"/{print $4}')
    PW=$(/usr/bin/security find-generic-password -s "$KEYCHAIN_ITEM" -w 2>/dev/null) || exit 1
    AUTH="Authorization: Basic $(printf '%s:%s' "$U" "$PW" | base64 | tr -d '\n')"
    OUT=$(printf '%s\n' "$AUTH" | get --max-time 4 -H @- "$FALLBACK_URL/stato.json") || exit 1
  else
    OUT=$(get --max-time 4 "$FALLBACK_URL/stato.json") || exit 1
  fi
  BASE=$FALLBACK_URL
else
  exit 1
fi
printf '%s' "$OUT"

mkdir -p "$PHOTOS"
IN_USE=" $(printf '%s' "$OUT" | grep -o '"foto": "[^"]*"' | sed 's/.*: "//; s/"$//' | tr '\n' ' ')"
for f in $IN_USE; do
  case "$f" in *[!A-Za-z0-9.-]*|"") continue ;; esac
  [ -s "$PHOTOS/$f" ] && continue
  if [ -n "$AUTH" ]; then
    printf '%s\n' "$AUTH" | curl -sf --max-time 10 -H @- -o "$PHOTOS/$f.tmp" "$BASE/foto/$f"
  else
    curl -sf --max-time 10 -o "$PHOTOS/$f.tmp" "$BASE/foto/$f"
  fi && mv -f "$PHOTOS/$f.tmp" "$PHOTOS/$f"
  rm -f "$PHOTOS/$f.tmp"
done
for g in "$PHOTOS"/*; do
  [ -e "$g" ] || continue
  case "$IN_USE" in *" $(basename "$g") "*) ;; *) rm -f "$g" ;; esac
done
exit 0
