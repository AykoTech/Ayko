"""Tool Registry - istanze dei tool, derivate dai ToolSpec (vedi tool_spec.py). NO logic."""

import logging

from . import tool_catalog  # noqa: F401  (registra i tool built-in)
from .tool_spec import on_register, on_unregister

logger = logging.getLogger("ToolRegistry")

TOOL_REGISTRY = {}


def _install(spec) -> None:
    """Istanzia il tool; un tool che non si carica non deve impedire l'avvio degli altri."""
    try:
        TOOL_REGISTRY[spec.name] = spec.factory()
    except Exception as e:
        TOOL_REGISTRY.pop(spec.name, None)
        logger.error(f"Tool '{spec.name}' non caricato: {type(e).__name__}: {e}")


def _uninstall(spec) -> None:
    TOOL_REGISTRY.pop(spec.name, None)


on_register(_install)
on_unregister(_uninstall)


class ToolExecutor:
    @staticmethod
    def get_tool(tool_name: str):
        if tool_name not in TOOL_REGISTRY:
            logger.warning(f"Tool not found: {tool_name}")
            return None
        return TOOL_REGISTRY[tool_name]

    @staticmethod
    def execute(tool_name: str, args: dict, state: dict) -> dict:
        tool = ToolExecutor.get_tool(tool_name)
        if not tool:
            return {"success": False, "result": f"Tool {tool_name} not found",
                    "state_updates": None, "log": f"Unknown tool: {tool_name}"}
        is_valid, error_msg = tool.validate_args(args)
        if not is_valid:
            return {"success": False, "result": error_msg,
                    "state_updates": None, "log": f"Invalid args for {tool_name}: {error_msg}"}
        try:
            result = tool.execute(args, state)
            logger.info(f"Tool {tool_name}: {result.get('log','')}")
            return result
        except Exception as e:
            logger.error(f"Tool execution error: {e}")
            return {"success": False, "result": str(e),
                    "state_updates": None, "log": f"Execution error: {e}"}
