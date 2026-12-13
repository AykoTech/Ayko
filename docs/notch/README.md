# AykoNotch

AykoNotch è il modulo "notch" di AYKO: una superficie trasparente, sempre in primo piano e ancorata al bordo superiore dello schermo, ispirata alle dynamic island di Windows 11. È parte dell'app AYKO (PyQt6 + QWebEngine + QWebChannel), non un'app separata: nasce dal branch `notch` e sostituisce la vecchia vista notch minimale.

## Funzionalità

| Area | Cosa fa |
|---|---|
| Superficie | Finestra frameless, trasparente, always-on-top; pillola compatta con click-through, espansione elastica a pannello, forma notch o pillola, Acrylic Win32 con fallback CSS |
| Agenti AI | Claude Code, Codex, OpenCode e agente generico via hook/HTTP locale; badge pulsante, ambra in attesa di input, banner fine turno, apertura del terminale/IDE associato; stato live di Ayko (idle, wake-word, Ollama, TTS) |
| Canale | HTTP locale su `127.0.0.1:45999`, token Bearer, discovery `config/notch-channel.json`, Inbox persistente (max 50), banner con priorità `passive < active < time-sensitive`, azioni URL/copia |
| Media | SMTC di Windows per Spotify, YouTube Music e player locali; copertina, colori adattivi, testi LRCLIB/.lrc, spettro WASAPI loopback con fallback sintetico |
| Launcher | Hotkey globale configurabile (default `Alt+Shift+Space`), ricerca fuzzy su nome/target/keywords, Start Menu + UWP + PATH, recenti |
| Shelf | Drag-and-drop di file, miniature, azioni Apri/Mostra/Rimuovi, drag-out verso altre app |
| HUD e stats | Volume, luminosità e batteria come HUD temporaneo; scheda CPU/GPU/RAM/temperatura/rete/disco con sparkline |
| Calendario | Vista mensile da fonti ICS (file o URL) e promemoria SQLite con notifica alla scadenza |
| Extra | Demo mode, playground del canale, suoni, interfaccia IT/EN, test pytest e jsdom |

## Struttura

```text
src/notch/
├── window.py            # finestra Qt, maschera click-through, hotkey globale, Acrylic, fullscreen
├── controller.py        # composizione dei servizi e collegamento ai segnali Qt
├── bridge.py            # oggetto QWebChannel "aykoBridge" (payload JSON)
├── protocol.py          # protocollo v1/v2 delle notifiche e degli eventi agente
├── channel_server.py    # server HTTP loopback autenticato
├── notifications.py     # Inbox e coda banner
├── settings.py          # schema, merge profondo, normalizzazione, hotkey
├── media.py             # SMTC, artwork, colori, testi, spettro
├── system.py            # campionamento metriche e HUD di sistema
├── calendar.py          # ICS + promemoria SQLite
├── shelf.py             # modello e persistenza del vassoio file
├── shelf_qt.py          # miniature Qt
├── agents/              # modelli, adapter, reducer, store, hook, liveness, finestre
└── launcher/            # scanner Start Menu/UWP/PATH, ricerca, icone, avvio, recenti
assets/ayko_notch.html
assets/notch/js/         # core, livelli, pillola, pannello, moduli UI
assets/notch/css/        # token, layout, moduli
```

## Installazione su Windows 11

Requisiti: Windows 11, Python 3.10+ (consigliato 3.11), connessione per le dipendenze; Ollama e il modello Vosk sono opzionali e servono solo per le funzioni vocali di AYKO.

```powershell
git clone -b notch https://github.com/AykoTech/Ayko.git
cd Ayko
powershell -ExecutionPolicy Bypass -File .\setup_notch.ps1
```

Lo script crea `.venv`, installa `requirements.txt` (le dipendenze Windows sono marcate `sys_platform == "win32"`), avvia AYKO in modalità notch. In alternativa:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe src\main.py
```

Il primo avvio genera il token del canale e scrive `config/notch-channel.json`. La finestra non compare nella taskbar (Tool window); si chiude dal pannello con "Spegni" (doppia conferma) o `Alt+F4` quando ha il focus.

## Scorciatoie

| Tasto | Azione |
|---|---|
| `Alt+Shift+Space` | Apre/chiude il launcher (personalizzabile in `notch.launcher.hotkey`) |
| `Alt+1` … `Alt+9` | Cambia scheda del pannello |
| `Ctrl+K` | Pannello sulla Home e palette comandi |
| `Ctrl+,` | Impostazioni |
| `Esc` | Chiude card, pannello o launcher |
| Click fuori | Chiude il pannello (se `click_out_close` è attivo) |

## Canale in 30 secondi

```powershell
$ch = Get-Content config\notch-channel.json | ConvertFrom-Json
curl.exe -X POST "http://127.0.0.1:$($ch.port)/v2/notifications" `
  -H "Authorization: Bearer $($ch.token)" -H "Content-Type: application/json" `
  -d '{"title":"Build completata","body":"3 test falliti","level":"active","actions":[{"title":"Apri log","url":"file:///C:/progetto/build.log"}]}'
```

Dettagli, livelli, errori e integrazione agenti: [channel.md](channel.md).

## Agenti AI

Dal pannello **Impostazioni → Hook** si installano o rimuovono gli hook per Claude Code, Codex e il plugin OpenCode; il codice è generato in `~/.ayko/bin` con marker `ayko-notch-hook`. Gli hook inviano eventi a:

```text
POST /v2/agents/claude-code/events
POST /v2/agents/codex/events
POST /v2/agents/opencode/events
POST /v2/agents/generic/events
```

Il body è JSON con `session_id` e un evento (`prompt_submitted`, `tool_started`, `permission_requested`, `turn_ended`, …). Gli header opzionali `X-Agent-Pid`, `X-Agent-Host-Exe`, `X-Agent-Hwnd`, `X-Agent-Host-Title` servono per portare in primo piano il terminale/IDE giusto.

## Media e spettro

Il modulo usa `Windows.Media.Control` (SMTC) per leggere lo stato di qualsiasi player che esponga i controlli multimediali, quindi non serve un'integrazione dedicata per Spotify o YouTube Music. Lo spettro reale arriva da WASAPI loopback (`soundcard` + `numpy`); se non disponibile la UI mostra uno spettro sintetico coerente con il brano. I testi vengono cercati su LRCLIB e nei file `.lrc` accanto al brano.

## Test

```bash
QT_QPA_PLATFORM=offscreen python -m pytest tests -q
node tests/ui/notch.test.js        # richiede npm i jsdom
```

Su Windows lo smoke test della finestra può essere eseguito con:

```powershell
.\.venv\Scripts\python.exe -m pytest tests\unit\test_notch_geometry.py -q
```

## Limiti noti

- Le API SMTC, Acrylic, RegisterHotKey, WASAPI e il drag-out verso Explorer sono native Windows: su macOS/Linux la UI resta in demo mode o usa i fallback (nessun crash).
- Il drag-out verso altre applicazioni richiede che l'app di destinazione accetti `CF_HDROP`; su alcuni terminali elevati può essere bloccato dall'UIPI.
- Lo spettro reale richiede che il dispositivo di output esponga un loopback WASAPI; in cuffie virtuali o driver particolari può essere necessario il fallback.
- Non è incluso un updater né l'integrazione T3, come concordato.

## Crediti

AykoNotch è un'implementazione indipendente per Windows 11 ispirata a [not-boring-notch](https://github.com/AllenReder/not-boring-notch) di Allen Reder, distribuito con licenza GPL-3.0. Il codice originale non è incluso: nomi, API e comportamento sono stati ripensati per l'architettura di AYKO. AYKO e AykoNotch sono distribuiti con la stessa licenza GPL-3.0.
