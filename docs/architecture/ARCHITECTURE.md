# AYKO v0.0.01 - Architettura Tecnica

## Pipeline

Audio (Vosk) → LLMEngine.interpret() → CommandParser.parse() → AYKOCore.execute_command() → ToolRuntime → Tool.execute() → TTSEngine

Se Ollama non è disponibile, `interpret()` ripiega su `fallback_interpreter` (regole IT/EN).
Le azioni distruttive passano da una conferma sì/no prima di arrivare al tool.

## Componenti

### AudioInputManager (`src/core/audio_input.py`)
- Cattura audio in tempo reale via `sounddevice`
- Rileva la wake-word ("AYKO") con Vosk; dopo la sola wake-word il comando può arrivare entro 6 s
- Emette `command_detected(text)`, `stream_started`, `stream_stopped(motivo)`, `partial_detected(text)`
- `set_muted(bool)`: il microfono resta aperto ma scarta l'audio mentre AYKO parla
- **Non blocca mai** — passa subito il testo a `AYKOCore` via segnale Qt

### LLMEngine (`src/core/llm_engine.py`)
- Chiama Ollama (`/api/generate`) con un prompt costruito dai `ToolSpec` registrati
- Ritorna `(intent: str, args: dict)` — **solo interpretazione linguistica**
- Un monitor in background tiene lo stato (`offline | model_missing | ready`) con backoff e warm-up; il costruttore non blocca
- Con LLM non utilizzabile usa `fallback_interpreter.interpret_rules()`; `generate()` offre testo libero in streaming
- Non seleziona tool, non esegue azioni; la chiamata è bloccante: sempre su thread dedicato

### CommandParser (`src/core/command_parser.py`)
- Mappa `intent` → `tool_name` via `INTENT_TO_TOOL`, derivato dai `ToolSpec` (nome + alias)
- **Nessuna logica**, solo lookup O(1); `register_intent(intent, tool_name)` per mappature manuali

### AYKOCore (`src/core/core.py`)
- Orchestratore centrale: coordina tutti i componenti
- Riceve testo (da microfono o input diretto) in una coda; un unico worker esegue i comandi in ordine
- Un nuovo input interrompe la voce in corso
- Conferma sì/no per le azioni il cui `ToolSpec.confirm` restituisce una domanda (scade dopo 20 s)
- I tool ricevono una copia del contesto; il contesto reale si aggiorna solo se il tool riesce
- Espone segnali Qt: `command_received`, `command_processing`, `command_completed`, `speaking`, `error_occurred`, `state_changed`, `partial_received`, `notice_posted`
- Le dipendenze (LLM, TTS, Audio, Memory, Notices, Diagnostics) sono **iniettate dall'esterno** (testabilità)

### Stato reale (`src/core/system_state.py`)
- `SystemStateStore`: `listening`, `wake`, `processing`, `speaking`, `focus`, `confirm`, `llm`, `error` + `phase` derivata
- Notificato con `state_changed`; il bridge lo espone come `stateChanged` e `getState()`

### Tool: un solo punto di registrazione (`src/core/tool_spec.py`, `tool_catalog.py`)
- `ToolSpec(name, capability, factory, intents, prompt_examples, prompt_notes, confirm)`
- Da uno spec derivano: istanza nel `TOOL_REGISTRY`, routing nel parser, policy in `tool_security`, intent ed esempi nel prompt LLM, domanda di conferma nel core
- I tool built-in sono dichiarati in `tool_catalog.py`; un plugin può chiamare `tool_spec.register(spec)`
- Capability riservate (`PROTECTED_CAPABILITIES`) sono rifiutate; un tool non registrato è negato (default-deny)

### ToolRuntime (`src/core/tool_runtime.py`) e ToolExecutor (`tool_registry.py`)
- `ToolRuntime`: autorizza, valida, registra nell'audit log (a catena di hash) ed esegue
- `TOOL_REGISTRY`: istanze derivate dagli spec; un tool che non si carica non blocca gli altri
- `ToolExecutor`: esecuzione semplice senza audit (fallback)

### Tool (`src/core/tools.py`)
- Ogni tool ha **una sola responsabilità**
- Interfaccia standard: `execute(args: dict, state: dict) → dict`
- Risultato sempre: `{success, result, state_updates, log}`; opzionale `speech` (versione parlata breve)

### TTSEngine (`src/core/tts_engine.py`)
- Un solo thread worker possiede `pyttsx3`; `speak()` accoda e torna subito
- `stop()` svuota la coda e interrompe la frase in corso; listener `on_start/on_end` (il core silenzia il microfono)

### Notifiche e proattività (`notifications.py`, `proactive.py`)
- `NotificationBus`: livelli `info | warn | urgent`, dedupe con cooldown, storico, modalità focus (solo urgenti)
- `ProactiveEngine`: sorgenti con `name`, `interval_s`, `poll()`; backoff in caso di errore (es. `BatterySource`)

### Diagnostica (`src/core/diagnostics.py`)
- `DiagnosticsHub`: ring buffer di eventi strutturati + log WARNING/ERROR; **non** registra testo dei comandi né risultati
- `AYKOCore.diagnostics_report()`: stato, componenti, coda, tool (caricati o no) ed eventi; esposto come `getDiagnostics()` e mostrato dal pulsante Diagnostica della Dashboard

### Finestre (`src/ui/`)
- `AYKOApp` (Dashboard) e `AykoNotch` condividono `AykoBridge` (`aykoBridge`)
- `WindowCoordinator`: Dashboard visibile ⇒ notch nascosto; Dashboard nascosta/ridotta ⇒ notch visibile; chiudere una vista non spegne AYKO
- Lo spegnimento è esplicito (`requestWindow("quit")`) e chiede conferma in entrambe le viste
- `assets/ayko_dashboard_hooks.js` aggiunge alla Dashboard riduci/chiudi, Spegni e Diagnostica senza modificarne l'HTML

## Aggiungere un nuovo Tool

```python
# 1. Crea la classe in src/core/tools.py (o in un tuo modulo)
class MyTool(Tool):
    def __init__(self):
        super().__init__("my_tool")

    def validate_args(self, args):
        return (True, "")

    def execute(self, args, state):
        return {
            "success": True,
            "result": "fatto",
            "state_updates": None,
            "log": "my_tool executed"
        }

# 2. Dichiara lo spec in src/core/tool_catalog.py (oppure da un plugin con tool_spec.register)
ToolSpec("my_tool", "my.capability", _lazy("tools", "MyTool"),
         intents=("do_my_thing",),
         prompt_examples=(("do my thing", {"target": "x"}),),
         confirm=None)   # oppure una funzione args -> domanda per chiedere conferma
```

Registry, parser, policy di sicurezza, prompt LLM e conferma si aggiornano da soli.
Un fallback testuale per l'uso senza LLM si aggiunge in `fallback_interpreter.py` (opzionale).

## Thread Safety

- Il thread audio **non blocca mai**: emette un segnale Qt e torna subito
- I comandi vengono eseguiti da **un unico worker** (coda limitata); `AYKOCore.execution_lock` (RLock) protegge lo stato condiviso
- Il TTS ha il proprio worker; LLM monitor e motore proattivo girano su thread daemon dedicati
- I segnali Qt gestiscono la comunicazione cross-thread in sicurezza
