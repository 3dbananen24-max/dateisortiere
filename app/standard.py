# -*- coding: utf-8 -*-
"""Windows-Integration (alles unter HKEY_CURRENT_USER, keine Admin-Rechte nötig):

- Rechtsklick-Menü im Windows-Explorer: Dateisortierer → Jetzt einsortieren / Vorschau / Regel
- Autostart beim Anmelden
- Aufräumen der alten Einstellung „Ordner im eigenen Explorer öffnen“ (bis Version 3.1.1)
"""
import os
import sys
from pathlib import Path

ALT_VERB = "dateisortierer"          # alte Version: eigener Explorer für Ordner
MENUE = "Dateisortierer"             # Name des Rechtsklick-Eintrags
DATEI_MENUE = r"Software\Classes\*\shell\Dateisortierer"
ORDNER_MENUE = r"Software\Classes\Directory\Background\shell\Dateisortierer"
RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"


def _pythonw() -> Path:
    exe = Path(sys.executable)
    if exe.name.lower() == "python.exe":
        exe = exe.with_name("pythonw.exe")
    return exe


def startbefehl(*argumente) -> str:
    skript = Path(__file__).resolve().parent / "sortierer.py"
    return " ".join([f'"{_pythonw()}"', f'"{skript}"', *argumente])


def _symbol() -> str:
    return str(Path(__file__).resolve().parent / "symbol.ico")


def _loesche_baum(wurzel, pfad):
    import winreg
    try:
        with winreg.OpenKey(wurzel, pfad, 0, winreg.KEY_ALL_ACCESS) as k:
            while True:
                try:
                    unter = winreg.EnumKey(k, 0)
                except OSError:
                    break
                _loesche_baum(wurzel, pfad + "\\" + unter)
        winreg.DeleteKey(wurzel, pfad)
    except OSError:
        pass


def _setze(pfad, werte: dict):
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, pfad) as k:
        for name, wert in werte.items():
            winreg.SetValueEx(k, name, 0, winreg.REG_SZ, wert)


def _benachrichtigen():
    try:
        import ctypes
        ctypes.windll.shell32.SHChangeNotify(0x08000000, 0, None, None)  # SHCNE_ASSOCCHANGED
    except Exception:
        pass


# ------------------------------------------------------------------ Rechtsklick-Menü
def ist_kontextmenue() -> bool:
    if os.name != "nt":
        return False
    import winreg
    try:
        winreg.OpenKey(winreg.HKEY_CURRENT_USER, DATEI_MENUE).Close()
        return True
    except OSError:
        return False


def kontextmenue_setzen():
    kontextmenue_entfernen()
    ico = _symbol()
    # Untermenü für Dateien
    _setze(DATEI_MENUE, {"MUIVerb": MENUE, "Icon": ico, "SubCommands": ""})
    eintraege = [
        ("1einsortieren", "Jetzt einsortieren", "--einsortieren"),
        ("2vorschau", "Wohin würde das kommen?", "--vorschau"),
        ("3regel", "Regel aus dieser Datei erstellen …", "--regel"),
    ]
    for schluessel, text, arg in eintraege:
        basis = DATEI_MENUE + r"\shell" + "\\" + schluessel
        _setze(basis, {"MUIVerb": text, "MultiSelectModel": "Player"})
        _setze(basis + r"\command", {"": startbefehl(arg, '"%1"')})
    # Rechtsklick auf freie Fläche in einem Ordner
    _setze(ORDNER_MENUE, {"MUIVerb": "Dateisortierer: alle Dateien hier einsortieren", "Icon": ico})
    _setze(ORDNER_MENUE + r"\command", {"": startbefehl("--ordner", '"%V"')})
    _benachrichtigen()


def kontextmenue_entfernen():
    if os.name != "nt":
        return
    import winreg
    _loesche_baum(winreg.HKEY_CURRENT_USER, DATEI_MENUE)
    _loesche_baum(winreg.HKEY_CURRENT_USER, ORDNER_MENUE)
    _benachrichtigen()


# ------------------------------------------------------------------ Autostart
def autostart_gesetzt() -> bool:
    if os.name != "nt":
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN) as k:
            winreg.QueryValueEx(k, "Dateisortierer")
            return True
    except OSError:
        return False


def autostart_setzen(an: bool):
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN) as k:
        if an:
            winreg.SetValueEx(k, "Dateisortierer", 0, winreg.REG_SZ, startbefehl("--hintergrund"))
        else:
            try:
                winreg.DeleteValue(k, "Dateisortierer")
            except OSError:
                pass


# ------------------------------------------------------------------ Alte Version aufräumen
def ist_standard() -> bool:
    """War der eigene Explorer (bis 3.1.1) als Standard für Ordner eingetragen?"""
    if os.name != "nt":
        return False
    import winreg
    for klasse in ("Directory", "Drive"):
        try:
            winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                           rf"Software\Classes\{klasse}\shell\{ALT_VERB}").Close()
            return True
        except OSError:
            pass
    return False


def standard_entfernen():
    """Ordner wieder im normalen Windows-Explorer öffnen."""
    import winreg
    for klasse in ("Directory", "Drive"):
        basis = rf"Software\Classes\{klasse}\shell"
        _loesche_baum(winreg.HKEY_CURRENT_USER, rf"{basis}\{ALT_VERB}")
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, basis, 0, winreg.KEY_ALL_ACCESS) as k:
                wert, _ = winreg.QueryValueEx(k, "")
                if wert == ALT_VERB:
                    winreg.DeleteValue(k, "")
        except OSError:
            pass
    _benachrichtigen()
