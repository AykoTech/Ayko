# Canale locale di AykoNotch

Server HTTP solo loopback (`127.0.0.1`), porta predefinita `45999`, autenticazione Bearer obbligatoria su ogni richiesta. Non ascolta su interfacce esterne e rifiuta richieste con header `Origin` (protezione da browser e pagine web locali).

## Discovery

All'avvio il controller scrive `config/notch-channel.json`:

```json
{
  "name": "AykoNotch",
  "version": 2,
  "host": "127.0.0.1",
  "port": 45999,
  "token": "…",
  "endpoint": "http://127.0.0.1:45999/v2/notifications",
  "agents_endpoint": "http://127.0.0.1:45999/v2/agents/{agent}/events",
  "base_url": "http://127.0.0.1:45999",
  "pid": 1234,
  "started_at": 1760000000.0
}
```

Il file è scritto con permessi `0600` (dove supportato) e rimosso allo stop. Il token si può rigenerare da **Impostazioni → Canale**.

## Notifiche v2

`POST /v2/notifications`

Header: `Authorization: Bearer <token>`, `Content-Type: application/json`.

| Campo | Tipo | Note |
|---|---|---|
| `title` | stringa, obbligatorio | max 300 caratteri |
| `id` | stringa | se assente viene generato; stesso id = sostituzione |
| `level` | `passive` \| `active` \| `time-sensitive` | default `active`; `time-sensitive` supera il banner corrente |
| `source`, `thread` | stringa | raggruppamento nella Inbox |
| `subtitle`, `body` | stringa | testo secondario |
| `duration` | numero | secondi, limitato a 1–60 |
| `banner` | `temporary` \| `until_seen` | default `temporary` |
| `sound` | `none` \| `default` | default `none` |
| `icon` | oggetto | `{"kind":"sf_symbol"\|"win_icon"\|"png_base64"\|"app_bundle"\|"exe","value":"…"}` |
| `open` | oggetto | esattamente uno tra `{"url":"…"}` e `{"app":"…"}` |
| `actions` | array | max 3, ogni voce ha `title` e uno tra `url`/`copy` |

Risposta `202 Accepted`: `{"id":"…","status":"queued"}`. Errori: `400` con `{"error":"…"}` (`missing_title`, `unknown_level`, `unknown_icon_kind`, `invalid_icon_data`, `invalid_open`, `invalid_action`, `too_many_actions`, `malformed`), `401 unauthorized`, `403 forbidden_origin`, `413 too_large`.

Esempio:

```bash
curl -X POST http://127.0.0.1:45999/v2/notifications \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{
    "title": "Deploy pronto",
    "body": "Produzione aggiornata",
    "level": "active",
    "sound": "default",
    "open": {"url": "https://example.com/deploy"},
    "actions": [
      {"title": "Apri","url":"https://example.com/deploy"},
      {"title": "Copia hash","copy":"abc123"}
    ]
  }'
```

`DELETE /v2/notifications/<id>` ritira la notifica da Inbox e banner: `200 {"id":"…","status":"withdrawn"}` oppure `404 not_found`.

## Compatibilità v1

`POST /reminder` accetta un payload semplificato: `title`, `body`, `subtitle`, `duration`, `sticky`, `icon`, `sound` e `action: {"title","url"}`. `sticky: true` equivale a `banner: "until_seen"`. Utile per script esistenti.

## Eventi agente

`POST /v2/agents/<agent>/events`, con `<agent>` in `claude-code`, `codex`, `opencode`, `generic`.

Body JSON (schema comune, campi specifici per adapter):

```json
{
  "session_id": "sess-123",
  "hook_event_name": "PreToolUse",
  "tool_name": "Bash",
  "cwd": "C:\\progetti\\demo",
  "agent_id": "sub-1",
  "summary": "Test completati",
  "failed": false
}
```

Per l'agente `generic` il campo `event` (o `hook_event_name`) accetta: `start`, `session_start`, `prompt`, `prompt_submitted`, `tool_start`, `tool_started`, `tool_end`, `tool_finished`, `permission`, `permission_requested`, `question`, `needs_attention`, `idle`, `went_idle`, `stop`, `turn_ended`, `interrupt`, `interrupted`, `end`, `session_end`, `subagent_start`, `subagent_stop`.

Header opzionali: `X-Agent-Pid`, `X-Agent-Host-Exe`, `X-Agent-Term-Program`, `X-Agent-Host-Title`, `X-Agent-Hwnd`. Servono per la liveness e per riportare in primo piano la finestra giusta. Risposta `202 {"status":"accepted"}`; eventi sconosciuti sono ignorati (`ignored`).

Esempio PowerShell:

```powershell
$body = @{ event = "permission_requested"; session_id = "demo"; tool_name = "npm run deploy"; cwd = "C:\progetti\demo" } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:45999/v2/agents/generic/events" `
  -Headers @{ Authorization = "Bearer $env:AYKO_NOTCH_TOKEN"; "X-Agent-Pid" = "$PID" } `
  -ContentType "application/json" -Body $body
```

## Sicurezza

- Token casuale a 32 byte, rigenerabile; non viene mai passato alla UI (solo `token_set`).
- Solo `127.0.0.1`; richieste con `Origin` rifiutate, quindi il playground deve usare un proxy Python (vedi `tools/notch-playground`).
- Corpo limitato (64 KB notifiche, 4 MB eventi agente), `Content-Type` obbligatorio, `Content-Length` obbligatorio.
- Timeout del socket e thread daemon per non bloccare la UI.
