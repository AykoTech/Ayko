# Percorso: src/notch/launcher/__init__.py
"""Launcher: scansione app Windows e ricerca fuzzy multi-criterio."""

from .search import AppEntry, fold, ranked

__all__ = ["AppEntry", "fold", "ranked"]
