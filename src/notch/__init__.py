# Percorso: src/notch/__init__.py
"""AykoNotch - modulo Notch di AYKO (GPL-3.0).

Il modulo e' composto da:
- backend puro (protocollo, notifiche, agenti, ricerca, calendario) testabile senza Qt;
- integrazioni Windows (SMTC, WASAPI, WMI, Win32) con fallback silenziosi;
- UI Qt/HTML/CSS/JS nella finestra `ui.ayko_notch`.
"""

__version__ = "2.0.0"
