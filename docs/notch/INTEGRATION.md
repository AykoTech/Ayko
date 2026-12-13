# Integrazione di AykoNotch nel branch `notch`

Questa cartella contiene il modulo notch completo, pensato per essere applicato direttamente al branch `notch` di `AykoTech/Ayko`. Non è un'app separata: riusa `AYKOCore`, `Config`, `WindowCoordinator` e il bridge QWebChannel esistente.

## File aggiunti

```text
src/notch/**                         # backend (nuovo package)
assets/ayko_notch.html               # pagina della finestra
assets/notch/**                      # JS e CSS della UI
tests/unit/test_notch_modules.py     # test senza Qt
tests/unit/test_notch_geometry.py    # geometria (già presente nello scaffold)
tools/notch-playground/**            # playground del canale
setup_notch.ps1, setup_notch.cmd     # setup Windows
docs/notch/**                        # questa documentazione
```

## File modificati

| File | Modifica |
|---|---|
| `src/main.py` | passa `config` a `AykoNotch(core, config)` |
| `src/ui/ayko_notch.py` | `AykoNotch` diventa un wrapper di `NotchWindow` |
| `config/settings.json` | aggiunta la sezione `notch` completa (token vuoto, generato al primo avvio) |
| `config/default_settings.json` | stessi default per le installazioni nuove |
| `requirements.txt` | dipendenze Windows opzionali con marker `sys_platform == "win32"` |
| `README.md` | sezione AykoNotch e crediti |
| `tests/ui/notch.test.js` | mock provider compatibili con il nuovo bootstrap |

## Applicazione del pacchetto

1. Copiare i file rispettando i percorsi (il pacchetto è una radice del repo).
2. Verificare che `src/notch/__init__.py` sia presente (lo è).
3. Installare le dipendenze: `pip install -r requirements.txt` su Windows 11.
4. Avviare `python src\main.py`; la modalità iniziale è `notch` (`ui_mode` in `config/settings.json`).
5. Controllare `config/notch-channel.json` e il pannello **Impostazioni → Canale**.

## Test di accettazione

```powershell
# compilazione
python -m compileall -q src
# unit test Python (Qt offscreen)
$env:QT_QPA_PLATFORM="offscreen"; python -m pytest tests -q
# UI jsdom
npm i jsdom
node tests/ui/notch.test.js
```

Smoke test manuale su Windows:

- [ ] La pillola compare in alto al centro, è cliccabile e le aree trasparenti lasciano passare i click.
- [ ] `Alt+Shift+Space` apre il launcher; la ricerca trova un'app installata e i recenti.
- [ ] Il canale risponde a `curl` con il token e la notifica appare in Inbox/banner.
- [ ] Un hook Claude/Codex/OpenCode accende il badge agente e il click apre il terminale.
- [ ] Con un player SMTC attivo compaiono copertina, titolo e spettro; i testi scorrono se disponibili.
- [ ] Il drag di file sulla pillola apre lo Shelf e il drag-out verso Explorer funziona.
- [ ] Il calendario mostra gli eventi ICS e un promemoria scaduto produce una notifica.
- [ ] Le impostazioni modificano forma, monitor, hotkey, suoni e canale senza riavviare.

## Note di compatibilità

Il codice è stato sviluppato su Python 3.12, ma il target dichiarato è 3.10+. Le API Windows sono importate in modo lazy: su altri sistemi il modulo degrada a demo/fallback. Non è previsto un eseguibile precompilato: la consegna è il sorgente con lo script di setup, così il pacchetto resta compatibile con la licenza GPL-3.0 e con l'ambiente Python dell'utente.
