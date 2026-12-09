
import subprocess
import platform
import re
import webbrowser
import logging
from datetime import datetime
from urllib.parse import quote_plus, urlparse
import psutil

from .tool_base import Tool

from .command_suggester import CommandSuggester
from .screen_analyzer import ScreenAnalyzer
logger = logging.getLogger("Tools")

# Nome app: solo caratteri innocui (niente metacaratteri di shell, niente opzioni "-x").
_APP_RE = re.compile(r"^\w[\w .+\-]{0,63}$")
# Processi che AYKO non deve mai chiudere da comando vocale.
_PROTECTED_APPS = {"python", "python3", "pythonw", "ayko"}


def _validate_app(args):
    app = str(args.get("app") or "").strip()
    if not app:
        return (False, "app parameter required")
    if not _APP_RE.match(app):
        return (False, "invalid app name")
    return (True, "")


class OpenAppTool(Tool):
    """Open application. Single responsibility: launch process."""

    def __init__(self):
        super().__init__("open_app")
        self.system = platform.system()

    def validate_args(self, args):
        return _validate_app(args)

    def execute(self, args, state):
        app_name = args.get("app", "").strip()

        try:
            if self.system == "Windows":
                subprocess.Popen(["cmd", "/c", "start", "", app_name])
            elif self.system == "Darwin":
                subprocess.Popen(["open", "-a", app_name])
            else:
                subprocess.Popen([app_name])

            return {
                "success": True,
                "result": f"Opened {app_name}",
                "state_updates": {"last_action": "open_app", "target": app_name},
                "log": f"Launched app: {app_name}"
            }
        except Exception as e:
            return {
                "success": False,
                "result": str(e),
                "state_updates": None,
                "log": f"Failed to open {app_name}: {e}"
            }


class CloseAppTool(Tool):
    """Close application."""

    def __init__(self):
        super().__init__("close_app")
        self.system = platform.system()

    def validate_args(self, args):
        ok, err = _validate_app(args)
        if not ok:
            return (ok, err)
        base = str(args["app"]).strip().lower()
        if base.endswith(".exe"):
            base = base[:-4]
        if base in _PROTECTED_APPS:
            return (False, "app is protected")
        return (True, "")

    def execute(self, args, state):
        app_name = args.get("app", "").strip()

        try:
            if self.system == "Windows":
                exe = app_name if app_name.lower().endswith(".exe") else f"{app_name}.exe"
                cmd = ["taskkill", "/IM", exe, "/F"]
            elif self.system == "Darwin":
                cmd = ["killall", app_name]
            else:
                cmd = ["pkill", "-x", app_name]

            proc = subprocess.run(cmd, capture_output=True)
            if proc.returncode != 0:
                return {
                    "success": False,
                    "result": f"{app_name} is not running",
                    "state_updates": None,
                    "log": f"Close failed (rc={proc.returncode}): {app_name}"
                }

            return {
                "success": True,
                "result": f"Closed {app_name}",
                "state_updates": {"last_action": "close_app", "target": app_name},
                "log": f"Closed app: {app_name}"
            }
        except Exception as e:
            return {
                "success": False,
                "result": str(e),
                "state_updates": None,
                "log": f"Failed to close {app_name}: {e}"
            }


class SystemInfoTool(Tool):
    """Get system information."""

    def __init__(self):
        super().__init__("system_info")

    def execute(self, args, state):
        info_type = str(args.get("type", "")).lower()

        info_map = {
            "time": lambda: datetime.now().strftime("%H:%M:%S"),
            "date": lambda: datetime.now().strftime("%d/%m/%Y"),
            "cpu": lambda: f"CPU {psutil.cpu_percent(interval=1)}%",
            "memory": lambda: f"Memory {psutil.virtual_memory().percent}%",
            "battery": self._get_battery,
        }

        handler = info_map.get(info_type)
        if handler is None:
            return {
                "success": False,
                "result": f"Unknown info type: {info_type or 'empty'}",
                "state_updates": None,
                "log": f"System info unknown type: {info_type}"
            }

        try:
            result = handler()
            return {
                "success": True,
                "result": result,
                "state_updates": None,
                "log": f"System info: {info_type}"
            }
        except Exception as e:
            return {
                "success": False,
                "result": str(e),
                "state_updates": None,
                "log": f"System info error: {e}"
            }

    def _get_battery(self):
        try:
            battery = psutil.sensors_battery()
            return f"Battery {battery.percent}%" if battery else "No battery"
        except Exception:
            return "Battery N/A"


class VolumeControlTool(Tool):
    """Set system volume."""

    def __init__(self):
        super().__init__("volume_control")
        self.system = platform.system()

    def validate_args(self, args):
        if "level" not in args:
            return (False, "level parameter required")
        try:
            level = int(args["level"])
        except (ValueError, TypeError):
            return (False, "level must be integer")
        if not (0 <= level <= 100):
            return (False, "level must be 0-100")
        return (True, "")

    def execute(self, args, state):
        level = int(args.get("level", 50))

        try:
            if self.system == "Windows":
                # Nessuna API di sistema senza dipendenze extra: azzera con 50 "volume giù"
                # (2% ciascuno) e risale con level/2 "volume su". Precisione ~2%.
                ups = round(level / 2)
                script = (
                    "$w=New-Object -ComObject WScript.Shell;"
                    "1..50|ForEach-Object{$w.SendKeys([char]174)};"
                    f"if({ups}-gt 0){{1..{ups}|ForEach-Object{{$w.SendKeys([char]175)}}}}"
                )
                cmd = ["powershell", "-NoProfile", "-Command", script]
            elif self.system == "Darwin":
                cmd = ["osascript", "-e", f"set volume output volume {level}"]
            else:
                cmd = ["amixer", "set", "Master", f"{level}%"]

            proc = subprocess.run(cmd, capture_output=True)
            if proc.returncode != 0:
                return {
                    "success": False,
                    "result": "Unable to set volume",
                    "state_updates": None,
                    "log": f"Volume failed (rc={proc.returncode})"
                }

            return {
                "success": True,
                "result": f"Volume set to {level}",
                "state_updates": {"volume": level},
                "log": f"Volume: {level}%"
            }
        except Exception as e:
            return {
                "success": False,
                "result": str(e),
                "state_updates": None,
                "log": f"Volume error: {e}"
            }


class WebSearchTool(Tool):
    """Open web search result."""

    def __init__(self):
        super().__init__("web_search")

    def validate_args(self, args):
        if "query" not in args or not args["query"]:
            return (False, "query parameter required")
        return (True, "")

    def execute(self, args, state):
        query = str(args.get("query", "")).strip()
        url = f"https://www.google.com/search?q={quote_plus(query)}"

        try:
            if not webbrowser.open(url):
                raise RuntimeError("No browser available")
            return {
                "success": True,
                "result": f"Searched: {query}",
                "state_updates": None,
                "log": f"Web search: {query}"
            }
        except Exception as e:
            return {
                "success": False,
                "result": str(e),
                "state_updates": None,
                "log": f"Search error: {e}"
            }


class OpenUrlTool(Tool):
    """Open URL in browser."""

    def __init__(self):
        super().__init__("open_url")

    def validate_args(self, args):
        if "url" not in args or not args["url"]:
            return (False, "url parameter required")
        return (True, "")

    def execute(self, args, state):
        url = str(args.get("url", "")).strip()

        # Solo http/https; protocollo aggiunto se manca
        if "://" in url:
            if urlparse(url).scheme.lower() not in ("http", "https"):
                return {
                    "success": False,
                    "result": "Only http/https URLs are allowed",
                    "state_updates": None,
                    "log": "URL rejected: scheme not allowed"
                }
        else:
            url = f"https://{url}"

        try:
            if not webbrowser.open(url):
                raise RuntimeError("No browser available")
            return {
                "success": True,
                "result": f"Opened {url}",
                "state_updates": None,
                "log": f"URL opened: {url}"
            }
        except Exception as e:
            return {
                "success": False,
                "result": str(e),
                "state_updates": None,
                "log": f"URL error: {e}"
            }

class MemoryTool(Tool):
    """Query command history."""

    def __init__(self):
        super().__init__("memory")
        self.memory = None  # Set by Core

    def validate_args(self, args: dict) -> tuple:
        """Validate memory query args."""
        query_type = args.get("query", "recent")
        valid_queries = ["recent", "stats", "frequency", "clear"]

        if query_type not in valid_queries:
            return False, f"Invalid query: {query_type}"

        return True, ""

    def execute(self, args: dict, state: dict) -> dict:
        """Execute memory query."""

        if not self.memory:
            return {
                "success": False,
                "result": "Memory not initialized",
                "state_updates": None,
                "log": "Memory tool error"
            }

        query_type = args.get("query", "recent")

        try:
            if query_type == "recent":
                recent = self.memory.get_recent(10)
                result = f"Recent {len(recent)} commands: " + ", ".join(
                    cmd["text"] for cmd in recent[-5:]
                )

            elif query_type == "stats":
                stats = self.memory.get_stats()
                intents = stats.get("intents", {})
                top = max(intents, key=intents.get) if intents else "n/a"
                result = (
                    f"You've issued {stats['total']} commands. "
                    f"Success rate: {stats['success_rate']:.0%}. "
                    f"Most used: {top}"
                )

            elif query_type == "frequency":
                freq = self.memory.get_command_frequency()
                top_3 = sorted(freq.items(), key=lambda kv: kv[1], reverse=True)[:3]
                result = "Most used commands: " + ", ".join(
                    f"{intent} ({count}x)" for intent, count in top_3
                )

            else:  # clear
                self.memory.clear_history()
                result = "Command history cleared"

            return {
                "success": True,
                "result": result,
                "state_updates": None,
                "log": f"Memory query: {query_type}"
            }

        except Exception as e:
            return {
                "success": False,
                "result": f"Memory error: {str(e)}",
                "state_updates": None,
                "log": f"Memory tool error: {e}"
            }

class SuggesterTool(Tool):
    """Show command suggestions based on user input."""

    def __init__(self):
        super().__init__("suggest")
        self.suggester = CommandSuggester()

    def validate_args(self, args: dict) -> tuple:
        """Validate suggester args."""
        query = args.get("query", "")

        if not query:
            return False, "Query required"

        return True, ""

    def execute(self, args: dict, state: dict) -> dict:
        """Get suggestions for user query."""

        query = args.get("query", "")
        try:
            limit = max(1, min(10, int(args.get("limit", 3))))
        except (TypeError, ValueError):
            limit = 3

        try:
            suggestions = self.suggester.suggest(query, threshold=0.5, max_suggestions=limit)

            if suggestions:
                suggestion_list = [s["command"] for s in suggestions]
                result = f"I found {len(suggestions)} similar commands: " + ", ".join(suggestion_list)

                return {
                    "success": True,
                    "result": result,
                    "state_updates": None,
                    "log": f"Suggestions for '{query}': {suggestion_list}"
                }
            else:
                return {
                    "success": True,
                    "result": f"No suggestions found for '{query}'",
                    "state_updates": None,
                    "log": f"No suggestions for '{query}'"
                }

        except Exception as e:
            return {
                "success": False,
                "result": f"Error getting suggestions: {str(e)}",
                "state_updates": None,
                "log": f"Suggester error: {e}"
            }

class ContextAwarenessTool(Tool):
    """Answer questions about current screen context."""

    def __init__(self):
        super().__init__("context_awareness")
        self.screen = ScreenAnalyzer()

    def validate_args(self, args: dict) -> tuple:
        """Validate context query."""
        question = args.get("question", "")

        if not question:
            return False, "Question required"

        return True, ""

    def execute(self, args: dict, state: dict) -> dict:
        """Answer question about screen."""

        question = args.get("question", "")

        try:
            shot = self.screen.capture_screenshot()

            if not shot:
                return {
                    "success": False,
                    "result": "Unable to capture screen",
                    "state_updates": None,
                    "log": "Screen capture failed"
                }

            answer = self.screen.answer_screen_question(question)
            window = self.screen.get_window_title()
            # Solo metadati nel contesto (mai l'immagine); lo screenshot non resta in memoria.
            context = {"size": shot["size"], "timestamp": shot["timestamp"].isoformat()}
            self.screen.clear_cache()

            if answer:
                return {
                    "success": True,
                    "result": answer,
                    "state_updates": {"screen_context": context},
                    "log": f"Context question answered: {question}"
                }

            return {
                "success": True,
                "result": f"I can see you're working on {window}",
                "state_updates": {"screen_context": context},
                "log": "General context returned"
            }

        except Exception as e:
            return {
                "success": False,
                "result": f"Context error: {str(e)}",
                "state_updates": None,
                "log": f"Context error: {e}"
            }
