"""Command Parser - SINGLE responsibility: intent → tool routing."""

import logging
from typing import Tuple, Dict, Any

from . import tool_catalog  # noqa: F401  (registra i tool built-in)
from .tool_spec import on_register, on_unregister

logger = logging.getLogger("CommandParser")

class CommandParser:
    """Map intent to tool name. ONLY routing."""

    # Mappa derivata dai ToolSpec (nome + alias): solo lookup, NO logic, NO conditions.
    INTENT_TO_TOOL: Dict[str, str] = {}

    def parse(self, intent: str, args: Dict[str, Any]) -> Tuple[str, Dict]:
        """Convert intent → tool + args.

        Args:
            intent: From LLM
            args: From LLM

        Returns:
            (tool_name: str, args: dict)
        """

        intent = intent.lower().strip()

        tool = self.INTENT_TO_TOOL.get(intent)

        if not tool:
            logger.warning(f"Unknown intent: {intent}")
            return ("unknown", args)

        logger.info(f"Mapped {intent} → {tool}")
        return (tool, args)

    def register_intent(self, intent: str, tool_name: str):
        """Register new intent mapping. For future extensions."""
        self.INTENT_TO_TOOL[intent] = tool_name
        logger.info(f"Registered: {intent} → {tool_name}")


def _map_spec(spec) -> None:
    for intent in (spec.name, *spec.intents):
        CommandParser.INTENT_TO_TOOL[intent.lower().strip()] = spec.name


def _unmap_spec(spec) -> None:
    for intent in [i for i, t in CommandParser.INTENT_TO_TOOL.items() if t == spec.name]:
        del CommandParser.INTENT_TO_TOOL[intent]


on_register(_map_spec)
on_unregister(_unmap_spec)
