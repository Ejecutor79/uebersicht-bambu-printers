// BambuPrinters.widget — Übersicht widget: live status of Bambu Lab printers on your LAN
// Stato in tempo reale delle stampanti Bambu Lab in rete locale.
// Data comes from the bambu_stato.py service (MQTT, read-only) through fetch.sh.
// I dati arrivano dal servizio bambu_stato.py (MQTT, sola lettura) tramite fetch.sh.
// Setup / Configurazione: see README.md — https://github.com/Ejecutor79/uebersicht-bambu-printers

import { run } from "uebersicht";

// ---- CONFIGURATION / CONFIGURAZIONE ----
export const refreshFrequency = 5000;  // ms

export const command = "BambuPrinters.widget/fetch.sh";

// Position and look / Posizione e aspetto: change top/right (or use left) to move it.
export const className = `
  top: 20px;
  right: 20px;
  width: 460px;
  min-height: 164px;
  box-sizing: border-box;
  padding: 10px 16px;
  display: flex;
  flex-direction: column;
  justify-content: center;
  font: 12px -apple-system, "SF Pro Text", "Helvetica Neue", sans-serif;
  color: #f2f2f7;
  background: rgba(44, 48, 64, 0.55);
  -webkit-backdrop-filter: blur(24px) saturate(160%);
  border: 1px solid rgba(255, 255, 255, 0.22);
  border-radius: 26px;
`;
// ----------------------------------------

const TXT = {
  en: { title: "Printers", loading: "Loading…", off: "Off", end: "ends", nozzle: "Nozzle", bed: "Bed",
        chamber: "Chamber", error: "Error", stale: "data stopped at", photo: "photo taken at",
        serviceDown: "Printer status service not running", unreachable: "Status service unreachable",
        L: "L", R: "R",
        states: { IDLE: "Idle", PREPARE: "Preparing", SLICING: "Preparing", RUNNING: "Printing",
                  PAUSE: "Paused", FINISH: "Finished", FAILED: "Failed", INIT: "Starting" } },
  it: { title: "Stampanti", loading: "Caricamento…", off: "Spenta", end: "fine", nozzle: "Ugello", bed: "Piatto",
        chamber: "Cam", error: "Errore", stale: "dati fermi alle", photo: "foto delle",
        serviceDown: "Servizio stampanti fermo", unreachable: "Servizio di stato non raggiungibile",
        L: "S", R: "D", states: {} },
};
// ---- LINGUA - LANGUAGE ----
// "auto" = segue la prima lingua di macOS; se non c'è la traduzione, inglese
// "auto" = follows the first macOS language; English if there is no translation for it
// Per aggiungere una lingua basta aggiungere il suo dizionario a TXT - To add a language, add its dictionary to TXT
const LINGUA = "auto";                    // "auto" | "it" | "en"
const scegli = (s) => { const c = String(s || "").replace(/[^a-z]/gi, "").slice(0, 2).toLowerCase(); return TXT[c] ? c : "en"; };
let lingua = scegli(LINGUA !== "auto" ? LINGUA : navigator.language);
if (LINGUA === "auto") {
  run("defaults read -g AppleLanguages 2>/dev/null | sed -n 2p")
    .then((o) => { if (o && o.trim()) lingua = scegli(o); }).catch(() => {});
}
const t = () => TXT[lingua];                         // testi nella lingua scelta - texts in the chosen language
const loc = () => (lingua === "it" ? "it-IT" : "en-GB");

const colori = {
  RUNNING: "#30d158", PREPARE: "#64d2ff", SLICING: "#64d2ff", PAUSE: "#ff9f0a",
  FAILED: "#ff453a", FINISH: "#0a84ff", IDLE: "#8e8e93",
};

const temp = (t) => (t ? `${t.attuale}°${t.obiettivo ? "/" + t.obiettivo + "°" : ""}` : "–");
const durata = (m) => (m == null ? "" : m >= 60 ? `${Math.floor(m / 60)} h ${m % 60} min` : `${m} min`);
const ora = (s) => (s ? new Date(s * 1000).toLocaleTimeString(loc(), { hour: "2-digit", minute: "2-digit" }) : "");

const riga = { display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 };
const tenue = { color: "#aeaeb2", fontSize: 11 };
const taglia = { whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" };

const Stampante = ({ r, prima }) => {
  const errori = r.errori || [];
  const colore = !r.collegato ? "#636366" : colori[r.stato_codice] || "#8e8e93";
  const inCorso = r.collegato && ["RUNNING", "PAUSE", "PREPARE"].includes(r.stato_codice) && r.percentuale != null;
  // temperatures: the active nozzle (dual-nozzle machines) is shown in bold white
  const pezzi = r.collegato
    ? [...(r.ugelli || []).map((u) => ({ testo: (u.lato ? (u.lato === "S" ? t().L : t().R) + " " : t().nozzle + " ") + temp(u), attivo: !!u.attivo })),
       { testo: t().bed + " " + temp(r.piatto) }, ...(r.camera ? [{ testo: t().chamber + " " + temp(r.camera) }] : [])]
    : [];
  const temps = pezzi.length ? pezzi.map((p, i) => (
    <span key={i}>{i ? "  ·  " : ""}{p.attivo ? <b style={{ color: "#f2f2f7" }}>{p.testo}</b> : p.testo}</span>
  )) : null;
  // latest camera snapshot (every 20 min while printing + one at the end), downloaded by fetch.sh
  // into BambuPrinters.widget/photos/ and served by Übersicht itself
  const foto = r.collegato && r.foto ? (
    <img src={`BambuPrinters.widget/photos/${r.foto}`} title={r.foto_ora ? `${t().photo} ${ora(r.foto_ora)}` : ""}
         style={{ width: 100, height: 60, objectFit: "cover", borderRadius: 8, flexShrink: 0,
                  border: "1px solid rgba(255,255,255,0.18)" }} />
  ) : null;
  return (
    <div style={{ display: "flex", alignItems: "center", gap: 10,
                  ...(prima ? {} : { borderTop: "1px solid rgba(255,255,255,0.14)", marginTop: 6, paddingTop: 6 }) }}>
    <div style={{ flex: 1, minWidth: 0 }}>
      <div style={riga}>
        <span style={{ display: "flex", alignItems: "center", gap: 7 }}>
          <b style={{ fontSize: 14 }}>{r.stampante}</b>
          <span style={{ background: colore, color: "#000", borderRadius: 7, padding: "0 7px", fontSize: 11, fontWeight: 600 }}>
            {r.collegato ? (t().states[r.stato_codice] || r.stato) : t().off}
          </span>
        </span>
        {inCorso ? (
          <span><b>{r.percentuale}%</b>{r.fine_prevista ? ` · ${t().end} ${r.fine_prevista}` : ""}</span>
        ) : null}
      </div>
      {inCorso ? (
        <div>
          <div style={{ ...riga, marginTop: 2, ...tenue }}>
            <span style={taglia}>{r.nome}</span>
            <span style={{ whiteSpace: "nowrap" }}>{r.strato}/{r.strati_totali} · {durata(r.minuti_rimanenti)}</span>
          </div>
          <div style={{ height: 4, background: "rgba(255,255,255,0.15)", borderRadius: 2, marginTop: 4 }}>
            <div style={{ width: `${r.percentuale}%`, height: "100%", background: colore, borderRadius: 2 }} />
          </div>
        </div>
      ) : null}
      {temps ? <div style={{ ...tenue, marginTop: 4 }}>{temps}</div> : null}
      {errori.slice(0, 1).map((e) => (
        <div key={e.codice} style={{ ...taglia, color: "#ff6b6b", fontSize: 11, marginTop: 3 }}>
          ⚠ {e.testo || t().error} ({e.codice}){errori.length > 1 ? ` +${errori.length - 1}` : ""}
        </div>
      ))}
    </div>
    {foto}
    </div>
  );
};

// Keeps the last good data: a single failed round (service restarting, network waking up) does not
// blank the widget. "Unreachable" only after FALLITI_MAX failures in a row (12 x 5 s = 1 minute).
const FALLITI_MAX = 12;

export const initialState = { dati: null, falliti: 0 };

export const updateState = (event, prev) => {
  if (event.output === undefined && event.error === undefined) return prev;   // eventi non del comando
  let d = null;
  if (!event.error) { try { d = JSON.parse(event.output); } catch (e) { d = null; } }
  if (d && (d.stampanti || d.errore)) return { dati: d, falliti: 0 };
  return { ...prev, falliti: prev.falliti + 1 };
};

export const render = ({ dati, falliti }) => {
  if (!dati && falliti < 2) {
    return (
      <div>
        <b style={{ fontSize: 14 }}>{t().title}</b>
        <div style={{ ...tenue, marginTop: 6 }}>{t().loading}</div>
      </div>
    );
  }
  const d = falliti >= FALLITI_MAX ? null : dati;
  if (!d || !d.stampanti) {
    return (
      <div>
        <b style={{ fontSize: 14 }}>{t().title}</b>
        <div style={{ ...tenue, marginTop: 6 }}>
          {d && d.errore ? t().serviceDown : t().unreachable}
        </div>
      </div>
    );
  }
  const ultimo = Math.max(0, ...d.stampanti.map((s) => s.aggiornato || 0));
  const vecchio = ultimo && Date.now() / 1000 - ultimo > 120;
  return (
    <div>
      {d.stampanti.map((r, i) => <Stampante key={r.stampante} r={r} prima={i === 0} />)}
      {vecchio ? <div style={{ ...tenue, marginTop: 6 }}>{t().stale} {ora(ultimo)}</div> : null}
    </div>
  );
};
