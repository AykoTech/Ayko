# Playground del canale AykoNotch

Piccola pagina locale per provare notifiche, livelli, banner e eventi agente senza scrivere script.

```bash
python tools/notch-playground/playground.py
# apri http://127.0.0.1:8765
```

Il server legge `config/notch-channel.json`, quindi AYKO/AykoNotch deve essere avviato almeno una volta. Il token resta nel processo Python: il browser chiama il proxy locale, che aggiunge l'header `Authorization` (il canale rifiuta le richieste con `Origin`).

Cosa provare:

- **Build completata**: notifica `active` con azione URL.
- **Richiesta approvazione**: `time-sensitive` + `until_seen`, supera il banner corrente e resta finché non la vedi.
- **Errore**: notifica `active` con tono di errore.
- **Silenziosa**: livello `passive`, finisce solo in Inbox.
- **Evento agente**: seleziona Claude Code/Codex/OpenCode/generico e invia prompt, permesso, fine turno o chiusura sessione; la UI deve mostrare badge, anello ambra e banner.

Per fermare il playground: `Ctrl+C`.
