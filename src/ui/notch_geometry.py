# Percorso: src/ui/notch_geometry.py
#!/usr/bin/env python3
"""Notch Geometry - calcolo puro (senza Qt) della zona sensibile al mouse del notch.

La maschera della finestra ritaglia ANCHE il disegno: se coincide col bordo della pillola
(con angoli a poligono intero, senza antialiasing) il bordo risulta scheggiato o "mangiato".
Per questo la zona sensibile è un rettangolo più grande della pillola di MASK_PAD px per lato:
il margine extra è trasparente (nulla da ritagliare) e assorbe arrotondamenti e scala schermo.
"""

import math
from typing import Optional, Tuple

MASK_PAD = 6   # px logici per lato


def mask_rect(x: float, y: float, w: float, h: float, canvas_w: int, canvas_h: int,
              pad: int = MASK_PAD) -> Optional[Tuple[int, int, int, int]]:
    """Rettangolo (x, y, w, h) interi che contiene sempre la pillola, limitato al canvas. None se vuoto."""
    if w <= 0 or h <= 0:
        return None
    left = max(0, math.floor(x - pad))
    top = max(0, math.floor(y - pad))
    right = min(canvas_w, math.ceil(x + w + pad))
    bottom = min(canvas_h, math.ceil(y + h + pad))
    if right <= left or bottom <= top:
        return None
    return (left, top, right - left, bottom - top)
