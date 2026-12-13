"""Default-deny capability policy for tools callable through the LLM.

La policy deriva dai ToolSpec (tool_spec.py): un tool è autorizzato solo se è stato registrato
con una capability esplicita e non riservata. Un tool non registrato, o con capability
protetta, resta negato: l'LLM non può concedersi capability tramite argomenti o stato.
"""

from types import MappingProxyType
from typing import Dict, Final

from . import tool_catalog  # noqa: F401  (registra i tool built-in)
from .tool_spec import PROTECTED_CAPABILITIES, on_register, on_unregister

__all__ = ["TOOL_CAPABILITIES", "PROTECTED_CAPABILITIES", "is_capability_allowed", "is_tool_authorized"]

_capabilities: Dict[str, str] = {}


def _add(spec) -> None:
    _capabilities[spec.name] = spec.capability


def _remove(spec) -> None:
    _capabilities.pop(spec.name, None)


on_register(_add)
on_unregister(_remove)

# Vista in sola lettura e sempre aggiornata sui tool registrati.
TOOL_CAPABILITIES: Final = MappingProxyType(_capabilities)


def is_capability_allowed(capability: str) -> bool:
    """Return whether a capability may be assigned to an LLM-routed tool."""
    return (
        isinstance(capability, str)
        and bool(capability)
        and capability not in PROTECTED_CAPABILITIES
    )


def is_tool_authorized(tool_name: str) -> bool:
    """Authorize only explicitly registered tools with non-protected capabilities."""
    capability = TOOL_CAPABILITIES.get(tool_name)
    return capability is not None and is_capability_allowed(capability)
