# Percorso: src/ui/ayko_notch.py
#!/usr/bin/env python3
"""AykoNotch - vista notch dell'app Ayko.

La finestra vive in `src/notch/window.py`; qui resta il nome storico `AykoNotch`
usato da `src/main.py` e dal WindowCoordinator.
"""

import logging

from core.core import AYKOCore
from notch.window import NotchWindow
from utils.config import Config

logger = logging.getLogger("AykoNotch")


class AykoNotch(NotchWindow):
    """Finestra notch (frameless, trasparente, always-on-top, click-through)."""

    def __init__(self, core: AYKOCore, config: Config = None, parent=None):
        super().__init__(core, config or Config(), parent)
        logger.info("✓ AykoNotch inizializzato")
