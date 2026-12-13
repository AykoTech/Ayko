# Changelog · AykoNotch

## 2.0 — 2026-12-14

Prima versione completa del modulo notch per Windows 11, integrata nel branch `notch` di AYKO.

### Aggiunto

- Finestra frameless/trasparente always-on-top con forma notch o pillola, click-through, maschera dinamica, hotkey globale, Acrylic Win32 con fallback CSS e rifrazione liquida opzionale.
- Pannello con Home, Media, Agenti, Shelf, Sistema, Calendario, Inbox e Impostazioni (+ scheda Demo in sviluppo).
- Canale HTTP locale autenticato su `127.0.0.1:45999`: protocollo v1/v2, Inbox persistente, banner con priorità, azioni URL/copia, discovery con token.
- Monitoraggio agenti Claude Code, Codex, OpenCode e generico: adapter hook, reducer, store, liveness, finestre, banner fine turno, apertura terminale/IDE, stato live di Ayko.
- Media SMTC: copertina, colori adattivi, controlli, testi LRCLIB/.lrc, spettro WASAPI loopback con fallback sintetico.
- Launcher globale `Alt+Shift+Space` con ricerca fuzzy, Start Menu/UWP/PATH, recenti, icone.
- File Shelf con drag-and-drop, miniature, persistenza, azioni e drag-out.
- HUD volume/luminosità/batteria e statistiche CPU/GPU/RAM/temperatura/rete/disco con sparkline.
- Calendario ICS e promemoria SQLite con notifica alla scadenza.
- Impostazioni complete, hook installer, rigenerazione token, demo mode, suoni, IT/EN, playground del canale.
- Test pytest (222) e jsdom (43), smoke test Qt headless.

### Note

- Le API native Windows (SMTC, Acrylic, RegisterHotKey, WASAPI, pycaw) degradano con fallback su altri sistemi.
- Nessun updater e nessuna integrazione T3, come concordato.
- Licenza GPL-3.0; crediti all'ispirazione `AllenReder/not-boring-notch` nel README.
