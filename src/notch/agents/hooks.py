# Percorso: src/notch/agents/hooks.py
"""Installa, ripara e rimuove gli hook che riportano le sessioni al notch.

- Claude Code: voci in ~/.claude/settings.json (JSON preservato nei contenuti, non nella formattazione).
- Codex: voci in ~/.codex/hooks.json + `features.hooks = true` in ~/.codex/config.toml.
- OpenCode: plugin in ~/.config/opencode/plugins/ayko-notch.js.
- Generico: endpoint HTTP documentato, nessuna installazione.

L'installazione e' opt-in; a ogni avvio vengono riparate solo le voci gia' presenti.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional

logger = logging.getLogger("Notch.Hooks")

VERSION = 3
MARKER = "ayko-notch-hook"
OPENCODE_MARKER = "ayko-notch-opencode-plugin-version:"

CLAUDE_EVENTS = ["SessionStart", "UserPromptSubmit", "PreToolUse", "PostToolUse",
                 "PostToolUseFailure", "PermissionRequest", "Notification",
                 "SubagentStart", "SubagentStop", "Stop", "StopFailure", "SessionEnd"]
CODEX_EVENTS = ["SessionStart", "UserPromptSubmit", "PreToolUse", "PostToolUse",
                "PermissionRequest", "Stop", "SubagentStart", "SubagentStop",
                "Interrupt", "SessionEnd"]


class HookError(RuntimeError):
    pass


@dataclass
class HookStatus:
    agent: str
    state: str          # installed | not_installed | modified | turned_off | error
    detail: str = ""

    def to_dict(self) -> Dict:
        return {"agent": self.agent, "state": self.state, "detail": self.detail}


def _script_ps1() -> str:
    return r'''# ayko-notch-hook-version: 3
param([string]$Agent = "claude-code")
# Inoltra un hook di Claude Code / Codex / OpenCode al canale AykoNotch.
# Non stampa mai nulla, esce sempre 0, si arrende dopo circa un secondo.
$ErrorActionPreference = "SilentlyContinue"
$ProgressPreference = "SilentlyContinue"
try {
    $raw = [Console]::In.ReadToEnd()
    if (-not $raw) { exit 0 }
    $cfgPath = Join-Path $env:USERPROFILE ".ayko\channel.json"
    if (-not (Test-Path $cfgPath)) { exit 0 }
    $cfg = Get-Content -Raw $cfgPath | ConvertFrom-Json
    if (-not $cfg.port -or -not $cfg.token) { exit 0 }

    $procs = @{}
    foreach ($p in (Get-CimInstance Win32_Process -ErrorAction SilentlyContinue)) {
        $procs[[int]$p.ProcessId] = @{ Parent = [int]$p.ParentProcessId; Name = [string]$p.Name }
    }
    function Get-ParentId([int]$id) {
        if ($procs.ContainsKey($id)) { return [int]$procs[$id].Parent }
        return 0
    }

    $agentPid = 0
    $current = $PID
    for ($i = 0; $i -lt 8; $i++) {
        $parent = Get-ParentId $current
        if (-not $parent -or $parent -le 1) { break }
        if ($procs.ContainsKey($parent) -and $procs[$parent].Name -match '^(claude|codex|opencode)') {
            $agentPid = $parent; break
        }
        $current = $parent
    }

    $hwnd = 0; $hostExe = ""; $hostTitle = ""
    $walk = $agentPid
    if (-not $walk) { $walk = $PID }
    for ($i = 0; $i -lt 10 -and $walk -gt 1; $i++) {
        $gp = Get-Process -Id $walk -ErrorAction SilentlyContinue
        if ($gp -and $gp.MainWindowHandle -ne 0) {
            $hwnd = [int64]$gp.MainWindowHandle
            $hostExe = $gp.ProcessName + ".exe"
            $hostTitle = $gp.MainWindowTitle
            break
        }
        $walk = Get-ParentId $walk
    }

    $headers = @{
        "Authorization" = "Bearer $($cfg.token)"
        "X-Agent-Pid" = "$agentPid"
        "X-Agent-Host-Exe" = "$hostExe"
        "X-Agent-Host-Title" = "$hostTitle"
        "X-Agent-Hwnd" = "$hwnd"
        "X-Agent-Term-Program" = "$env:TERM_PROGRAM"
    }
    $bytes = [System.Text.Encoding]::UTF8.GetBytes($raw)
    $uri = "http://127.0.0.1:$($cfg.port)/v2/agents/$Agent/events"
    Invoke-RestMethod -Uri $uri -Method Post -Headers $headers -Body $bytes `
        -ContentType "application/json; charset=utf-8" -TimeoutSec 1 | Out-Null
} catch { }
exit 0
'''


def _script_cmd() -> str:
    return ("@echo off\r\n"
            "powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass "
            "-File \"%~dp0ayko-notch-hook.ps1\" %*\r\nexit /b 0\r\n")


def _opencode_plugin() -> str:
    return r'''// ayko-notch-opencode-plugin-version: 3
// Riporta le sessioni OpenCode ad AykoNotch. Installato dal notch; modificarlo qui non serve.
import { readFileSync } from "node:fs";
import { homedir } from "node:os";
import { join } from "node:path";

const discovery = join(homedir(), ".ayko", "channel.json");
const events = ["session.created", "session.deleted", "session.text.ended",
  "session.execution.started", "session.execution.succeeded", "session.execution.failed",
  "session.execution.interrupted", "permission.asked", "permission.replied",
  "form.created", "form.replied", "form.cancelled"];

function endpoint() {
  try {
    const { port, token } = JSON.parse(readFileSync(discovery, "utf8"));
    return port && token ? { port, token } : null;
  } catch { return null; }
}

const facts = {
  "X-Agent-Pid": String(process.ppid > 1 ? process.ppid : process.pid),
  "X-Agent-Term-Program": process.env.TERM_PROGRAM || (process.env.WT_SESSION ? "WindowsTerminal" : ""),
};

async function send(body) {
  const target = endpoint();
  if (!target) return;
  const headers = { "Authorization": `Bearer ${target.token}`, "Content-Type": "application/json", ...facts };
  for (const name of Object.keys(headers)) if (!headers[name]) delete headers[name];
  await fetch(`http://127.0.0.1:${target.port}/v2/agents/opencode/events`, {
    method: "POST", headers, body: JSON.stringify(body), signal: AbortSignal.timeout(1000),
  }).catch(() => {});
}

export default {
  id: "ayko-notch",
  async setup(ctx) {
    const directory = ctx.location?.directory;
    const controller = new AbortController();
    const records = new Map();
    const texts = new Map();
    let queue = Promise.resolve();

    function record(sessionID, depth = 0) {
      let found = records.get(sessionID);
      if (!found) {
        found = ctx.session.get({ sessionID }).then((info) => ({
          directory: info.location?.directory,
          root: info.parentID && depth < 8 ? record(info.parentID, depth + 1).then((p) => p.root) : sessionID,
          child: info.parentID ? sessionID : undefined,
        })).catch(() => { records.delete(sessionID); throw new Error("lookup"); });
        records.set(sessionID, found);
      }
      return found;
    }

    function act(sessionID, job) {
      if (!sessionID) return;
      queue = queue.then(async () => {
        const s = await record(sessionID);
        if (!s.directory || s.directory === directory) await job(s);
      }).catch(() => {});
    }

    function post(s, name, fields = {}) {
      return send({ hook_event_name: name, session_id: s.root, agent_id: s.child, cwd: directory, ...fields });
    }

    function onEvent(event) {
      const data = event.data ?? {};
      const sessionID = data.sessionID ?? data.form?.sessionID;
      switch (event.type) {
        case "session.created": return act(sessionID, (s) => post(s, event.type));
        case "session.deleted": return act(sessionID, (s) => { records.delete(sessionID); return post(s, event.type); });
        case "session.text.ended": return act(sessionID, () => { texts.set(sessionID, data.text); });
        case "session.execution.started": return act(sessionID, (s) => { texts.delete(sessionID); return post(s, event.type); });
        case "session.execution.succeeded": return act(sessionID, (s) => post(s, event.type, { last_assistant_message: texts.get(sessionID) }));
        case "session.execution.failed": return act(sessionID, (s) => post(s, event.type, { error: data.error?.message }));
        case "session.execution.interrupted": return act(sessionID, (s) => post(s, event.type));
        case "permission.asked": return act(sessionID, (s) => post(s, event.type, { tool_name: data.action }));
        case "permission.replied": return act(sessionID, (s) => post(s, event.type));
        case "form.created": return act(sessionID, (s) => post(s, event.type, { form_kind: data.form?.metadata?.kind }));
        case "form.replied":
        case "form.cancelled": return act(sessionID, (s) => post(s, event.type));
      }
    }

    const registrations = [];
    for (const name of ["execute.before", "execute.after"]) {
      try {
        registrations.push(await ctx.tool.hook(name, (input) => {
          act(input?.sessionID, (s) => post(s, `tool.${name}`, { tool_name: input?.tool }));
        }));
      } catch {}
    }
    (async () => {
      try {
        for await (const event of ctx.event.subscribe({ types: events, signal: controller.signal })) {
          try { onEvent(event); } catch {}
        }
      } catch {}
    })();
    return async () => {
      controller.abort();
      for (const registration of registrations) { try { await registration?.dispose?.(); } catch {} }
    };
  },
};
'''


class HookInstaller:
    def __init__(self, home: Optional[Path] = None):
        self.home = Path(home) if home else Path.home()
        self.bin = self.home / ".ayko" / "bin"
        self.backups = self.home / ".ayko" / "backups"
        self.script = self.bin / "ayko-notch-hook.ps1"
        self.cmd = self.bin / "ayko-notch-hook.cmd"
        self.claude = self.home / ".claude" / "settings.json"
        self.codex_hooks = self.home / ".codex" / "hooks.json"
        self.codex_config = self.home / ".codex" / "config.toml"
        self.opencode = self.home / ".config" / "opencode" / "plugins" / "ayko-notch.js"

    # ---- API ----

    def status(self, agent: str) -> HookStatus:
        try:
            if agent == "claude-code":
                return self._json_status(agent, self.claude, CLAUDE_EVENTS)
            if agent == "codex":
                return self._json_status(agent, self.codex_hooks, CODEX_EVENTS, codex=True)
            if agent == "opencode":
                return self._plugin_status(agent, self.opencode)
            return HookStatus(agent, "unsupported", "Endpoint generico: nessuna installazione.")
        except (OSError, HookError) as exc:
            return HookStatus(agent, "error", str(exc))

    def install(self, agent: str) -> HookStatus:
        try:
            if agent == "claude-code":
                self._install_json(self.claude, CLAUDE_EVENTS, "claude-code")
            elif agent == "codex":
                self._install_json(self.codex_hooks, CODEX_EVENTS, "codex")
                self._enable_codex_hooks()
            elif agent == "opencode":
                self._install_plugin()
            else:
                return HookStatus(agent, "unsupported", "Endpoint generico: nessuna installazione.")
            self._write_scripts()
            return self.status(agent)
        except (OSError, HookError) as exc:
            logger.warning("Installazione hook %s fallita: %s", agent, exc)
            return HookStatus(agent, "error", str(exc))

    def uninstall(self, agent: str) -> HookStatus:
        try:
            if agent == "claude-code":
                self._uninstall_json(self.claude)
            elif agent == "codex":
                self._uninstall_json(self.codex_hooks)
            elif agent == "opencode":
                self._uninstall_plugin()
            return self.status(agent)
        except (OSError, HookError) as exc:
            return HookStatus(agent, "error", str(exc))

    def statuses(self) -> List[HookStatus]:
        return [self.status(a) for a in ("claude-code", "codex", "opencode", "generic")]

    def repair_installed(self) -> None:
        """All'avvio: aggiorna script e voci solo per gli agenti gia' installati."""
        for agent in ("claude-code", "codex", "opencode"):
            if self.status(agent).state in ("installed", "modified"):
                self.install(agent)

    # ---- script ----

    def _write_scripts(self) -> None:
        self.bin.mkdir(parents=True, exist_ok=True)
        self._atomic(self.script, _script_ps1())
        self._atomic(self.cmd, _script_cmd())
        try:
            os.chmod(self.cmd, 0o755)
        except OSError:
            pass

    def command_for(self, agent: str) -> str:
        # Il percorso tra virgolette: Claude lo legge attraverso una shell.
        return f'"{self.cmd}" {agent}'

    # ---- JSON hooks ----

    def _install_json(self, path: Path, events: List[str], agent: str) -> None:
        data = self._read_json(path)
        hooks = data.get("hooks")
        if hooks is None:
            hooks = {}
            data["hooks"] = hooks
        if not isinstance(hooks, dict):
            raise HookError(f"{path.name}: 'hooks' non e' un oggetto")
        command = self.command_for(agent)
        for event in events:
            entries = hooks.get(event)
            if entries is None:
                entries = []
                hooks[event] = entries
            if not isinstance(entries, list):
                raise HookError(f"{path.name}: hooks.{event} non e' una lista")
            entries[:] = [e for e in entries if not self._is_ours(e)]
            entries.append({
                "matcher": "*",
                "hooks": [{"type": "command", "command": command, "timeout": 5}],
            })
        self._write_json(path, data)

    def _uninstall_json(self, path: Path) -> None:
        if not path.exists():
            return
        data = self._read_json(path)
        hooks = data.get("hooks")
        if not isinstance(hooks, dict):
            return
        for event, entries in list(hooks.items()):
            if isinstance(entries, list):
                kept = [e for e in entries if not self._is_ours(e)]
                if kept:
                    hooks[event] = kept
                else:
                    hooks.pop(event, None)
        if not hooks:
            data.pop("hooks", None)
        self._write_json(path, data)

    def _json_status(self, agent: str, path: Path, events: List[str], codex: bool = False) -> HookStatus:
        if not path.exists():
            return HookStatus(agent, "not_installed")
        try:
            data = self._read_json(path)
        except HookError as exc:
            return HookStatus(agent, "modified", str(exc))
        hooks = data.get("hooks") if isinstance(data.get("hooks"), dict) else {}
        found = sum(1 for event in events
                    if any(self._is_ours(e) for e in hooks.get(event, []) if isinstance(e, dict)))
        if found == 0:
            return HookStatus(agent, "not_installed")
        detail = ""
        state = "installed"
        if found != len(events):
            state, detail = "modified", f"{found}/{len(events)} hook presenti"
        if not self.script.exists() or not self.cmd.exists():
            state, detail = "modified", "script hook mancante"
        if codex and not self._codex_enabled():
            state, detail = "turned_off", "features.hooks non attivo in config.toml"
        return HookStatus(agent, state, detail)

    @staticmethod
    def _is_ours(entry) -> bool:
        if not isinstance(entry, dict):
            return False
        for hook in entry.get("hooks", []) if isinstance(entry.get("hooks"), list) else []:
            if isinstance(hook, dict) and MARKER in str(hook.get("command", "")):
                return True
        return False

    # ---- Codex TOML ----

    def _enable_codex_hooks(self) -> None:
        path = self.codex_config
        text = path.read_text(encoding="utf-8") if path.exists() else ""
        lines = text.splitlines()
        section = None
        features_index = None
        changed = False
        for index, line in enumerate(lines):
            stripped = line.strip()
            if stripped.startswith("[") and stripped.endswith("]"):
                section = stripped.strip("[]").strip()
                if section == "features":
                    features_index = index
                continue
            if "=" not in stripped or stripped.startswith("#"):
                continue
            key, _, value = stripped.partition("=")
            key, value = key.strip(), value.strip()
            full = f"{section}.{key}" if section else key
            if full in ("features.hooks", "features.codex_hooks"):
                if value.lower() != "true":
                    indent = line[:len(line) - len(line.lstrip())]
                    lines[index] = f"{indent}{key} = true"
                    changed = True
        if features_index is None:
            if lines and lines[-1].strip():
                lines.append("")
            lines.extend(["[features]", "hooks = true"])
            changed = True
        elif not any(line.strip().startswith("hooks") for line in lines[features_index + 1:]
                     if not line.strip().startswith("[")):
            lines.insert(features_index + 1, "hooks = true")
            changed = True
        if changed:
            self._backup(path)
            self._atomic(path, "\n".join(lines) + "\n")

    def _codex_enabled(self) -> bool:
        if not self.codex_config.exists():
            return False
        section = None
        for line in self.codex_config.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if stripped.startswith("[") and stripped.endswith("]"):
                section = stripped.strip("[]").strip()
                continue
            if "=" not in stripped or stripped.startswith("#"):
                continue
            key, _, value = stripped.partition("=")
            full = f"{section}.{key.strip()}" if section else key.strip()
            if full in ("features.hooks", "features.codex_hooks"):
                return value.strip().lower() == "true"
        return False

    # ---- OpenCode ----

    def _plugin_status(self, agent: str, path: Path) -> HookStatus:
        if not path.exists():
            return HookStatus(agent, "not_installed")
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as exc:
            return HookStatus(agent, "error", str(exc))
        if OPENCODE_MARKER not in text:
            return HookStatus(agent, "modified", "file presente ma non gestito dal notch")
        return HookStatus(agent, "installed")

    def _install_plugin(self) -> None:
        self.opencode.parent.mkdir(parents=True, exist_ok=True)
        if self.opencode.exists() and OPENCODE_MARKER not in self.opencode.read_text(encoding="utf-8"):
            raise HookError("plugin OpenCode esistente non gestito dal notch: non lo sovrascrivo")
        self._atomic(self.opencode, _opencode_plugin())

    def _uninstall_plugin(self) -> None:
        if self.opencode.exists() and OPENCODE_MARKER in self.opencode.read_text(encoding="utf-8"):
            self.opencode.unlink()

    # ---- file ----

    def _read_json(self, path: Path) -> Dict:
        if not path.exists():
            return {}
        try:
            text = path.read_text(encoding="utf-8")
            data = json.loads(text) if text.strip() else {}
        except (OSError, json.JSONDecodeError) as exc:
            raise HookError(f"{path}: {exc}")
        if not isinstance(data, dict):
            raise HookError(f"{path}: la radice non e' un oggetto")
        return data

    def _write_json(self, path: Path, data: Dict) -> None:
        self._backup(path)
        self._atomic(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")

    def _backup(self, path: Path) -> None:
        if not path.exists():
            return
        try:
            self.backups.mkdir(parents=True, exist_ok=True)
            stamp = time.strftime("%Y%m%d-%H%M%S")
            shutil.copy2(path, self.backups / f"{path.name}.{stamp}.bak")
        except OSError:
            pass

    @staticmethod
    def _atomic(path: Path, text: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".ayko-", dir=str(path.parent))
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            handle.write(text)
        os.replace(tmp, path)
